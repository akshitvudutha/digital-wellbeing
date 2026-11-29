"""Tests for Student Study Workspace SQLite schema, migrations, storage, and repository APIs."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from PySide6.QtGui import QPageSize, QPainter, QPdfWriter

from database.models import (
    CalculatorHistoryEntry,
    DeepWorkSession,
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


@pytest.fixture
def repo(tmp_path: Path):
    Repository.set_db_path_override(tmp_path / "study_ws_repo.db")
    instance = Repository()
    yield instance
    instance.close()
    Repository.set_db_path_override(None)


def _create_sample_pdf(path: Path, text: str = "Sample study question") -> Path:
    writer = QPdfWriter(str(path))
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    painter = QPainter(writer)
    painter.drawText(80, 120, text)
    painter.end()
    return path


def test_default_subjects_and_pps_topics_seed_once(repo):
    seeded = repo.ensure_default_workspace_subjects()
    names = {s.name for s in seeded}
    assert "PPS (Programming for Problem Solving)" in names
    assert "Mathematics" in names
    assert "EDC" in names
    assert "Chemistry" in names
    assert "English" in names

    pps = next(s for s in seeded if s.subject_code == "PPS")
    topics = repo.get_study_topics(pps.id)
    topic_names = [t.name for t in topics]
    for expected in (
        "Fundamentals",
        "Conditionals",
        "Loops",
        "Number Logic",
        "Switch Case",
        "Arrays",
        "Strings",
        "Functions",
        "Pointers",
        "Structures",
        "Matrices",
    ):
        assert expected in topic_names

    # Deleting a seeded subject stays deleted across re-calls
    eng = next(s for s in seeded if s.name == "English")
    assert repo.delete_study_subject(eng.id)
    seeded_again = repo.ensure_default_workspace_subjects()
    assert all(s.name != "English" for s in seeded_again)


def test_legacy_study_subjects_migration_adds_workspace_columns(tmp_path: Path):
    legacy_db = tmp_path / "legacy_v36.db"
    conn = sqlite3.connect(legacy_db)
    conn.execute(
        """
        CREATE TABLE study_subjects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL COLLATE NOCASE UNIQUE,
            color TEXT NOT NULL DEFAULT '#10B981',
            daily_target_minutes INTEGER NOT NULL DEFAULT 0,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
        )
        """
    )
    conn.execute("INSERT INTO study_subjects (name, color) VALUES ('Mathematics', '#8B5CF6')")
    conn.commit()
    conn.close()

    Repository.set_db_path_override(legacy_db)
    migrated = Repository()
    try:
        subjects = migrated.get_study_subjects()
        assert len(subjects) == 1
        assert subjects[0].name == "Mathematics"
        assert subjects[0].icon_name == "book"
        seeded = migrated.ensure_default_workspace_subjects()
        math = next(s for s in seeded if s.name == "Mathematics")
        assert math.subject_code == "MATH"
        assert len(seeded) == 5
    finally:
        migrated.close()
        Repository.set_db_path_override(None)


def test_full_connected_study_workflow_persistence(repo, qapp, tmp_path: Path):
    subjects = repo.ensure_default_workspace_subjects()
    pps = next(s for s in subjects if s.subject_code == "PPS")
    arrays = next(t for t in repo.get_study_topics(pps.id) if t.name == "Arrays")

    # 1. Note CRUD & search
    note = StudyNote(
        subject_id=pps.id,
        topic_id=arrays.id,
        title="Array traversal pointers",
        content="# 1D Arrays\nRemember zero-based indexing in C.",
        is_pinned=True,
    )
    nid = repo.save_study_note(note)
    assert repo.get_study_note(nid).is_pinned is True
    assert len(repo.get_study_notes(pps.id, search="zero-based")) == 1

    # 2. PDF Import & original preservation
    src_pdf = _create_sample_pdf(tmp_path / "pps_lab.pdf", "Q61. Find Array Length in C")
    original_bytes = src_pdf.read_bytes()
    doc = repo.import_study_pdf(pps.id, src_pdf, title="PPS Question Bank", topic_id=arrays.id)
    assert doc.id is not None
    assert doc.page_count == 1
    assert src_pdf.read_bytes() == original_bytes
    managed_pdf = repo.study_storage.resolve(doc.stored_rel_path)
    assert managed_pdf.exists()
    assert managed_pdf != src_pdf

    # Highlight + bookmark persistence
    annot = StudyPdfAnnotation(
        document_id=doc.id,
        page_number=1,
        kind="highlight",
        selected_text="Q61. Find Array Length in C",
        note_text="Important lab question",
        rects_json=json.dumps([[0.1, 0.1, 0.5, 0.15]]),
    )
    repo.save_pdf_annotation(annot)
    bm = StudyPdfAnnotation(document_id=doc.id, page_number=1, kind="bookmark", note_text="Arrays Q61")
    repo.save_pdf_annotation(bm)
    assert len(repo.get_pdf_annotations(doc.id)) == 2

    # 3. Question linked to PDF page + Code attempts + Attachment
    q = StudyQuestion(
        subject_id=pps.id,
        topic_id=arrays.id,
        document_id=doc.id,
        page_number=1,
        question_number="Q61",
        title="Find Array Length",
        statement="Write a C program to find array length using sizeof.",
        status="practicing",
        personal_notes="Check sizeof(arr) / sizeof(arr[0])",
    )
    qid = repo.save_study_question(q)

    att_file = tmp_path / "test_input.txt"
    att_file.write_text("5\n1 2 3 4 5\n", encoding="utf-8")
    att = repo.add_question_attachment(qid, att_file)
    assert repo.study_storage.resolve(att.stored_rel_path).exists()
    assert len(repo.get_question_attachments(qid)) == 1

    a1 = StudyCodeAttempt(
        question_id=qid,
        filename="q61_try1.c",
        code_content="#include <stdio.h>\nint main(){return 0;}\n",
        notes="Initial stub",
        source="pasted",
    )
    a2 = StudyCodeAttempt(
        question_id=qid,
        filename="q61_final.c",
        code_content="#include <stdio.h>\nint main(){int a[]={1,2,3}; printf(\"%zu\", sizeof(a)/sizeof(a[0]));}\n",
        notes="Working solution from VS Code",
        is_final_working=True,
        source="uploaded",
    )
    id1 = repo.save_code_attempt(a1)
    id2 = repo.save_code_attempt(a2)
    attempts = repo.get_code_attempts(qid)
    assert [a.attempt_number for a in attempts] == [2, 1]
    assert attempts[0].is_final_working is True and attempts[1].is_final_working is False
    assert repo.mark_code_attempt_final_working(id1)
    assert [a.is_final_working for a in repo.get_code_attempts(qid)] == [False, True]
    assert repo.mark_code_attempt_final_working(id2)

    repo.set_study_question_status(qid, "completed")
    assert repo.get_study_question(qid).status == "completed"

    # 4. Formula, Rough page, Mistake, Calculator history
    fid = repo.save_study_formula(
        StudyFormula(
            subject_id=pps.id,
            topic_id=arrays.id,
            unit_name="Arrays",
            name="Array Element Count",
            expression=r"N = \frac{\text{sizeof}(arr)}{\text{sizeof}(arr[0])}",
            variables_desc="arr: fixed array",
            is_favourite=True,
        )
    )
    assert len(repo.get_study_formulas(pps.id, favourites_only=True)) == 1

    rpid = repo.save_rough_page(
        StudyRoughPage(
            subject_id=pps.id,
            topic_id=arrays.id,
            question_id=qid,
            title="Dry Run Q61",
            strokes_json=json.dumps([{"type": "stroke", "points": [[10, 10], [40, 40]]}]),
            background_style="grid",
        )
    )
    assert repo.get_rough_page(rpid).question_id == qid

    mid = repo.save_study_mistake(
        StudyMistake(
            subject_id=pps.id,
            topic_id=arrays.id,
            question_id=qid,
            question_text="Using sizeof(arr) inside a helper function parameter",
            wrong_attempt="sizeof(arr) returns pointer size",
            correct_approach="Pass array length explicitly as n",
            student_explanation="Arrays decay to pointers when passed to functions",
            revision_status="needs_revision",
        )
    )
    queue = repo.get_revision_queue(pps.id)
    assert len(queue["mistakes"]) == 1
    assert repo.mark_mistake_reviewed(mid, "mastered")
    assert repo.get_revision_queue(pps.id)["mistakes"] == []

    repo.record_calculator_history(
        CalculatorHistoryEntry(subject_id=pps.id, expression="sin(30)", result_text="0.5", angle_mode="DEG")
    )
    assert len(repo.get_calculator_history()) == 1

    # 5. Subject dashboard summary numbers match actual DB rows
    summary = next(row for row in repo.get_all_subjects_workspace_summary() if row["subject"].id == pps.id)
    assert summary["notes_count"] == 1
    assert summary["docs_count"] == 1
    assert summary["questions_total"] == 1
    assert summary["questions_completed"] == 1
    assert summary["progress_pct"] == 100
    assert summary["formulas_count"] == 1
    assert summary["rough_pages_count"] == 1
    assert summary["mistakes_total"] == 1
    assert summary["mistakes_pending"] == 0

    # Deleting document clears managed PDF from disk while preserving question
    assert repo.delete_study_document(doc.id)
    assert not managed_pdf.exists()
    assert repo.get_study_question(qid).document_id is None

    # Preserves focus sessions on permanent subject deletion
    now = datetime.now()
    repo.record_deep_work_session(
        DeepWorkSession(
            goal="Solve Q61",
            preset="25/5",
            target_work_s=1500,
            actual_work_s=1200,
            actual_break_s=0,
            intervals_completed=1,
            total_intervals=1,
            status="completed",
            started_at=now - timedelta(minutes=20),
            ended_at=now,
            subject_id=pps.id,
            study_mode="study",
        )
    )
    assert repo.delete_study_subject(pps.id)
    assert repo.get_study_subject(pps.id) is None
    assert len(repo.get_student_study_sessions_for_range(now.date(), now.date())) == 1
