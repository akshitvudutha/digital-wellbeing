"""Question auto-detection, attempt debug log and the Solve workflow."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from database.models import StudyCodeAttempt, StudyQuestion, StudySubject
from database.repository import Repository
from utils.question_extractor import extract_questions, filter_new_questions, make_question_title


def test_extractor_handles_plain_explicit_and_mixed_markers():
    pages = [
        "PPS Question Bank\n1. Write a program to add two\nnumbers entered by the user.\n"
        "Sample Input: 2 3\nSample Output: 5\n2. Explain the steps:\n1. read input\n2. compute\n"
        "3. print result\nQ3) Write a program for 3.14 * r * r area of\ncircle.\nPage 1 of 2",
    ]
    qs = extract_questions(pages)
    assert [q.number for q in qs] == ["Q1", "Q2", "Q3"]
    assert qs[0].text.startswith("Write a program to add two numbers entered by the user.")
    assert "Sample Input: 2 3" in qs[0].text
    # Nested numbered steps stay inside question 2.
    assert "3. print result" in qs[1].text
    assert "area of circle" in qs[2].text
    assert all(q.page_number == 1 for q in qs)


def test_extractor_sections_restart_numbering_with_unique_labels():
    pages = [
        "Unit 1\n1. Write a program to add two numbers.\n2. Write a program to subtract two numbers.",
        "Unit 2\n1. Write a function to reverse a string.\n2) Define pointer. Give an example.",
    ]
    qs = extract_questions(pages)
    assert [q.number for q in qs] == ["Q1", "Q2", "U2 Q1", "U2 Q2"]
    assert [q.page_number for q in qs] == [1, 1, 2, 2]


def test_extractor_ignores_text_without_questions_and_dedups():
    assert extract_questions(["Introduction to C\nC is a language.\n3.14 is pi"]) == []
    qs = extract_questions(["Q1. What is a compiler?\nQ2. What is an interpreter?"])
    pairs = filter_new_questions(qs, ["what is a COMPILER?"])
    assert [exists for _q, exists in pairs] == [True, False]
    assert len(make_question_title("word " * 60)) <= 91


def test_code_attempt_debug_fields_roundtrip_and_migration(tmp_path: Path):
    db = tmp_path / "old.db"
    # Simulate a pre-3.7 database whose attempts table lacks the debug columns.
    con = sqlite3.connect(db)
    con.execute(
        "CREATE TABLE study_code_attempts (id INTEGER PRIMARY KEY AUTOINCREMENT, question_id INTEGER NOT NULL,"
        " attempt_number INTEGER NOT NULL DEFAULT 1, language TEXT NOT NULL DEFAULT 'c',"
        " filename TEXT NOT NULL DEFAULT 'solution.c', code_content TEXT NOT NULL DEFAULT '',"
        " notes TEXT NOT NULL DEFAULT '', is_final_working INTEGER NOT NULL DEFAULT 0,"
        " source TEXT NOT NULL DEFAULT 'pasted', created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')))"
    )
    con.commit()
    con.close()

    Repository.set_db_path_override(db)
    repo = Repository()
    try:
        sid = repo.save_study_subject(StudySubject(name="PPS"))
        qid = repo.save_study_question(StudyQuestion(subject_id=sid, statement="Reverse a number"))
        repo.save_code_attempt(
            StudyCodeAttempt(
                question_id=qid, code_content="int main(){}", outcome="compile_error",
                error_text="error: expected ';'", fix_notes="added semicolon",
            )
        )
        a = repo.get_code_attempts(qid)[0]
        assert (a.outcome, a.error_text, a.fix_notes) == ("compile_error", "error: expected ';'", "added semicolon")
        a.outcome = "not-a-real-outcome"
        repo.save_code_attempt(a)
        assert repo.get_code_attempts(qid)[0].outcome == "untested"
    finally:
        repo.close()
        Repository.set_db_path_override(None)


def test_detect_import_and_solve_workflow(qapp, tmp_path: Path, make_text_pdf):
    from ui.pages.study_workspace.subject_view import SubjectWorkspaceView

    Repository.set_db_path_override(tmp_path / "solve.db")
    repo = Repository()
    try:
        sid = repo.save_study_subject(StudySubject(name="PPS", subject_code="PPS", workspace_kind="programming"))
        view = SubjectWorkspaceView(repo=repo)
        view.load_subject(repo.get_study_subject(sid))
        reader = view._pdf_panel.pdf_reader_widget

        pdf = make_text_pdf(tmp_path / "bank.pdf", "Q1. Write a C program to reverse a number.")
        doc = reader.import_pdf_file(pdf)
        assert doc is not None
        found = reader.scan_questions()
        assert [q.number for q in found] == ["Q1"]
        assert not reader._detect_banner.isHidden()

        ids = view._pdf_panel.import_detected_questions(doc.id, found)
        q = repo.get_study_question(ids[0])
        assert q.document_id == doc.id and q.page_number == 1 and q.question_number == "Q1"

        # Banner "Start solving" jumps into Solve for programming subjects.
        view._open_question_from_pdf_banner(ids[0])
        coding = view._coding_panel
        assert coding._current_question.id == ids[0]

        # Attempt 1: does not compile.
        coding._editor.setPlainText("int main(){ int n = 0 return n; }")
        coding._set_outcome("compile_error", user=True)
        coding._error_edit.setPlainText("error: expected ';' before 'return'")
        coding._fix_edit.setPlainText("Added the missing semicolon")
        coding.save_new_attempt()

        # Attempt 2 starts from attempt 1's code; switching question autosaves it.
        coding.start_new_attempt()
        assert coding._current_attempt is None
        assert "return n" in coding._editor.toPlainText()
        coding._editor.setPlainText("int main(){ int n = 0; return n; }")
        coding._set_outcome("working", user=True)
        coding.flush_pending_save()

        attempts = repo.get_code_attempts(ids[0])  # newest first
        assert [a.attempt_number for a in attempts] == [2, 1]
        assert attempts[1].outcome == "compile_error"
        assert attempts[1].error_text.startswith("error: expected ';'")
        assert attempts[0].outcome == "working"

        # Mark attempt 2 final → question completed.
        coding.open_question(ids[0])
        coding._attempts_list.setCurrentRow(1)
        coding._mark_selected_attempt_final()
        assert repo.get_code_attempts(ids[0])[0].is_final_working
        assert repo.get_study_question(ids[0]).status == "completed"

        # Rough work from the Solve view opens the rough book for this question.
        coding._emit_open_rough()
        assert view._practice_panel.current_view() == view._practice_panel.VIEW_ROUGH
        assert view._rough_panel._current_page.question_id == ids[0]
        view.cleanup_handles()
    finally:
        repo.close()
        Repository.set_db_path_override(None)


def test_reader_paints_white_paper_under_transparent_pdf(qapp, tmp_path: Path, make_text_pdf):
    from PySide6.QtGui import QColor
    from ui.widgets.pdf_reader_widget import PdfReaderWidget

    Repository.set_db_path_override(tmp_path / "reader.db")
    repo = Repository()
    try:
        sid = repo.save_study_subject(StudySubject(name="Maths"))
        reader = PdfReaderWidget(repo=repo)
        reader.resize(900, 700)
        reader.set_subject(sid)
        reader.import_pdf_file(make_text_pdf(tmp_path / "m.pdf", "Q1. Integrate x dx."))
        img = reader._canvas._page_image
        assert img is not None and not img.isNull()
        # Corner of the page must be white paper, not transparent/dark.
        assert QColor(img.pixel(2, 2)).lightness() > 240
        reader.close_document_handles()
    finally:
        repo.close()
        Repository.set_db_path_override(None)


def test_rough_eraser_drag_is_one_undo_step(qapp):
    from PySide6.QtCore import QPointF
    from ui.widgets.rough_notebook import RoughCanvasWidget

    cv = RoughCanvasWidget()
    cv.load_items([
        {"type": "pen", "color": "auto", "size": 3, "points": [[10, 10], [20, 20]]},
        {"type": "pen", "color": "auto", "size": 3, "points": [[100, 10], [110, 20]]},
    ])
    cv.set_tool("eraser")
    cv._dragging = True
    cv._erase_undo_pushed = False
    cv._erase_near(QPointF(12, 12))
    cv._erase_near(QPointF(102, 12))
    cv._dragging = False
    assert cv.export_items() == []
    cv.undo()
    assert len(cv.export_items()) == 2
    # Canvas grows to fill a larger viewport.
    cv.fit_to_viewport(1400, 900)
    assert cv.width() >= 1400 and cv.height() >= 900


def test_music_links_and_saved_playlists(qapp):
    from ui.widgets.study_music_bar import StudyMusicBar
    from utils.media_keys import normalize_music_link, spotify_app_uri

    assert normalize_music_link("open.spotify.com/playlist/37i9dQ?si=x").startswith("https://open.spotify.com/")
    assert normalize_music_link("https://music.youtube.com/playlist?list=PL1") is not None
    assert normalize_music_link("https://evil.example.com/x") is None
    assert normalize_music_link("javascript:alert(1)") is None
    assert spotify_app_uri("https://open.spotify.com/playlist/37i9dQ?si=x") == "spotify:playlist:37i9dQ"
    assert spotify_app_uri("https://music.youtube.com/watch?v=1") is None

    class _Mem:
        def __init__(self):
            self.d = {}

        def get(self, k, default=""):
            return self.d.get(k, default)

        def set(self, k, v):
            self.d[k] = v

    bar = StudyMusicBar(settings=_Mem())
    assert bar.add_playlist("Lofi", "https://open.spotify.com/playlist/abc")
    assert not bar.add_playlist("Bad", "https://example.com/x")
    assert [p["name"] for p in bar.playlists()] == ["Lofi"]
    bar.remove_playlist(bar.playlists()[0]["url"])
    assert bar.playlists() == []
    bar.shutdown()


def test_extractor_strips_running_headers_and_keeps_heading_titles():
    hdr = "C PROGRAMMING / PRACTICE SET MADE FOR AKSHIT | QUESTIONS ONLY"
    pages = [
        f"{hdr}\n69. Sum array elements\nFind the sum of all elements in an array.\nSample input 1 2 3\nPage 8",
        f"{hdr}\n70. Multiply array elements\nFind the product of all elements in an array.\nSample input 1 2 3 4 5\nPage 9",
        f"{hdr}\n71. Average array elements\nFind the average.\nPage 10",
    ]
    qs = extract_questions(pages)
    assert [q.number for q in qs] == ["Q69", "Q70", "Q71"]
    assert qs[1].title == "Multiply array elements"
    assert qs[1].text.splitlines()[1] == "Find the product of all elements in an array."
    assert all("PRACTICE SET" not in q.text for q in qs)



def test_reimport_updates_existing_question_text_instead_of_duplicating(qapp, tmp_path: Path, make_text_pdf):
    from ui.pages.study_workspace.pdf_questions_panel import PdfQuestionsPanel
    from utils.question_extractor import DetectedQuestion

    Repository.set_db_path_override(tmp_path / "reimport.db")
    repo = Repository()
    try:
        sid = repo.save_study_subject(StudySubject(name="PPS"))
        doc = repo.import_study_pdf(sid, make_text_pdf(tmp_path / "set.pdf", "70. Multiply array elements"))
        panel = PdfQuestionsPanel(repo=repo)
        panel.set_subject(sid)
        old_id = repo.save_study_question(StudyQuestion(
            subject_id=sid, document_id=doc.id, page_number=9, question_number="Q70",
            title="Multiply array elements Find", status="completed",
            statement="Multiply array elements Find the product. C PROGRAMMING / PRACTICE SET",
        ))
        clean = DetectedQuestion("Q70", "Multiply array elements\nFind the product.", 9)
        new = DetectedQuestion("Q71", "Average array elements\nFind the average.", 10)
        ids = panel.import_detected_questions(doc.id, [clean, new])

        assert ids[0] == old_id and len(repo.get_study_questions(sid)) == 2
        q = repo.get_study_question(old_id)
        assert q.title == "Multiply array elements"
        assert "PRACTICE SET" not in q.statement
        assert q.status == "completed"  # progress kept
        panel.cleanup_handles()
    finally:
        repo.close()
        Repository.set_db_path_override(None)


def test_short_title_drops_boilerplate():
    from utils.question_extractor import short_title

    assert short_title("Write a C program to reverse a given integer number.") == "Reverse a given integer number"
    assert short_title("Write a recursive function to compute the factorial.") == "Compute the factorial"
    assert short_title("Multiply array elements") == "Multiply array elements"
