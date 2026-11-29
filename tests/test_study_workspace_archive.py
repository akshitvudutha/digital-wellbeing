"""Phase 1 P0 Archive & Restore Recovery regression tests for Study Workspace & Student Space."""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent
from PySide6.QtGui import QPageSize, QPainter, QPdfWriter
from PySide6.QtWidgets import QApplication, QCheckBox, QDialog, QMessageBox, QPushButton

from database.models import (
    DeepWorkSession,
    DuplicateArchivedSubjectError,
    StudyCodeAttempt,
    StudyFormula,
    StudyMistake,
    StudyNote,
    StudyPdfAnnotation,
    StudyQuestion,
    StudyRoughPage,
    StudySubject,
    StudyTopic,
)
from database.repository import Repository
from ui.pages.student_workspace import StudentWorkspacePage
from ui.pages.study_workspace import StudyWorkspacePage
from ui.pages.study_workspace.subject_view import SubjectWorkspaceView


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    return app


def _make_sample_pdf(path: Path, text: str = "PPS Question Bank P.1") -> Path:
    writer = QPdfWriter(str(path))
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    painter = QPainter(writer)
    painter.drawText(80, 120, text)
    painter.end()
    return path


def _button_texts(widget) -> list[str]:
    return [btn.text() for btn in widget.findChildren(QPushButton)]


def test_pps_archive_inspect_and_restore_preserves_id_and_all_records(qapp, tmp_path: Path, monkeypatch):
    db_file = tmp_path / "phase1_pps_archive.db"
    Repository.set_db_path_override(db_file)
    repo = Repository()
    try:
        # Simulate real DB state: legacy custom PPS ("PPS" + code "PPS") + another archived subject
        pps_id = repo.save_study_subject(
            StudySubject(
                name="PPS",
                subject_code="PPS",
                color="#3B82F6",
                icon_name="code",
                workspace_kind="programming",
                description="Programming for Problem Solving",
                daily_target_minutes=90,
                weekly_target_minutes=450,
            )
        )
        other_archived_id = repo.save_study_subject(
            StudySubject(
                name="Legacy Elective",
                subject_code="ELEC",
                is_active=False,
            )
        )
        subjects = repo.ensure_default_workspace_subjects()
        assert any(s.id == pps_id for s in subjects)

        # Populate every type of linked PPS workspace data
        topics = repo.get_study_topics(pps_id)
        assert len(topics) == 11  # canonical PPS topics seeded onto existing PPS id
        arrays_topic = next(t for t in topics if t.name == "Arrays")
        custom_topic_id = repo.save_study_topic(
            StudyTopic(subject_id=pps_id, unit_name="Unit 6", name="Dynamic Memory")
        )
        repo.set_study_topic_completed(arrays_topic.id, True)

        pdf_src = _make_sample_pdf(tmp_path / "pps_lab.pdf", "Q1: Reverse an array in-place.")
        doc = repo.import_study_pdf(pps_id, pdf_src, topic_id=arrays_topic.id, title="PPS Lab Sheet")
        hl_id = repo.save_pdf_annotation(
            StudyPdfAnnotation(
                document_id=doc.id,
                page_number=1,
                kind="highlight",
                selected_text="Reverse an array in-place",
                rects_json="[[0.1,0.1,0.5,0.05]]",
            )
        )
        bm_id = repo.save_pdf_annotation(
            StudyPdfAnnotation(
                document_id=doc.id,
                page_number=1,
                kind="bookmark",
                note_text="Important Array Problem",
            )
        )

        note_id = repo.save_study_note(
            StudyNote(
                subject_id=pps_id,
                topic_id=arrays_topic.id,
                title="Pointer Arithmetic Summary",
                content="*(a + i) == a[i]",
                is_pinned=True,
            )
        )

        q_id = repo.save_study_question(
            StudyQuestion(
                subject_id=pps_id,
                topic_id=arrays_topic.id,
                document_id=doc.id,
                page_number=1,
                question_number="Q1",
                title="Reverse Array",
                statement="Reverse an integer array in-place.",
                status="completed",
            )
        )
        q_rev_id = repo.save_study_question(
            StudyQuestion(
                subject_id=pps_id,
                topic_id=custom_topic_id,
                question_number="Q2",
                title="malloc vs calloc",
                statement="Explain zero-initialization differences.",
                status="needs_revision",
            )
        )
        att_src = tmp_path / "testcase.txt"
        att_src.write_text("input: 1 2 3\noutput: 3 2 1\n", encoding="utf-8")
        att = repo.add_question_attachment(q_id, att_src)

        att1_id = repo.save_code_attempt(
            StudyCodeAttempt(
                question_id=q_id,
                language="c",
                filename="reverse_v1.c",
                code_content="int main(){return 0;}",
                notes="Initial draft",
                is_final_working=False,
            )
        )
        att2_id = repo.save_code_attempt(
            StudyCodeAttempt(
                question_id=q_id,
                language="c",
                filename="reverse_final.c",
                code_content="#include <stdio.h>\nint main(){return 0;}",
                notes="Tested in VS Code",
                is_final_working=True,
                source="uploaded",
            )
        )

        formula_id = repo.save_study_formula(
            StudyFormula(
                subject_id=pps_id,
                topic_id=arrays_topic.id,
                unit_name="Unit 3",
                name="Array Length",
                expression=r"\frac{\mathrm{sizeof}(arr)}{\mathrm{sizeof}(arr[0])}",
                variables_desc="arr: static array",
                is_favourite=True,
            )
        )
        rough_id = repo.save_rough_page(
            StudyRoughPage(
                subject_id=pps_id,
                topic_id=arrays_topic.id,
                question_id=q_id,
                title="Swap Trace",
                strokes_json='[{"kind":"pen","points":[[0.1,0.1],[0.4,0.4]]}]',
            )
        )
        mistake_id = repo.save_study_mistake(
            StudyMistake(
                subject_id=pps_id,
                topic_id=arrays_topic.id,
                question_id=q_id,
                question_text="Forgot loop termination condition i < n/2",
                wrong_attempt="i < n",
                correct_approach="i < n / 2",
                revision_status="needs_revision",
            )
        )
        now = datetime.now()
        repo.record_deep_work_session(
            DeepWorkSession(
                goal="PPS Array Revision",
                preset="25/5",
                target_work_s=1500,
                actual_work_s=1200,
                actual_break_s=0,
                intervals_completed=1,
                total_intervals=1,
                status="completed",
                started_at=now - timedelta(minutes=20),
                ended_at=now,
                subject_id=pps_id,
                study_mode="study",
            )
        )

        pre_summary = next(
            r for r in repo.get_all_subjects_workspace_summary(active_only=False) if r["subject"].id == pps_id
        )
        assert pre_summary["progress_pct"] == 50  # 1/2 questions completed

        ws = StudyWorkspacePage(repo=repo)
        try:
            # Active cards expose Archive + Edit, NOT primary Delete
            texts_active = _button_texts(ws._dashboard_view)
            assert "Archive" in texts_active
            assert "Delete Permanently" not in texts_active

            pps_obj = repo.get_study_subject(pps_id)
            assert pps_obj is not None

            # Cancelling Archive confirmation keeps PPS active
            monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Cancel)
            assert ws._archive_subject(pps_obj) is False
            assert repo.get_study_subject(pps_id).is_active is True

            # Confirming Archive hides PPS from active view while keeping all records
            monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
            assert ws._archive_subject(pps_obj) is True
            assert repo.get_study_subject(pps_id).is_active is False

            ws.set_subject_filter("active")
            qapp.processEvents()
            active_btns_after = _button_texts(ws._dashboard_view)
            assert "Archive" in active_btns_after
            assert ws._grid.count() == 4  # MATH, EDC, CHEM, ENG only (PPS & Legacy Elective excluded)
            assert "PPS" not in [
                lbl.text() for lbl in ws._dashboard_view.findChildren(type(ws._global_rev_lbl))
            ]

            ws.set_subject_filter("archived")
            qapp.processEvents()
            assert ws._grid.count() == 2  # PPS + Legacy Elective
            archived_texts = _button_texts(ws._dashboard_view)
            assert "Restore Subject" in archived_texts
            assert "Inspect Workspace →" in archived_texts
            assert "Delete Permanently" in archived_texts

            # Open & inspect archived PPS via UI without restoring or recreating it
            inspect_btns = [
                b for b in ws._dashboard_view.findChildren(QPushButton)
                if b.text() == "Inspect Workspace →"
            ]
            assert len(inspect_btns) == 2
            ws.open_subject(pps_id, preferred_tab=SubjectWorkspaceView.TAB_CODE)
            assert ws._stack.currentIndex() == StudyWorkspacePage.VIEW_SUBJECT
            assert not ws._subject_view._archived_badge.isHidden()
            assert not ws._subject_view._restore_btn.isHidden()
            assert ws._subject_view._coding_panel._attempts_list.count() == 2

            # Click Restore from inside SubjectWorkspaceView header (selective: leaves other_archived_id archived)
            ws._subject_view._restore_btn.click()
            qapp.processEvents()

            restored_pps = repo.get_study_subject(pps_id)
            assert restored_pps is not None
            assert restored_pps.id == pps_id
            assert restored_pps.is_active is True
            assert restored_pps.name == "PPS"
            assert ws._subject_view._archived_badge.isHidden()
            assert ws._subject_view._restore_btn.isHidden()

            # Other archived subject stays archived (selective restore only)
            still_archived = repo.get_study_subject(other_archived_id)
            assert still_archived is not None and still_archived.is_active is False
        finally:
            ws.cleanup_handles()
            ws.deleteLater()
            qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            qapp.processEvents()
    finally:
        repo.close()
        Repository.set_db_path_override(None)

    # Restart Repository on the exact same DB & verify zero loss across every linked table & file
    Repository.set_db_path_override(db_file)
    repo2 = Repository()
    try:
        pps_after = repo2.get_study_subject(pps_id)
        assert pps_after is not None and pps_after.id == pps_id and pps_after.is_active is True
        topics_after = repo2.get_study_topics(pps_id)
        assert len(topics_after) == 12
        assert any(t.id == arrays_topic.id and t.is_completed for t in topics_after)
        assert any(t.id == custom_topic_id for t in topics_after)

        docs_after = repo2.get_study_documents(pps_id)
        assert len(docs_after) == 1 and docs_after[0].id == doc.id
        assert repo2.study_storage.resolve(docs_after[0].stored_rel_path).exists()
        anns_after = repo2.get_pdf_annotations(doc.id)
        assert {a.id for a in anns_after} == {hl_id, bm_id}

        notes_after = repo2.get_study_notes(pps_id)
        assert len(notes_after) == 1 and notes_after[0].id == note_id and notes_after[0].is_pinned

        qs_after = repo2.get_study_questions(pps_id)
        assert {q.id for q in qs_after} == {q_id, q_rev_id}
        atts_after = repo2.get_question_attachments(q_id)
        assert len(atts_after) == 1 and atts_after[0].id == att.id
        assert repo2.study_storage.resolve(atts_after[0].stored_rel_path).exists()

        codes_after = repo2.get_code_attempts(q_id)
        assert {c.id for c in codes_after} == {att1_id, att2_id}
        assert any(c.id == att2_id and c.is_final_working for c in codes_after)

        formulas_after = repo2.get_study_formulas(pps_id)
        assert len(formulas_after) == 1 and formulas_after[0].id == formula_id

        rough_after = repo2.get_rough_pages(pps_id)
        assert len(rough_after) == 1 and rough_after[0].id == rough_id

        mistakes_after = repo2.get_study_mistakes(pps_id)
        assert len(mistakes_after) == 1 and mistakes_after[0].id == mistake_id

        summary_after = next(
            r for r in repo2.get_all_subjects_workspace_summary(active_only=False) if r["subject"].id == pps_id
        )
        assert summary_after["progress_pct"] == 50
        assert summary_after["questions_total"] == 2
        assert summary_after["questions_completed"] == 1
        assert summary_after["docs_count"] == 1
        assert summary_after["notes_count"] == 1
        assert summary_after["formulas_count"] == 1

        sessions = repo2.get_student_study_sessions_for_range(
            datetime.now().date() - timedelta(days=1),
            datetime.now().date() + timedelta(days=1),
            subject_id=pps_id,
        )
        assert len(sessions) == 1 and sessions[0].actual_work_s == 1200
    finally:
        repo2.close()
        Repository.set_db_path_override(None)


def test_duplicate_archived_name_offers_restore_without_creating_duplicate(qapp, tmp_path: Path, monkeypatch):
    Repository.set_db_path_override(tmp_path / "dup_archived.db")
    repo = Repository()
    try:
        orig_id = repo.save_study_subject(
            StudySubject(name="PPS", subject_code="PPS", workspace_kind="programming", is_active=False)
        )
        repo.set_setting("study_workspace_seeded", "true")

        # Direct repository save raises domain DuplicateArchivedSubjectError referencing original archived subject
        with pytest.raises(DuplicateArchivedSubjectError) as exc_info:
            repo.save_study_subject(StudySubject(name="pps"))
        assert exc_info.value.subject.id == orig_id

        ws = StudyWorkspacePage(repo=repo)
        try:
            # Test matching archived PPS alias ("PPS (Programming for Problem Solving)") via _add_subject UI path
            class _FakeAddDlg:
                def __init__(self, *a, **k):
                    pass

                def exec(self):
                    return QDialog.DialogCode.Accepted

                def build_subject(self):
                    return StudySubject(
                        name="PPS (Programming for Problem Solving)",
                        subject_code="PPS",
                        workspace_kind="programming",
                    )

            import ui.pages.study_workspace.study_hub as study_hub_mod
            monkeypatch.setattr(study_hub_mod, "_SubjectDialog", _FakeAddDlg)

            # Canceling restore prompt keeps it archived and creates no duplicate
            monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Cancel)
            ws._add_subject()
            assert len(repo.get_study_subjects(active_only=False)) == 1
            assert repo.get_study_subject(orig_id).is_active is False

            # Confirming restore prompt restores original id instead of creating duplicate
            monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
            ws._add_subject()
            all_rows = repo.get_study_subjects(active_only=False)
            assert len(all_rows) == 1
            assert all_rows[0].id == orig_id and all_rows[0].is_active is True
        finally:
            ws.cleanup_handles()
            ws.deleteLater()
            qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            qapp.processEvents()
    finally:
        repo.close()
        Repository.set_db_path_override(None)


def test_permanent_delete_requires_strong_warning_confirmation(qapp, tmp_path: Path, monkeypatch):
    Repository.set_db_path_override(tmp_path / "perm_del.db")
    repo = Repository()
    try:
        sid = repo.save_study_subject(StudySubject(name="Chemistry", subject_code="CHEM", is_active=False))
        repo.save_study_note(StudyNote(subject_id=sid, title="Polymers", content="Nylon-6,6"))
        repo.set_setting("study_workspace_seeded", "true")

        ws = StudyWorkspacePage(repo=repo)
        try:
            subj = repo.get_study_subject(sid)
            warn_calls = []

            def fake_warn(*args, **kwargs):
                warn_calls.append(args)
                return QMessageBox.StandardButton.Cancel

            monkeypatch.setattr(QMessageBox, "warning", fake_warn)
            assert ws._delete_subject(subj) is False
            assert len(warn_calls) == 1
            assert "PERMANENT DELETION" in warn_calls[0][2]
            assert repo.get_study_subject(sid) is not None
            assert len(repo.get_study_notes(sid)) == 1

            monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: QMessageBox.StandardButton.Yes)
            assert ws._delete_subject(subj) is True
            assert repo.get_study_subject(sid) is None
            assert repo.get_study_notes(sid) == []
        finally:
            ws.cleanup_handles()
            ws.deleteLater()
            qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            qapp.processEvents()
    finally:
        repo.close()
        Repository.set_db_path_override(None)


def test_student_space_archive_confirmation_and_selective_restore(qapp, tmp_path: Path, monkeypatch):
    Repository.set_db_path_override(tmp_path / "student_space_archive.db")
    repo = Repository()
    try:
        pps_id = repo.save_study_subject(StudySubject(name="PPS", subject_code="PPS"))
        math_id = repo.save_study_subject(StudySubject(name="Mathematics", subject_code="MATH"))
        eng_id = repo.save_study_subject(StudySubject(name="English", subject_code="ENG"))

        page = StudentWorkspacePage(repo=repo)
        try:
            # Cancel archiving leaves PPS active
            monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Cancel)
            page._archive_subject(pps_id)
            assert repo.get_study_subject(pps_id).is_active is True

            # Confirm archiving PPS and Math keeps English active
            monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
            page._archive_subject(pps_id)
            page._archive_subject(math_id)
            assert repo.get_study_subject(pps_id).is_active is False
            assert repo.get_study_subject(math_id).is_active is False
            assert repo.get_study_subject(eng_id).is_active is True

            # Verify Settings card lists both archived subjects individually and supports selective single restore
            info_calls = []
            monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: info_calls.append(a))
            page._restore_single_subject(pps_id)
            assert repo.get_study_subject(pps_id).is_active is True
            assert repo.get_study_subject(math_id).is_active is False
            assert repo.get_study_subject(pps_id).id == pps_id

            # Archive PPS again and test selective checkbox dialog (_restore_archived_subjects)
            monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
            page._archive_subject(pps_id)

            original_exec = QDialog.exec

            def choose_only_pps(dlg):
                for cb in dlg.findChildren(QCheckBox):
                    cb.setChecked(cb.text() == "PPS")
                return QDialog.DialogCode.Accepted

            monkeypatch.setattr(QDialog, "exec", choose_only_pps)
            page._restore_archived_subjects()
            monkeypatch.setattr(QDialog, "exec", original_exec)

            assert repo.get_study_subject(pps_id).is_active is True
            assert repo.get_study_subject(math_id).is_active is False
        finally:
            if hasattr(page, "cleanup_handles"):
                page.cleanup_handles()
            page.deleteLater()
            qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            qapp.processEvents()
    finally:
        repo.close()
        Repository.set_db_path_override(None)
