"""Phase 2 verification tests for the 4-section SubjectWorkspaceView redesign."""
from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPointF
from PySide6.QtGui import QPageSize, QPainter, QPdfWriter
from PySide6.QtWidgets import QApplication

from database.models import (
    StudyFormula,
    StudyMistake,
    StudyQuestion,
    StudyTopic,
)
from database.repository import Repository
from ui.pages.study_workspace import StudyWorkspacePage
from ui.pages.study_workspace.materials_panel import MaterialsSectionPanel
from ui.pages.study_workspace.practice_panel import PracticeSectionPanel
from ui.pages.study_workspace.revision_panel import RevisionSectionPanel
from ui.pages.study_workspace.subject_view import SubjectWorkspaceView
from ui.theme import ThemeManager


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _make_pdf(path: Path, text: str) -> Path:
    writer = QPdfWriter(str(path))
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    painter = QPainter(writer)
    painter.drawText(80, 140, text)
    painter.end()
    return path


def test_four_section_structure_all_features_autosave_resize_and_restart(qapp, tmp_path: Path):
    db_file = tmp_path / "phase2_four_sections.db"
    Repository.set_db_path_override(db_file)
    repo1 = Repository()

    try:
        ws = StudyWorkspacePage(repo=repo1)
        ws.resize(1024, 720)
        subjects = repo1.get_study_subjects()
        math = next(s for s in subjects if s.name == "Mathematics")
        pps = next(s for s in subjects if s.subject_code == "PPS")

        # 1. Verify SubjectWorkspaceView exposes ONLY 4 primary sections: Overview, Materials, Practice, Revision
        ws.open_subject(math.id)
        sv = ws._subject_view
        assert len(sv._tabs._segments_data) == 4
        tab_labels = [label for label, _val, _ico in sv._tabs._segments_data]
        assert tab_labels == ["Overview", "Materials", "Practice", "Revision"]
        assert "Rough Notebook" not in tab_labels
        assert sv._stack.count() == 4
        assert sv._stack.currentIndex() == SubjectWorkspaceView.SECTION_OVERVIEW

        # Verify responsive layout & floating calculator clamp at laptop minimum size (1024x720)
        ws.resize(784, 720)
        assert sv.minimumSizeHint().width() <= 784
        assert ws.minimumSizeHint().width() <= 784
        ws._reposition_calculator_overlays()
        ws.toggle_calculator()
        assert not ws._calc_drawer.isHidden()
        assert ws._calc_drawer.width() <= 365
        assert ws._calc_drawer.height() <= 720
        ws._calc_drawer._input.setText("cos(60) + 0.5")
        calc_res = ws._calc_drawer.evaluate_current()
        assert calc_res is not None and calc_res.formatted == "1"
        ws.set_calculator_visible(False)

        # 2. Topic CRUD & completion in Overview -> reflected across Practice & Materials
        t_id = repo1.save_study_topic(
            StudyTopic(subject_id=math.id, unit_name="Unit 1", name="Laplace Transforms")
        )
        repo1.set_study_topic_completed(t_id, True)
        sv._sync_after_topic_or_data_change()
        sv._progress_panel.refresh()
        assert sv._progress_panel._topics_layout.count() >= 1

        # 3. Materials Section: PDF Reader + Documents + Notes Autosave on section switch + Formulas
        sv.switch_tab(SubjectWorkspaceView.SECTION_MATERIALS)
        assert sv._stack.currentIndex() == SubjectWorkspaceView.SECTION_MATERIALS
        mat = sv._materials_panel

        pdf_src = _make_pdf(tmp_path / "laplace_sheet.pdf", "Q5. Find Laplace transform of t*sin(at).")
        doc = mat._pdf_panel.pdf_reader_widget.import_pdf_file(pdf_src)
        assert doc is not None
        mat._pdf_panel.pdf_reader_widget._search_edit.setText("Laplace")
        mat._pdf_panel.pdf_reader_widget.search_text()
        assert mat._pdf_panel.pdf_reader_widget._match_pages == [1]
        mat._pdf_panel.pdf_reader_widget._save_highlight_from_canvas("Laplace", [[0.1, 0.1, 0.4, 0.2]])
        assert len(repo1.get_pdf_annotations(doc.id, kind="highlight")) == 1

        mat.show_subview(MaterialsSectionPanel.SUB_DOCUMENTS)
        assert mat._docs_layout.count() >= 1
        assert "Documents (1)" in mat._sub_btns[MaterialsSectionPanel.SUB_DOCUMENTS].text()

        # Notes autosave check when editing text and switching away cleanly (no explicit Save button click)
        mat.show_subview(MaterialsSectionPanel.SUB_NOTES)
        notes = sv._notes_panel
        notes.create_new_note()
        notes._title_edit.setText("Laplace Notes")
        notes._editor.setPlainText("L{sin(at)} = a / (s^2 + a^2)")
        assert notes._dirty is True
        # Switching primary section to Practice must flush note autosave cleanly
        sv.switch_tab(SubjectWorkspaceView.SECTION_PRACTICE)
        assert notes._dirty is False
        saved_notes = repo1.get_study_notes(math.id)
        assert len(saved_notes) == 1 and "a / (s^2 + a^2)" in saved_notes[0].content

        # Formulas inside Materials
        repo1.save_study_formula(
            StudyFormula(
                subject_id=math.id,
                topic_id=t_id,
                unit_name="Unit 1",
                name="Laplace Sine",
                expression=r"\frac{a}{s^2 + a^2}",
                is_favourite=True,
            )
        )
        sv.switch_tab(SubjectWorkspaceView.TAB_FORMULAS)
        assert mat.current_subview() == MaterialsSectionPanel.SUB_FORMULAS
        assert sv._formula_panel._cards_layout.count() >= 1

        # 4. Practice Section: Unified Question Library + topic filtering + PDF jump + contextual Rough Notebook
        q_man_id = repo1.save_study_question(
            StudyQuestion(
                subject_id=math.id,
                topic_id=t_id,
                question_number="Q5",
                title="Laplace t*sin(at)",
                statement="Compute Laplace transform of t*sin(at).",
                status="needs_revision",
                document_id=doc.id,
                page_number=1,
            )
        )
        sv.switch_tab(SubjectWorkspaceView.SECTION_PRACTICE)
        prac = sv._practice_panel
        prac.open_question(q_man_id)
        assert prac.current_view() == PracticeSectionPanel.VIEW_QUESTIONS

        # Filter Question Library by topic "Laplace Transforms"
        idx = sv._pdf_panel._topic_filter.findData(t_id)
        assert idx >= 0
        sv._pdf_panel._topic_filter.setCurrentIndex(idx)
        assert sv._pdf_panel._q_list.count() == 1

        # Jumping to question PDF page switches smoothly into Materials -> PDF Reader
        sv._pdf_panel._jump_to_question_pdf_page()
        assert sv._stack.currentIndex() == SubjectWorkspaceView.SECTION_MATERIALS
        assert mat.current_subview() == MaterialsSectionPanel.SUB_PDF

        # Contextual Rough Notebook lives inside Practice and autosaves on closing
        sv.switch_tab(SubjectWorkspaceView.SECTION_PRACTICE)
        prac.open_rough_notebook(question_id=q_man_id)
        assert prac.current_view() == PracticeSectionPanel.VIEW_ROUGH
        assert prac._rough_toggle_btn.isChecked()
        sv._rough_panel._canvas.add_text_item(QPointF(40, 40), "Integration by parts step")
        sv._rough_panel._canvas.add_math_item(QPointF(80, 90), r"\frac{2as}{(s^2+a^2)^2}")
        prac.close_rough_notebook()
        assert prac.current_view() == PracticeSectionPanel.VIEW_QUESTIONS
        assert len(repo1.get_rough_pages(math.id)) >= 1

        # 5. Revision Section: Questions Needing Revision + Mistake Notebook + Open in Practice + Mark Revised
        m_id = repo1.save_study_mistake(
            StudyMistake(
                subject_id=math.id,
                topic_id=t_id,
                question_id=q_man_id,
                question_text="Forgot differentiation with respect to s sign",
                wrong_attempt="+ d/ds F(s)",
                correct_approach="- d/ds F(s)",
                revision_status="needs_revision",
            )
        )
        sv.switch_tab(SubjectWorkspaceView.SECTION_REVISION)
        rev = sv._revision_panel
        rev.refresh_queue()
        assert rev.current_subview() == RevisionSectionPanel.SUB_QUEUE
        assert "Revision Queue (2)" in rev._queue_btn.text()
        assert "Mistake Notebook (1)" in rev._mistakes_btn.text()

        # Open flagged question from Revision straight into Practice
        rev.open_question_requested.emit(q_man_id)
        assert sv._stack.currentIndex() == SubjectWorkspaceView.SECTION_PRACTICE
        assert sv._pdf_panel._current_question.id == q_man_id

        # Check Mistake Notebook subview inside Revision
        sv.switch_tab(SubjectWorkspaceView.TAB_MISTAKES)
        assert sv._stack.currentIndex() == SubjectWorkspaceView.SECTION_REVISION
        assert rev.current_subview() == RevisionSectionPanel.SUB_MISTAKES

        # Check Overview Recent Activity reflects real records created above
        sv.switch_tab(SubjectWorkspaceView.SECTION_OVERVIEW)
        assert sv._progress_panel._recent_layout.count() >= 3

        # 6. Practice Code workflow on PPS (Code Practice + Attempts History)
        pps_arrays = next(t for t in repo1.get_study_topics(pps.id) if t.name == "Arrays")
        q_code_id = repo1.save_study_question(
            StudyQuestion(
                subject_id=pps.id,
                topic_id=pps_arrays.id,
                question_number="Q10",
                title="Binary Search",
                statement="Implement binary search in C.",
                status="practicing",
            )
        )
        ws.open_subject(pps.id, preferred_tab=SubjectWorkspaceView.TAB_CODE)
        assert sv._stack.currentIndex() == SubjectWorkspaceView.SECTION_PRACTICE
        assert prac.current_view() == PracticeSectionPanel.VIEW_CODE
        sv._coding_panel.open_question(q_code_id)
        sv._coding_panel._filename_edit.setText("bsearch.c")
        sv._coding_panel._editor.setPlainText("int bs(int *a, int n, int x){return -1;}")
        sv._coding_panel.save_new_attempt(mark_final=True)
        assert len(repo1.get_code_attempts(q_code_id)) == 1

        # 7. Theme switching (Light -> Dark) across redesigned sections
        tm = ThemeManager.instance()
        tm.set_theme("light", app=qapp)
        ws._apply_theme()
        tm.set_theme("dark", app=qapp)
        ws._apply_theme()

        ws.cleanup_handles()
        ws.deleteLater()
        qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        qapp.processEvents()
    finally:
        repo1.close()
        Repository.set_db_path_override(None)

    # 8. Simulate full application restart against the same DB
    Repository.set_db_path_override(db_file)
    repo2 = Repository()
    try:
        ws2 = StudyWorkspacePage(repo=repo2)
        try:
            math2 = next(s for s in repo2.get_study_subjects() if s.name == "Mathematics")
            pps2 = next(s for s in repo2.get_study_subjects() if s.subject_code == "PPS")

            ws2.open_subject(math2.id)
            assert [l for l, _, _ in ws2._subject_view._tabs._segments_data] == [
                "Overview", "Materials", "Practice", "Revision"
            ]
            assert len(repo2.get_study_notes(math2.id)) == 1
            assert len(repo2.get_study_documents(math2.id)) == 1
            assert len(repo2.get_study_formulas(math2.id)) == 1
            assert len(repo2.get_rough_pages(math2.id)) >= 1
            assert len(repo2.get_study_mistakes(math2.id)) == 1
            assert len(repo2.get_calculator_history()) >= 1
            assert len(repo2.get_code_attempts(q_code_id)) == 1
            assert repo2.get_study_questions(pps2.id)[0].title == "Binary Search"
        finally:
            ws2.cleanup_handles()
            ws2.deleteLater()
            qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            qapp.processEvents()
    finally:
        repo2.close()
        Repository.set_db_path_override(None)
