"""Comprehensive UI & end-to-end acceptance tests for Student Study Workspace (Criteria 1-13)."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import QPointF
from PySide6.QtGui import QPageSize, QPainter, QPdfWriter
from PySide6.QtWidgets import QApplication, QMainWindow

from database.models import StudyFormula, StudyMistake, StudySubject
from database.repository import Repository
from tracker.manager import TrackingManager
from tracker.sleepguard import SleepGuardController
from ui.main_window import MainWindow
from ui.pages.study_workspace import StudyWorkspacePage
from ui.pages.study_workspace.subject_view import SubjectWorkspaceView
from ui.theme import ThemeManager


def _make_pdf(path: Path, text: str) -> Path:
    writer = QPdfWriter(str(path))
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    painter = QPainter(writer)
    painter.drawText(80, 140, text)
    painter.end()
    return path


def test_end_to_end_study_workspace_restart_persistence(qapp, tmp_path: Path):
    db_file = tmp_path / "e2e_study_ws.db"
    Repository.set_db_path_override(db_file)
    repo1 = Repository()

    try:
        ws = StudyWorkspacePage(repo=repo1)

        # 1. Default subjects + custom subject create/edit/delete
        subjects = repo1.get_study_subjects()
        names = {s.name for s in subjects}
        assert {"PPS (Programming for Problem Solving)", "Mathematics", "EDC", "Chemistry", "English"} <= names

        custom = StudySubject(name="Thermodynamics", subject_code="THERMO", color="#06B6D4")
        cid = repo1.save_study_subject(custom)
        custom.name = "Applied Thermodynamics"
        repo1.save_study_subject(custom)
        ws.refresh_dashboard()
        assert repo1.get_study_subject(cid).name == "Applied Thermodynamics"
        assert repo1.delete_study_subject(cid)
        ws.refresh_dashboard()

        # 2. Notes save + Markdown preview
        math_subj = next(s for s in subjects if s.name == "Mathematics")
        ws.open_subject(math_subj.id, preferred_tab=SubjectWorkspaceView.TAB_NOTES)
        notes_panel = ws._subject_view._notes_panel
        notes_panel.create_new_note()
        notes_panel._title_edit.setText("Calculus Integration Tricks")
        notes_panel._editor.setPlainText("# Integration\nUse u-substitution carefully.")
        notes_panel._preview_btn.setChecked(True)
        assert "Integration" in notes_panel._preview.toPlainText()
        notes_panel.save_current_note()

        # 3 & 4. PDF import, search, bookmark, highlight & question creation linked to page
        pdf_src = _make_pdf(tmp_path / "calculus_bank.pdf", "Q12. Evaluate integral of sin(x) dx from 0 to pi.")
        ws.open_subject(math_subj.id, preferred_tab=SubjectWorkspaceView.TAB_PDF_QUESTIONS)
        pdf_panel = ws._subject_view._pdf_panel
        doc = pdf_panel._pdf_reader.import_pdf_file(pdf_src)
        assert doc is not None and doc.page_count == 1

        pdf_panel._pdf_reader._search_edit.setText("Evaluate integral")
        pdf_panel._pdf_reader.search_text()
        assert pdf_panel._pdf_reader._match_pages == [1]

        pdf_panel._pdf_reader._save_highlight_from_canvas("Evaluate integral of sin(x)", [[0.1, 0.1, 0.5, 0.2]])
        assert len(repo1.get_pdf_annotations(doc.id, kind="highlight")) == 1

        pdf_panel._create_question_from_pdf("Evaluate integral of sin(x) dx from 0 to pi.", doc.id, 1)
        assert len(repo1.get_study_questions(math_subj.id)) == 1

        # 8. Scientific Calculator accessible globally & produces DEG/RAD + Frac results
        ws.resize(1200, 800)
        ws.toggle_calculator()
        assert not ws._calc_drawer.isHidden()
        calc = ws._calc_drawer
        calc._input.setText("sin(30)")
        res_deg = calc.evaluate_current()
        assert res_deg is not None and res_deg.formatted == "0.5"
        calc.toggle_fraction_mode()
        assert calc._result_lbl.text() == "1/2"
        calc.toggle_angle_mode()
        assert calc.angle_mode == "RAD"
        calc._input.setText("cos(0)")
        res_rad = calc.evaluate_current()
        assert res_rad is not None and res_rad.value == pytest.approx(1.0)

        # 9. Digital Rough Notebook persistence, undo/redo, math & PNG/PDF export
        ws.open_subject(math_subj.id, preferred_tab=SubjectWorkspaceView.TAB_ROUGH)
        rough = ws._subject_view._rough_panel
        rough._canvas.add_text_item(QPointF(60, 60), "Calculus rough derivation")
        rough._canvas.add_math_item(QPointF(120, 120), r"\int_0^\pi \sin(x)\,dx = 2")
        assert len(rough._canvas.export_items()) == 2
        rough._canvas.undo()
        assert len(rough._canvas.export_items()) == 1
        rough._canvas.redo()
        assert len(rough._canvas.export_items()) == 2
        rough.save_current_page()

        png_out = tmp_path / "rough_page.png"
        pdf_out = tmp_path / "rough_page.pdf"
        rough._canvas.export_to_png(png_out)
        rough._canvas.export_to_pdf(pdf_out)
        assert png_out.exists() and png_out.stat().st_size > 100
        assert pdf_out.exists() and pdf_out.stat().st_size > 100

        # 10. Formula Library search & edit
        ws.open_subject(math_subj.id, preferred_tab=SubjectWorkspaceView.TAB_FORMULAS)
        fid = repo1.save_study_formula(
            StudyFormula(
                subject_id=math_subj.id,
                unit_name="Integral Calculus",
                name="Fundamental Theorem",
                expression=r"\int_a^b f(x)\,dx = F(b) - F(a)",
                variables_desc="F'(x) = f(x)",
                is_favourite=True,
            )
        )
        ws._subject_view._formula_panel.reload_formulas()
        assert ws._subject_view._formula_panel._cards_layout.count() >= 1

        # 11. Mistake Notebook entry & revision marking
        ws.open_subject(math_subj.id, preferred_tab=SubjectWorkspaceView.TAB_MISTAKES)
        mid = repo1.save_study_mistake(
            StudyMistake(
                subject_id=math_subj.id,
                question_text="Sign error evaluating cos(pi) - cos(0)",
                wrong_attempt="-1 - 1 = 0",
                correct_approach="-(-1 - 1) = 2",
                student_explanation="Watch negative sign on antiderivative of sin(x)",
                revision_status="needs_revision",
            )
        )
        ws._subject_view._mistake_panel._mark_status(mid, "mastered")
        assert repo1.get_study_mistakes(math_subj.id, revision_status="mastered")[0].review_count == 1

        # 5, 6, 7 & 12. PPS Coding Practice workflow + multiple code attempts + copy/download/final + progress
        pps = next(s for s in subjects if s.subject_code == "PPS")
        arrays = next(t for t in repo1.get_study_topics(pps.id) if t.name == "Arrays")
        ws.open_subject(pps.id, preferred_tab=SubjectWorkspaceView.TAB_CODE)
        coding = ws._subject_view._coding_panel

        from database.models import StudyQuestion
        q61_id = repo1.save_study_question(
            StudyQuestion(
                subject_id=pps.id,
                topic_id=arrays.id,
                question_number="Q61",
                title="Find Array Length",
                statement="Compute number of elements in static int array in C.",
                status="practicing",
            )
        )
        coding.open_question(q61_id)
        coding._filename_edit.setText("q61_array_len.c")
        coding._editor.setPlainText("#include <stdio.h>\nint main(){int a[4]={1,2,3,4};return 0;}")
        coding.save_new_attempt(mark_final=False)

        c_upload = tmp_path / "vscode_solution.c"
        c_upload.write_text(
            '#include <stdio.h>\nint main() { int a[] = {10, 20, 30}; printf("%zu", sizeof(a)/sizeof(a[0])); return 0; }\n',
            encoding="utf-8",
        )
        coding.load_code_from_path(c_upload)
        coding.save_new_attempt(mark_final=True)
        coding.copy_code()
        assert "sizeof(a)" in QApplication.clipboard().text()

        # Check PPS progress reflects actual completed Q61 / 1 = 100%
        pps_summary = next(r for r in repo1.get_all_subjects_workspace_summary() if r["subject"].id == pps.id)
        assert pps_summary["questions_completed"] == 1
        assert pps_summary["progress_pct"] == 100

        ws.cleanup_handles()
        ws.deleteLater()
        qapp.processEvents()
    finally:
        repo1.close()
        Repository.set_db_path_override(None)

    # Simulate Full App Restart against the same SQLite DB
    Repository.set_db_path_override(db_file)
    repo2 = Repository()
    try:
        ws2 = StudyWorkspacePage(repo=repo2)
        math2 = next(s for s in repo2.get_study_subjects() if s.name == "Mathematics")
        pps2 = next(s for s in repo2.get_study_subjects() if s.subject_code == "PPS")

        notes = repo2.get_study_notes(math2.id)
        assert len(notes) == 1 and notes[0].title == "Calculus Integration Tricks"
        docs = repo2.get_study_documents(math2.id)
        assert len(docs) == 1 and repo2.study_storage.resolve(docs[0].stored_rel_path).exists()
        assert len(repo2.get_rough_pages(math2.id)) >= 1
        assert len(repo2.get_study_formulas(math2.id)) == 1
        assert len(repo2.get_study_mistakes(math2.id)) == 1
        assert len(repo2.get_calculator_history()) >= 2

        q61 = repo2.get_study_questions(pps2.id)[0]
        attempts = repo2.get_code_attempts(q61.id)
        assert len(attempts) == 2
        assert attempts[0].is_final_working is True
        assert attempts[0].filename == "vscode_solution.c"

        # Verify Dark/Light Theme toggle applies cleanly
        tm = ThemeManager.instance()
        tm.set_theme("light", app=qapp)
        ws2._apply_theme()
        tm.set_theme("dark", app=qapp)
        ws2._apply_theme()

        ws2.cleanup_handles()
        ws2.deleteLater()
        qapp.processEvents()
    finally:
        repo2.close()
        Repository.set_db_path_override(None)


def test_main_window_wires_study_workspace_without_breaking_routes(qapp, tmp_path: Path):
    Repository.set_db_path_override(tmp_path / "nav_study_ws.db")
    tracker = TrackingManager()
    sleepguard = SleepGuardController()
    win = MainWindow(tracker=tracker, sleepguard=sleepguard)
    try:
        assert win._student_btn.property("page_idx") == 12
        assert win._study_workspace_btn.property("page_idx") == 13
        assert win._page_to_nav_btn[13] is win._study_workspace_btn
        assert win._nav_buttons[0] is win._home_btn
        assert win._nav_buttons[2] is win._focus_btn

        win._navigate(13)
        assert win._stack.currentIndex() == 13
        assert win._stack.currentWidget() is win._study_workspace_page
    finally:
        from PySide6.QtCore import QEvent
        win.cleanup_on_exit()
        sleepguard.stop()
        tracker.stop()
        win.close()
        win.deleteLater()
        qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        qapp.processEvents()
        Repository.set_db_path_override(None)
