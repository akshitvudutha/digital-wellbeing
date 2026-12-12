"""Repository mixin for the Student Study Workspace persistence layer."""
from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from core.logger import logger

from database.models import (
    CODE_ATTEMPT_OUTCOMES,
    CalculatorHistoryEntry,
    StudyCodeAttempt,
    StudyDocument,
    StudyFormula,
    StudyMistake,
    StudyNote,
    StudyPdfAnnotation,
    StudyQuestion,
    StudyQuestionAttachment,
    StudyRoughPage,
    StudySubject,
    StudyTopic,
)


DEFAULT_WORKSPACE_SUBJECTS = [
    {
        "name": "PPS (Programming for Problem Solving)",
        "subject_code": "PPS",
        "color": "#3B82F6",
        "icon_name": "code",
        "workspace_kind": "programming",
        "description": "C programming logic, arrays, pointers, structures & problem sets",
        "topics": [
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
        ],
    },
    {
        "name": "Mathematics",
        "subject_code": "MATH",
        "color": "#8B5CF6",
        "icon_name": "formula",
        "workspace_kind": "math",
        "description": "Calculus, linear algebra, differential equations & theorems",
        "topics": [],
    },
    {
        "name": "EDC",
        "subject_code": "EDC",
        "color": "#F59E0B",
        "icon_name": "system",
        "workspace_kind": "engineering",
        "description": "Electronic Devices & Circuits — diodes, BJT, FET & biasing",
        "topics": [],
    },
    {
        "name": "Chemistry",
        "subject_code": "CHEM",
        "color": "#10B981",
        "icon_name": "leaf",
        "workspace_kind": "science",
        "description": "Electrochemistry, molecular orbitals, polymers & engineering chemistry",
        "topics": [],
    },
    {
        "name": "English",
        "subject_code": "ENG",
        "color": "#EC4899",
        "icon_name": "book",
        "workspace_kind": "language",
        "description": "Technical communication, comprehension, grammar & writing",
        "topics": [],
    },
]

_VALID_QUESTION_STATUSES = {"not_started", "practicing", "completed", "needs_revision"}
_VALID_DIFFICULTIES = {"easy", "medium", "hard"}
_VALID_BG_STYLES = {"blank", "grid", "ruled", "dots"}
_VALID_MISTAKE_STATUSES = {"unreviewed", "needs_revision", "mastered"}
_VALID_ANNOTATION_KINDS = {"highlight", "bookmark", "note"}


def _clean_outcome(raw: Optional[str]) -> str:
    value = (raw or "").strip().lower()
    return value if value in CODE_ATTEMPT_OUTCOMES else "untested"


def _parse_dt(raw: Optional[str]) -> Optional[datetime]:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw)
    except (TypeError, ValueError):
        return None


class StudyWorkspaceRepositoryMixin:
    """Data-access methods mixed into database.repository.Repository."""

    @property
    def study_storage(self):
        return self._study_storage

    # ─── Seeding & Subject Workspace Metadata ──────────────────────────────

    def ensure_default_workspace_subjects(self) -> List[StudySubject]:
        """Seed the 5 canonical study subjects and PPS topics once for new workspaces."""
        if self.get_setting("study_workspace_seeded") == "true":
            return self.get_study_subjects(active_only=True)

        existing = {s.name.strip().lower(): s for s in self.get_study_subjects(active_only=False)}
        with self._write_lock:
            for item in DEFAULT_WORKSPACE_SUBJECTS:
                key = item["name"].lower()
                # Also match short legacy alias for PPS if user created "PPS"
                matched = existing.get(key)
                if matched is None and item["subject_code"] == "PPS":
                    matched = existing.get("pps")

                if matched is None:
                    subj = StudySubject(
                        name=item["name"],
                        subject_code=item["subject_code"],
                        color=item["color"],
                        icon_name=item["icon_name"],
                        workspace_kind=item["workspace_kind"],
                        description=item["description"],
                        daily_target_minutes=60,
                        weekly_target_minutes=300,
                        is_active=True,
                    )
                    subj_id = self.save_study_subject(subj)
                else:
                    subj_id = matched.id
                    changed = False
                    if not matched.subject_code:
                        matched.subject_code = item["subject_code"]
                        changed = True
                    if not matched.description:
                        matched.description = item["description"]
                        changed = True
                    if matched.workspace_kind == "general":
                        matched.workspace_kind = item["workspace_kind"]
                        changed = True
                    if matched.icon_name == "book" and item["icon_name"] != "book":
                        matched.icon_name = item["icon_name"]
                        changed = True
                    if changed:
                        self.save_study_subject(matched)

                if subj_id and item["topics"]:
                    existing_topics = {
                        t.name.strip().lower() for t in self.get_study_topics(subj_id)
                    }
                    for order, topic_name in enumerate(item["topics"]):
                        if topic_name.lower() not in existing_topics:
                            self.save_study_topic(
                                StudyTopic(
                                    subject_id=subj_id,
                                    unit_name="Core Practice",
                                    name=topic_name,
                                    sort_order=order,
                                )
                            )

            self.set_setting("study_workspace_seeded", "true")
        return self.get_study_subjects(active_only=True)

    def find_matching_archived_subject(
        self, name: str, subject_code: str = ""
    ) -> Optional[StudySubject]:
        """Find an archived subject matching by normalized name or canonical PPS identity."""
        norm_name = (name or "").strip().lower()
        norm_code = (subject_code or "").strip().upper()
        archived = [s for s in self.get_study_subjects(active_only=False) if not s.is_active]
        for s in archived:
            if norm_name and s.name.strip().lower() == norm_name:
                return s
        pps_aliases = {"pps", "pps (programming for problem solving)"}
        if norm_name in pps_aliases or norm_code == "PPS":
            for s in archived:
                if s.name.strip().lower() in pps_aliases or s.subject_code.strip().upper() == "PPS":
                    return s
        return None

    def delete_study_subject(self, subject_id: int) -> bool:
        """Permanently delete a subject and its workspace data (focus sessions keep NULL subject_id)."""
        with self._write_lock:
            with self._cursor() as cur:
                cur.execute(
                    "SELECT stored_rel_path FROM study_documents WHERE subject_id=?",
                    (subject_id,),
                )
                doc_paths = [row["stored_rel_path"] for row in cur.fetchall()]

                cur.execute(
                    """
                    SELECT a.stored_rel_path
                    FROM study_question_attachments a
                    JOIN study_questions q ON q.id = a.question_id
                    WHERE q.subject_id=?
                    """,
                    (subject_id,),
                )
                att_paths = [row["stored_rel_path"] for row in cur.fetchall()]

                cur.execute("DELETE FROM study_subjects WHERE id=?", (subject_id,))
                deleted = cur.rowcount > 0

        if deleted:
            for rel in doc_paths + att_paths:
                self._study_storage.delete_stored_file(rel)
            self._study_storage.delete_subject_directory(subject_id)
        return deleted

    def get_all_subjects_workspace_summary(self, active_only: bool = True) -> List[dict]:
        """Return subject rows enriched with real counts from notes, PDFs, topics, questions, formulas, and mistakes."""
        subjects = self.get_study_subjects(active_only=active_only)
        if not subjects:
            return []

        with self._cursor() as cur:
            def _counts_by_subject(sql: str) -> Dict[int, sqlite3.Row]:
                cur.execute(sql)
                return {int(r["subject_id"]): r for r in cur.fetchall()}

            topics_map = _counts_by_subject(
                "SELECT subject_id, COUNT(*) AS total, SUM(CASE WHEN is_completed=1 THEN 1 ELSE 0 END) AS done FROM study_topics GROUP BY subject_id"
            )
            notes_map = _counts_by_subject(
                "SELECT subject_id, COUNT(*) AS total FROM study_notes GROUP BY subject_id"
            )
            docs_map = _counts_by_subject(
                "SELECT subject_id, COUNT(*) AS total FROM study_documents GROUP BY subject_id"
            )
            q_map = _counts_by_subject(
                """
                SELECT subject_id,
                       COUNT(*) AS total,
                       SUM(CASE WHEN status='completed' THEN 1 ELSE 0 END) AS completed,
                       SUM(CASE WHEN status='practicing' THEN 1 ELSE 0 END) AS practicing,
                       SUM(CASE WHEN status='needs_revision' OR needs_revision=1 THEN 1 ELSE 0 END) AS needs_revision
                FROM study_questions
                GROUP BY subject_id
                """
            )
            formula_map = _counts_by_subject(
                "SELECT subject_id, COUNT(*) AS total FROM study_formulas GROUP BY subject_id"
            )
            rough_map = _counts_by_subject(
                "SELECT subject_id, COUNT(*) AS total FROM study_rough_pages GROUP BY subject_id"
            )
            mistake_map = _counts_by_subject(
                """
                SELECT subject_id,
                       COUNT(*) AS total,
                       SUM(CASE WHEN revision_status != 'mastered' THEN 1 ELSE 0 END) AS pending
                FROM study_mistakes
                GROUP BY subject_id
                """
            )

        summaries = []
        for s in subjects:
            sid = s.id or 0
            tr = topics_map.get(sid)
            qr = q_map.get(sid)
            mr = mistake_map.get(sid)

            q_total = int(qr["total"] or 0) if qr else 0
            q_completed = int(qr["completed"] or 0) if qr else 0
            q_practicing = int(qr["practicing"] or 0) if qr else 0
            q_revision = int(qr["needs_revision"] or 0) if qr else 0
            t_total = int(tr["total"] or 0) if tr else 0
            t_done = int(tr["done"] or 0) if tr else 0

            # Progress is derived strictly from real question completion (or topics if no questions yet)
            if q_total > 0:
                progress_pct = int(round(q_completed / q_total * 100))
            elif t_total > 0:
                progress_pct = int(round(t_done / t_total * 100))
            else:
                progress_pct = 0

            summaries.append({
                "subject": s,
                "topics_total": t_total,
                "topics_completed": t_done,
                "notes_count": int(notes_map[sid]["total"]) if sid in notes_map else 0,
                "docs_count": int(docs_map[sid]["total"]) if sid in docs_map else 0,
                "questions_total": q_total,
                "questions_completed": q_completed,
                "questions_practicing": q_practicing,
                "questions_revision": q_revision,
                "formulas_count": int(formula_map[sid]["total"]) if sid in formula_map else 0,
                "rough_pages_count": int(rough_map[sid]["total"]) if sid in rough_map else 0,
                "mistakes_total": int(mr["total"]) if mr else 0,
                "mistakes_pending": int(mr["pending"] or 0) if mr else 0,
                "progress_pct": progress_pct,
            })
        return summaries

    # ─── Topics / Units ─────────────────────────────────────────────────────

    def save_study_topic(self, topic: StudyTopic) -> int:
        name = topic.name.strip()
        if not name:
            raise ValueError("Enter a topic name.")
        unit = topic.unit_name.strip()
        with self._write_lock:
            with self._cursor() as cur:
                if topic.id is None:
                    cur.execute(
                        """
                        INSERT INTO study_topics
                            (subject_id, unit_name, name, description, sort_order, is_completed)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            topic.subject_id,
                            unit,
                            name,
                            topic.description.strip(),
                            int(topic.sort_order),
                            int(topic.is_completed),
                        ),
                    )
                    topic.id = cur.lastrowid
                    topic.name = name
                    topic.unit_name = unit
                    return cur.lastrowid or 0
                cur.execute(
                    """
                    UPDATE study_topics
                    SET unit_name=?, name=?, description=?, sort_order=?, is_completed=?,
                        updated_at=datetime('now', 'localtime')
                    WHERE id=?
                    """,
                    (
                        unit,
                        name,
                        topic.description.strip(),
                        int(topic.sort_order),
                        int(topic.is_completed),
                        topic.id,
                    ),
                )
                if cur.rowcount == 0:
                    raise ValueError("This topic no longer exists.")
                topic.name = name
                topic.unit_name = unit
                return topic.id

    def get_study_topics(self, subject_id: int) -> List[StudyTopic]:
        with self._cursor() as cur:
            cur.execute(
                """
                SELECT * FROM study_topics
                WHERE subject_id=?
                ORDER BY sort_order ASC, id ASC
                """,
                (subject_id,),
            )
            return [self._row_to_study_topic(r) for r in cur.fetchall()]

    def set_study_topic_completed(self, topic_id: int, completed: bool) -> bool:
        with self._write_lock:
            with self._cursor() as cur:
                cur.execute(
                    """
                    UPDATE study_topics
                    SET is_completed=?, updated_at=datetime('now', 'localtime')
                    WHERE id=?
                    """,
                    (int(completed), topic_id),
                )
                return cur.rowcount > 0

    def delete_study_topic(self, topic_id: int) -> bool:
        with self._write_lock:
            with self._cursor() as cur:
                cur.execute("DELETE FROM study_topics WHERE id=?", (topic_id,))
                return cur.rowcount > 0

    @staticmethod
    def _row_to_study_topic(row: sqlite3.Row) -> StudyTopic:
        return StudyTopic(
            id=row["id"],
            subject_id=row["subject_id"],
            unit_name=row["unit_name"],
            name=row["name"],
            description=row["description"],
            sort_order=int(row["sort_order"]),
            is_completed=bool(row["is_completed"]),
            created_at=_parse_dt(row["created_at"]),
            updated_at=_parse_dt(row["updated_at"]),
        )

    # ─── Subject Notes ──────────────────────────────────────────────────────

    def save_study_note(self, note: StudyNote) -> int:
        title = note.title.strip() or "Untitled Note"
        with self._write_lock:
            with self._cursor() as cur:
                if note.id is None:
                    cur.execute(
                        """
                        INSERT INTO study_notes
                            (subject_id, topic_id, title, content, note_type, is_pinned)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            note.subject_id,
                            note.topic_id,
                            title,
                            note.content,
                            note.note_type or "markdown",
                            int(note.is_pinned),
                        ),
                    )
                    note.id = cur.lastrowid
                    note.title = title
                    return cur.lastrowid or 0
                cur.execute(
                    """
                    UPDATE study_notes
                    SET topic_id=?, title=?, content=?, note_type=?, is_pinned=?,
                        updated_at=datetime('now', 'localtime')
                    WHERE id=?
                    """,
                    (
                        note.topic_id,
                        title,
                        note.content,
                        note.note_type or "markdown",
                        int(note.is_pinned),
                        note.id,
                    ),
                )
                if cur.rowcount == 0:
                    raise ValueError("This note no longer exists.")
                note.title = title
                return note.id

    def get_study_notes(
        self, subject_id: int, topic_id: Optional[int] = None, search: str = ""
    ) -> List[StudyNote]:
        sql = "SELECT * FROM study_notes WHERE subject_id=?"
        params: list = [subject_id]
        if topic_id is not None:
            sql += " AND topic_id=?"
            params.append(topic_id)
        if search.strip():
            like = f"%{search.strip()}%"
            sql += " AND (title LIKE ? OR content LIKE ?)"
            params.extend([like, like])
        sql += " ORDER BY is_pinned DESC, updated_at DESC, id DESC"
        with self._cursor() as cur:
            cur.execute(sql, params)
            return [self._row_to_study_note(r) for r in cur.fetchall()]

    def get_study_note(self, note_id: int) -> Optional[StudyNote]:
        with self._cursor() as cur:
            cur.execute("SELECT * FROM study_notes WHERE id=?", (note_id,))
            row = cur.fetchone()
            return self._row_to_study_note(row) if row else None

    def delete_study_note(self, note_id: int) -> bool:
        with self._write_lock:
            with self._cursor() as cur:
                cur.execute("DELETE FROM study_notes WHERE id=?", (note_id,))
                return cur.rowcount > 0

    @staticmethod
    def _row_to_study_note(row: sqlite3.Row) -> StudyNote:
        return StudyNote(
            id=row["id"],
            subject_id=row["subject_id"],
            topic_id=row["topic_id"],
            title=row["title"],
            content=row["content"],
            note_type=row["note_type"],
            is_pinned=bool(row["is_pinned"]),
            created_at=_parse_dt(row["created_at"]),
            updated_at=_parse_dt(row["updated_at"]),
        )

    # ─── PDF Documents & Annotations ────────────────────────────────────────

    def import_study_pdf(
        self,
        subject_id: int,
        source_path: Path,
        title: str = "",
        topic_id: Optional[int] = None,
        page_count: int = 0,
    ) -> StudyDocument:
        """Copy original PDF into managed workspace storage and persist metadata in SQLite."""
        src = Path(source_path)
        rel_path, original_name, size_bytes = self._study_storage.import_pdf(src, subject_id)

        if page_count <= 0:
            try:
                from pypdf import PdfReader
                reader = PdfReader(str(self._study_storage.resolve(rel_path)))
                page_count = len(reader.pages)
            except ImportError as exc:
                logger.warning("PDF page count unavailable (pypdf not installed): %s", exc)
                page_count = 0
            except Exception as exc:
                logger.warning("Could not read page count for %s: %s", original_name, exc)
                page_count = 0

        doc = StudyDocument(
            subject_id=subject_id,
            topic_id=topic_id,
            title=title.strip() or Path(original_name).stem,
            original_filename=original_name,
            stored_rel_path=rel_path,
            original_source_path=str(src),
            page_count=page_count,
            file_size_bytes=size_bytes,
            last_page=1,
            last_zoom=1.0,
        )
        self.save_study_document(doc)
        return doc

    def save_study_document(self, doc: StudyDocument) -> int:
        title = doc.title.strip() or doc.original_filename
        with self._write_lock:
            with self._cursor() as cur:
                if doc.id is None:
                    cur.execute(
                        """
                        INSERT INTO study_documents
                            (subject_id, topic_id, title, original_filename, stored_rel_path,
                             original_source_path, page_count, file_size_bytes, last_page, last_zoom)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            doc.subject_id,
                            doc.topic_id,
                            title,
                            doc.original_filename,
                            doc.stored_rel_path,
                            doc.original_source_path,
                            int(doc.page_count),
                            int(doc.file_size_bytes),
                            max(1, int(doc.last_page)),
                            float(doc.last_zoom),
                        ),
                    )
                    doc.id = cur.lastrowid
                    doc.title = title
                    return cur.lastrowid or 0
                cur.execute(
                    """
                    UPDATE study_documents
                    SET topic_id=?, title=?, page_count=?, last_page=?, last_zoom=?,
                        updated_at=datetime('now', 'localtime')
                    WHERE id=?
                    """,
                    (
                        doc.topic_id,
                        title,
                        int(doc.page_count),
                        max(1, int(doc.last_page)),
                        float(doc.last_zoom),
                        doc.id,
                    ),
                )
                doc.title = title
                return doc.id

    def update_document_view_state(
        self, document_id: int, last_page: int, last_zoom: float, page_count: Optional[int] = None
    ) -> bool:
        with self._write_lock:
            with self._cursor() as cur:
                if page_count is not None and page_count > 0:
                    cur.execute(
                        """
                        UPDATE study_documents
                        SET last_page=?, last_zoom=?, page_count=?, updated_at=datetime('now', 'localtime')
                        WHERE id=?
                        """,
                        (max(1, int(last_page)), float(last_zoom), int(page_count), document_id),
                    )
                else:
                    cur.execute(
                        """
                        UPDATE study_documents
                        SET last_page=?, last_zoom=?, updated_at=datetime('now', 'localtime')
                        WHERE id=?
                        """,
                        (max(1, int(last_page)), float(last_zoom), document_id),
                    )
                return cur.rowcount > 0

    def get_study_documents(
        self, subject_id: int, topic_id: Optional[int] = None
    ) -> List[StudyDocument]:
        sql = "SELECT * FROM study_documents WHERE subject_id=?"
        params: list = [subject_id]
        if topic_id is not None:
            sql += " AND topic_id=?"
            params.append(topic_id)
        sql += " ORDER BY updated_at DESC, id DESC"
        with self._cursor() as cur:
            cur.execute(sql, params)
            return [self._row_to_study_document(r) for r in cur.fetchall()]

    def get_study_document(self, document_id: int) -> Optional[StudyDocument]:
        with self._cursor() as cur:
            cur.execute("SELECT * FROM study_documents WHERE id=?", (document_id,))
            row = cur.fetchone()
            return self._row_to_study_document(row) if row else None

    def delete_study_document(self, document_id: int) -> bool:
        with self._write_lock:
            with self._cursor() as cur:
                cur.execute(
                    "SELECT stored_rel_path FROM study_documents WHERE id=?",
                    (document_id,),
                )
                row = cur.fetchone()
                if row is None:
                    return False
                rel = row["stored_rel_path"]
                cur.execute("DELETE FROM study_documents WHERE id=?", (document_id,))
                deleted = cur.rowcount > 0
        if deleted:
            self._study_storage.delete_stored_file(rel)
        return deleted

    @staticmethod
    def _row_to_study_document(row: sqlite3.Row) -> StudyDocument:
        return StudyDocument(
            id=row["id"],
            subject_id=row["subject_id"],
            topic_id=row["topic_id"],
            title=row["title"],
            original_filename=row["original_filename"],
            stored_rel_path=row["stored_rel_path"],
            original_source_path=row["original_source_path"],
            page_count=int(row["page_count"]),
            file_size_bytes=int(row["file_size_bytes"]),
            last_page=int(row["last_page"]),
            last_zoom=float(row["last_zoom"]),
            created_at=_parse_dt(row["created_at"]),
            updated_at=_parse_dt(row["updated_at"]),
        )

    def save_pdf_annotation(self, annotation: StudyPdfAnnotation) -> int:
        if annotation.kind not in _VALID_ANNOTATION_KINDS:
            raise ValueError("Annotation kind must be highlight, bookmark, or note.")
        if annotation.page_number < 1:
            raise ValueError("PDF page number must be 1 or greater.")
        with self._write_lock:
            with self._cursor() as cur:
                if annotation.id is None:
                    cur.execute(
                        """
                        INSERT INTO study_pdf_annotations
                            (document_id, page_number, kind, color, selected_text, note_text, rects_json)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            annotation.document_id,
                            int(annotation.page_number),
                            annotation.kind,
                            annotation.color,
                            annotation.selected_text,
                            annotation.note_text,
                            annotation.rects_json or "[]",
                        ),
                    )
                    annotation.id = cur.lastrowid
                    return cur.lastrowid or 0
                cur.execute(
                    """
                    UPDATE study_pdf_annotations
                    SET page_number=?, kind=?, color=?, selected_text=?, note_text=?, rects_json=?
                    WHERE id=?
                    """,
                    (
                        int(annotation.page_number),
                        annotation.kind,
                        annotation.color,
                        annotation.selected_text,
                        annotation.note_text,
                        annotation.rects_json or "[]",
                        annotation.id,
                    ),
                )
                return annotation.id

    def get_pdf_annotations(
        self, document_id: int, page_number: Optional[int] = None, kind: Optional[str] = None
    ) -> List[StudyPdfAnnotation]:
        sql = "SELECT * FROM study_pdf_annotations WHERE document_id=?"
        params: list = [document_id]
        if page_number is not None:
            sql += " AND page_number=?"
            params.append(int(page_number))
        if kind is not None:
            sql += " AND kind=?"
            params.append(kind)
        sql += " ORDER BY page_number ASC, id ASC"
        with self._cursor() as cur:
            cur.execute(sql, params)
            return [self._row_to_pdf_annotation(r) for r in cur.fetchall()]

    def delete_pdf_annotation(self, annotation_id: int) -> bool:
        with self._write_lock:
            with self._cursor() as cur:
                cur.execute("DELETE FROM study_pdf_annotations WHERE id=?", (annotation_id,))
                return cur.rowcount > 0

    @staticmethod
    def _row_to_pdf_annotation(row: sqlite3.Row) -> StudyPdfAnnotation:
        return StudyPdfAnnotation(
            id=row["id"],
            document_id=row["document_id"],
            page_number=int(row["page_number"]),
            kind=row["kind"],
            color=row["color"],
            selected_text=row["selected_text"],
            note_text=row["note_text"],
            rects_json=row["rects_json"],
            created_at=_parse_dt(row["created_at"]),
        )

    # ─── Study Questions & Attachments ──────────────────────────────────────

    def save_study_question(self, q: StudyQuestion) -> int:
        statement = q.statement.strip()
        title = q.title.strip()
        if not statement and not title:
            raise ValueError("Enter a question title or statement.")
        if not statement:
            statement = title
        if q.status not in _VALID_QUESTION_STATUSES:
            raise ValueError(f"Invalid question status: {q.status}")
        if q.difficulty not in _VALID_DIFFICULTIES:
            raise ValueError(f"Invalid question difficulty: {q.difficulty}")
        needs_rev = bool(q.needs_revision or q.status == "needs_revision")

        with self._write_lock:
            with self._cursor() as cur:
                if q.id is None:
                    cur.execute(
                        """
                        INSERT INTO study_questions
                            (subject_id, topic_id, document_id, page_number, question_number,
                             title, statement, status, difficulty, personal_notes, saved_solution,
                             needs_revision, revision_count)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            q.subject_id,
                            q.topic_id,
                            q.document_id,
                            q.page_number,
                            q.question_number.strip(),
                            title,
                            statement,
                            q.status,
                            q.difficulty,
                            q.personal_notes,
                            q.saved_solution,
                            int(needs_rev),
                            int(q.revision_count),
                        ),
                    )
                    q.id = cur.lastrowid
                    q.statement = statement
                    q.title = title
                    q.needs_revision = needs_rev
                    return cur.lastrowid or 0
                cur.execute(
                    """
                    UPDATE study_questions
                    SET topic_id=?, document_id=?, page_number=?, question_number=?, title=?,
                        statement=?, status=?, difficulty=?, personal_notes=?, saved_solution=?,
                        needs_revision=?, updated_at=datetime('now', 'localtime')
                    WHERE id=?
                    """,
                    (
                        q.topic_id,
                        q.document_id,
                        q.page_number,
                        q.question_number.strip(),
                        title,
                        statement,
                        q.status,
                        q.difficulty,
                        q.personal_notes,
                        q.saved_solution,
                        int(needs_rev),
                        q.id,
                    ),
                )
                if cur.rowcount == 0:
                    raise ValueError("This question no longer exists.")
                q.statement = statement
                q.title = title
                q.needs_revision = needs_rev
                return q.id

    def get_study_questions(
        self,
        subject_id: int,
        topic_id: Optional[int] = None,
        document_id: Optional[int] = None,
        status: Optional[str] = None,
        search: str = "",
    ) -> List[StudyQuestion]:
        sql = "SELECT * FROM study_questions WHERE subject_id=?"
        params: list = [subject_id]
        if topic_id is not None:
            sql += " AND topic_id=?"
            params.append(topic_id)
        if document_id is not None:
            sql += " AND document_id=?"
            params.append(document_id)
        if status and status != "all":
            if status == "needs_revision":
                sql += " AND (status='needs_revision' OR needs_revision=1)"
            else:
                sql += " AND status=?"
                params.append(status)
        if search.strip():
            like = f"%{search.strip()}%"
            sql += " AND (question_number LIKE ? OR title LIKE ? OR statement LIKE ? OR personal_notes LIKE ?)"
            params.extend([like, like, like, like])
        sql += " ORDER BY CASE WHEN page_number IS NULL THEN 1 ELSE 0 END, page_number ASC, id ASC"
        with self._cursor() as cur:
            cur.execute(sql, params)
            return [self._row_to_study_question(r) for r in cur.fetchall()]

    def get_study_question(self, question_id: int) -> Optional[StudyQuestion]:
        with self._cursor() as cur:
            cur.execute("SELECT * FROM study_questions WHERE id=?", (question_id,))
            row = cur.fetchone()
            return self._row_to_study_question(row) if row else None

    def set_study_question_status(self, question_id: int, status: str) -> bool:
        if status not in _VALID_QUESTION_STATUSES:
            raise ValueError(f"Invalid status: {status}")
        needs_rev = 1 if status == "needs_revision" else 0
        with self._write_lock:
            with self._cursor() as cur:
                cur.execute(
                    """
                    UPDATE study_questions
                    SET status=?, needs_revision=?, updated_at=datetime('now', 'localtime')
                    WHERE id=?
                    """,
                    (status, needs_rev, question_id),
                )
                return cur.rowcount > 0

    def mark_question_revised(self, question_id: int, completed: bool = True) -> bool:
        new_status = "completed" if completed else "practicing"
        with self._write_lock:
            with self._cursor() as cur:
                cur.execute(
                    """
                    UPDATE study_questions
                    SET status=?, needs_revision=0, revision_count=revision_count + 1,
                        last_revised_at=datetime('now', 'localtime'),
                        updated_at=datetime('now', 'localtime')
                    WHERE id=?
                    """,
                    (new_status, question_id),
                )
                return cur.rowcount > 0

    def delete_study_question(self, question_id: int) -> bool:
        with self._write_lock:
            with self._cursor() as cur:
                cur.execute(
                    "SELECT stored_rel_path FROM study_question_attachments WHERE question_id=?",
                    (question_id,),
                )
                att_paths = [r["stored_rel_path"] for r in cur.fetchall()]
                cur.execute("DELETE FROM study_questions WHERE id=?", (question_id,))
                deleted = cur.rowcount > 0
        if deleted:
            for rel in att_paths:
                self._study_storage.delete_stored_file(rel)
        return deleted

    @staticmethod
    def _row_to_study_question(row: sqlite3.Row) -> StudyQuestion:
        return StudyQuestion(
            id=row["id"],
            subject_id=row["subject_id"],
            topic_id=row["topic_id"],
            document_id=row["document_id"],
            page_number=row["page_number"],
            question_number=row["question_number"],
            title=row["title"],
            statement=row["statement"],
            status=row["status"],
            difficulty=row["difficulty"],
            personal_notes=row["personal_notes"],
            saved_solution=row["saved_solution"],
            needs_revision=bool(row["needs_revision"]),
            last_revised_at=_parse_dt(row["last_revised_at"]),
            revision_count=int(row["revision_count"] or 0),
            created_at=_parse_dt(row["created_at"]),
            updated_at=_parse_dt(row["updated_at"]),
        )

    def add_question_attachment(
        self, question_id: int, source_path: Path
    ) -> StudyQuestionAttachment:
        rel_path, orig_name = self._study_storage.import_attachment(source_path, question_id)
        ext = Path(orig_name).suffix.lower().lstrip(".")
        with self._write_lock:
            with self._cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO study_question_attachments
                        (question_id, filename, stored_rel_path, mime_hint)
                    VALUES (?, ?, ?, ?)
                    """,
                    (question_id, orig_name, rel_path, ext),
                )
                att = StudyQuestionAttachment(
                    id=cur.lastrowid,
                    question_id=question_id,
                    filename=orig_name,
                    stored_rel_path=rel_path,
                    mime_hint=ext,
                    created_at=datetime.now(),
                )
                return att

    def get_question_attachments(self, question_id: int) -> List[StudyQuestionAttachment]:
        with self._cursor() as cur:
            cur.execute(
                "SELECT * FROM study_question_attachments WHERE question_id=? ORDER BY id ASC",
                (question_id,),
            )
            return [
                StudyQuestionAttachment(
                    id=r["id"],
                    question_id=r["question_id"],
                    filename=r["filename"],
                    stored_rel_path=r["stored_rel_path"],
                    mime_hint=r["mime_hint"],
                    created_at=_parse_dt(r["created_at"]),
                )
                for r in cur.fetchall()
            ]

    def delete_question_attachment(self, attachment_id: int) -> bool:
        with self._write_lock:
            with self._cursor() as cur:
                cur.execute(
                    "SELECT stored_rel_path FROM study_question_attachments WHERE id=?",
                    (attachment_id,),
                )
                row = cur.fetchone()
                if row is None:
                    return False
                rel = row["stored_rel_path"]
                cur.execute("DELETE FROM study_question_attachments WHERE id=?", (attachment_id,))
                deleted = cur.rowcount > 0
        if deleted:
            self._study_storage.delete_stored_file(rel)
        return deleted

    # ─── Code Attempts (PPS & Programming Workspace) ────────────────────────

    def save_code_attempt(self, attempt: StudyCodeAttempt) -> int:
        if not attempt.code_content.strip():
            raise ValueError("Code content cannot be empty.")
        with self._write_lock:
            with self._cursor() as cur:
                if attempt.is_final_working:
                    cur.execute(
                        "UPDATE study_code_attempts SET is_final_working=0 WHERE question_id=?",
                        (attempt.question_id,),
                    )
                if attempt.id is None:
                    cur.execute(
                        "SELECT COALESCE(MAX(attempt_number), 0) AS max_no FROM study_code_attempts WHERE question_id=?",
                        (attempt.question_id,),
                    )
                    next_no = int(cur.fetchone()["max_no"] or 0) + 1
                    attempt.attempt_number = max(next_no, int(attempt.attempt_number or 1))
                    cur.execute(
                        """
                        INSERT INTO study_code_attempts
                            (question_id, attempt_number, language, filename, code_content,
                             notes, is_final_working, source, outcome, error_text, fix_notes)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            attempt.question_id,
                            attempt.attempt_number,
                            attempt.language or "c",
                            attempt.filename or "solution.c",
                            attempt.code_content,
                            attempt.notes.strip(),
                            int(attempt.is_final_working),
                            attempt.source or "pasted",
                            _clean_outcome(attempt.outcome),
                            attempt.error_text or "",
                            attempt.fix_notes or "",
                        ),
                    )
                    attempt.id = cur.lastrowid
                    return cur.lastrowid or 0
                cur.execute(
                    """
                    UPDATE study_code_attempts
                    SET language=?, filename=?, code_content=?, notes=?, is_final_working=?, source=?,
                        outcome=?, error_text=?, fix_notes=?
                    WHERE id=?
                    """,
                    (
                        attempt.language or "c",
                        attempt.filename or "solution.c",
                        attempt.code_content,
                        attempt.notes.strip(),
                        int(attempt.is_final_working),
                        attempt.source or "pasted",
                        _clean_outcome(attempt.outcome),
                        attempt.error_text or "",
                        attempt.fix_notes or "",
                        attempt.id,
                    ),
                )
                return attempt.id

    def get_code_attempts(self, question_id: int) -> List[StudyCodeAttempt]:
        with self._cursor() as cur:
            cur.execute(
                """
                SELECT * FROM study_code_attempts
                WHERE question_id=?
                ORDER BY attempt_number DESC, id DESC
                """,
                (question_id,),
            )
            return [self._row_to_code_attempt(r) for r in cur.fetchall()]

    def get_code_attempt_summaries(self, subject_id: int) -> Dict[int, dict]:
        """Per-question attempt stats for a subject: count, latest outcome, has_final."""
        with self._cursor() as cur:
            cur.execute(
                """
                SELECT a.question_id, a.attempt_number, a.outcome, a.is_final_working
                FROM study_code_attempts a
                JOIN study_questions q ON q.id = a.question_id
                WHERE q.subject_id=?
                ORDER BY a.question_id, a.attempt_number
                """,
                (subject_id,),
            )
            out: Dict[int, dict] = {}
            for r in cur.fetchall():
                d = out.setdefault(int(r["question_id"]), {"count": 0, "latest_outcome": "untested", "has_final": False})
                d["count"] += 1
                d["latest_outcome"] = _clean_outcome(r["outcome"])
                d["has_final"] = d["has_final"] or bool(r["is_final_working"])
            return out

    def mark_code_attempt_final_working(self, attempt_id: int) -> bool:
        with self._write_lock:
            with self._cursor() as cur:
                cur.execute(
                    "SELECT question_id FROM study_code_attempts WHERE id=?",
                    (attempt_id,),
                )
                row = cur.fetchone()
                if row is None:
                    return False
                qid = int(row["question_id"])
                cur.execute(
                    "UPDATE study_code_attempts SET is_final_working=0 WHERE question_id=?",
                    (qid,),
                )
                cur.execute(
                    "UPDATE study_code_attempts SET is_final_working=1 WHERE id=?",
                    (attempt_id,),
                )
                return cur.rowcount > 0

    def delete_code_attempt(self, attempt_id: int) -> bool:
        with self._write_lock:
            with self._cursor() as cur:
                cur.execute("DELETE FROM study_code_attempts WHERE id=?", (attempt_id,))
                return cur.rowcount > 0

    @staticmethod
    def _row_to_code_attempt(row: sqlite3.Row) -> StudyCodeAttempt:
        keys = row.keys()
        return StudyCodeAttempt(
            id=row["id"],
            question_id=row["question_id"],
            attempt_number=int(row["attempt_number"]),
            language=row["language"],
            filename=row["filename"],
            code_content=row["code_content"],
            notes=row["notes"],
            is_final_working=bool(row["is_final_working"]),
            source=row["source"],
            outcome=_clean_outcome(row["outcome"]) if "outcome" in keys else "untested",
            error_text=(row["error_text"] or "") if "error_text" in keys else "",
            fix_notes=(row["fix_notes"] or "") if "fix_notes" in keys else "",
            created_at=_parse_dt(row["created_at"]),
        )

    # ─── Formula Library ────────────────────────────────────────────────────

    def save_study_formula(self, formula: StudyFormula) -> int:
        name = formula.name.strip()
        expr = formula.expression.strip()
        if not name or not expr:
            raise ValueError("Formula name and expression are required.")
        with self._write_lock:
            with self._cursor() as cur:
                if formula.id is None:
                    cur.execute(
                        """
                        INSERT INTO study_formulas
                            (subject_id, topic_id, unit_name, name, expression,
                             variables_desc, description, is_favourite)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            formula.subject_id,
                            formula.topic_id,
                            formula.unit_name.strip(),
                            name,
                            expr,
                            formula.variables_desc.strip(),
                            formula.description.strip(),
                            int(formula.is_favourite),
                        ),
                    )
                    formula.id = cur.lastrowid
                    formula.name = name
                    formula.expression = expr
                    return cur.lastrowid or 0
                cur.execute(
                    """
                    UPDATE study_formulas
                    SET topic_id=?, unit_name=?, name=?, expression=?, variables_desc=?,
                        description=?, is_favourite=?, updated_at=datetime('now', 'localtime')
                    WHERE id=?
                    """,
                    (
                        formula.topic_id,
                        formula.unit_name.strip(),
                        name,
                        expr,
                        formula.variables_desc.strip(),
                        formula.description.strip(),
                        int(formula.is_favourite),
                        formula.id,
                    ),
                )
                if cur.rowcount == 0:
                    raise ValueError("This formula no longer exists.")
                formula.name = name
                formula.expression = expr
                return formula.id

    def get_study_formulas(
        self,
        subject_id: int,
        topic_id: Optional[int] = None,
        favourites_only: bool = False,
        search: str = "",
    ) -> List[StudyFormula]:
        sql = "SELECT * FROM study_formulas WHERE subject_id=?"
        params: list = [subject_id]
        if topic_id is not None:
            sql += " AND topic_id=?"
            params.append(topic_id)
        if favourites_only:
            sql += " AND is_favourite=1"
        if search.strip():
            like = f"%{search.strip()}%"
            sql += " AND (name LIKE ? OR expression LIKE ? OR variables_desc LIKE ? OR description LIKE ? OR unit_name LIKE ?)"
            params.extend([like, like, like, like, like])
        sql += " ORDER BY is_favourite DESC, unit_name COLLATE NOCASE ASC, name COLLATE NOCASE ASC"
        with self._cursor() as cur:
            cur.execute(sql, params)
            return [self._row_to_formula(r) for r in cur.fetchall()]

    def toggle_formula_favourite(self, formula_id: int, is_favourite: bool) -> bool:
        with self._write_lock:
            with self._cursor() as cur:
                cur.execute(
                    """
                    UPDATE study_formulas
                    SET is_favourite=?, updated_at=datetime('now', 'localtime')
                    WHERE id=?
                    """,
                    (int(is_favourite), formula_id),
                )
                return cur.rowcount > 0

    def delete_study_formula(self, formula_id: int) -> bool:
        with self._write_lock:
            with self._cursor() as cur:
                cur.execute("DELETE FROM study_formulas WHERE id=?", (formula_id,))
                return cur.rowcount > 0

    @staticmethod
    def _row_to_formula(row: sqlite3.Row) -> StudyFormula:
        return StudyFormula(
            id=row["id"],
            subject_id=row["subject_id"],
            topic_id=row["topic_id"],
            unit_name=row["unit_name"],
            name=row["name"],
            expression=row["expression"],
            variables_desc=row["variables_desc"],
            description=row["description"],
            is_favourite=bool(row["is_favourite"]),
            created_at=_parse_dt(row["created_at"]),
            updated_at=_parse_dt(row["updated_at"]),
        )

    # ─── Digital Rough Notebook Pages ───────────────────────────────────────

    def save_rough_page(self, page: StudyRoughPage) -> int:
        title = page.title.strip() or "Untitled Page"
        bg = page.background_style if page.background_style in _VALID_BG_STYLES else "grid"
        with self._write_lock:
            with self._cursor() as cur:
                if page.id is None:
                    cur.execute(
                        "SELECT COALESCE(MAX(page_order), -1) + 1 AS next_order FROM study_rough_pages WHERE subject_id=?",
                        (page.subject_id,),
                    )
                    order = int(cur.fetchone()["next_order"] or 0)
                    page.page_order = max(order, int(page.page_order))
                    cur.execute(
                        """
                        INSERT INTO study_rough_pages
                            (subject_id, topic_id, question_id, title, page_order,
                             strokes_json, background_style, thumbnail_rel_path)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            page.subject_id,
                            page.topic_id,
                            page.question_id,
                            title,
                            page.page_order,
                            page.strokes_json or "[]",
                            bg,
                            page.thumbnail_rel_path,
                        ),
                    )
                    page.id = cur.lastrowid
                    page.title = title
                    page.background_style = bg
                    return cur.lastrowid or 0
                cur.execute(
                    """
                    UPDATE study_rough_pages
                    SET topic_id=?, question_id=?, title=?, page_order=?, strokes_json=?,
                        background_style=?, thumbnail_rel_path=?, updated_at=datetime('now', 'localtime')
                    WHERE id=?
                    """,
                    (
                        page.topic_id,
                        page.question_id,
                        title,
                        int(page.page_order),
                        page.strokes_json or "[]",
                        bg,
                        page.thumbnail_rel_path,
                        page.id,
                    ),
                )
                if cur.rowcount == 0:
                    raise ValueError("This rough notebook page no longer exists.")
                page.title = title
                page.background_style = bg
                return page.id

    def get_rough_pages(
        self,
        subject_id: int,
        topic_id: Optional[int] = None,
        question_id: Optional[int] = None,
    ) -> List[StudyRoughPage]:
        sql = "SELECT * FROM study_rough_pages WHERE subject_id=?"
        params: list = [subject_id]
        if topic_id is not None:
            sql += " AND topic_id=?"
            params.append(topic_id)
        if question_id is not None:
            sql += " AND question_id=?"
            params.append(question_id)
        sql += " ORDER BY page_order ASC, id ASC"
        with self._cursor() as cur:
            cur.execute(sql, params)
            return [self._row_to_rough_page(r) for r in cur.fetchall()]

    def get_rough_page(self, page_id: int) -> Optional[StudyRoughPage]:
        with self._cursor() as cur:
            cur.execute("SELECT * FROM study_rough_pages WHERE id=?", (page_id,))
            row = cur.fetchone()
            return self._row_to_rough_page(row) if row else None

    def delete_rough_page(self, page_id: int) -> bool:
        with self._write_lock:
            with self._cursor() as cur:
                cur.execute("DELETE FROM study_rough_pages WHERE id=?", (page_id,))
                return cur.rowcount > 0

    @staticmethod
    def _row_to_rough_page(row: sqlite3.Row) -> StudyRoughPage:
        return StudyRoughPage(
            id=row["id"],
            subject_id=row["subject_id"],
            topic_id=row["topic_id"],
            question_id=row["question_id"],
            title=row["title"],
            page_order=int(row["page_order"]),
            strokes_json=row["strokes_json"],
            background_style=row["background_style"],
            thumbnail_rel_path=row["thumbnail_rel_path"],
            created_at=_parse_dt(row["created_at"]),
            updated_at=_parse_dt(row["updated_at"]),
        )

    # ─── Mistake Notebook ───────────────────────────────────────────────────

    def save_study_mistake(self, mistake: StudyMistake) -> int:
        question_text = mistake.question_text.strip()
        if not question_text:
            raise ValueError("Enter the original question for this mistake entry.")
        if mistake.revision_status not in _VALID_MISTAKE_STATUSES:
            raise ValueError(f"Invalid mistake revision status: {mistake.revision_status}")
        with self._write_lock:
            with self._cursor() as cur:
                if mistake.id is None:
                    cur.execute(
                        """
                        INSERT INTO study_mistakes
                            (subject_id, topic_id, question_id, question_text, wrong_attempt,
                             correct_approach, student_explanation, revision_status)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            mistake.subject_id,
                            mistake.topic_id,
                            mistake.question_id,
                            question_text,
                            mistake.wrong_attempt.strip(),
                            mistake.correct_approach.strip(),
                            mistake.student_explanation.strip(),
                            mistake.revision_status,
                        ),
                    )
                    mistake.id = cur.lastrowid
                    mistake.question_text = question_text
                    return cur.lastrowid or 0
                cur.execute(
                    """
                    UPDATE study_mistakes
                    SET topic_id=?, question_id=?, question_text=?, wrong_attempt=?,
                        correct_approach=?, student_explanation=?, revision_status=?,
                        updated_at=datetime('now', 'localtime')
                    WHERE id=?
                    """,
                    (
                        mistake.topic_id,
                        mistake.question_id,
                        question_text,
                        mistake.wrong_attempt.strip(),
                        mistake.correct_approach.strip(),
                        mistake.student_explanation.strip(),
                        mistake.revision_status,
                        mistake.id,
                    ),
                )
                if cur.rowcount == 0:
                    raise ValueError("This mistake entry no longer exists.")
                mistake.question_text = question_text
                return mistake.id

    def get_study_mistakes(
        self,
        subject_id: Optional[int] = None,
        revision_status: Optional[str] = None,
        search: str = "",
    ) -> List[StudyMistake]:
        clauses: list[str] = []
        params: list = []
        if subject_id is not None:
            clauses.append("subject_id=?")
            params.append(subject_id)
        if revision_status and revision_status != "all":
            clauses.append("revision_status=?")
            params.append(revision_status)
        if search.strip():
            like = f"%{search.strip()}%"
            clauses.append(
                "(question_text LIKE ? OR wrong_attempt LIKE ? OR correct_approach LIKE ? OR student_explanation LIKE ?)"
            )
            params.extend([like, like, like, like])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._cursor() as cur:
            cur.execute(
                f"SELECT * FROM study_mistakes {where} ORDER BY updated_at DESC, id DESC",
                params,
            )
            return [self._row_to_mistake(r) for r in cur.fetchall()]

    def mark_mistake_reviewed(self, mistake_id: int, status: str = "mastered") -> bool:
        if status not in _VALID_MISTAKE_STATUSES:
            raise ValueError(f"Invalid revision status: {status}")
        with self._write_lock:
            with self._cursor() as cur:
                cur.execute(
                    """
                    UPDATE study_mistakes
                    SET revision_status=?, review_count=review_count + 1,
                        last_reviewed_at=datetime('now', 'localtime'),
                        updated_at=datetime('now', 'localtime')
                    WHERE id=?
                    """,
                    (status, mistake_id),
                )
                return cur.rowcount > 0

    def delete_study_mistake(self, mistake_id: int) -> bool:
        with self._write_lock:
            with self._cursor() as cur:
                cur.execute("DELETE FROM study_mistakes WHERE id=?", (mistake_id,))
                return cur.rowcount > 0

    @staticmethod
    def _row_to_mistake(row: sqlite3.Row) -> StudyMistake:
        return StudyMistake(
            id=row["id"],
            subject_id=row["subject_id"],
            topic_id=row["topic_id"],
            question_id=row["question_id"],
            question_text=row["question_text"],
            wrong_attempt=row["wrong_attempt"],
            correct_approach=row["correct_approach"],
            student_explanation=row["student_explanation"],
            revision_status=row["revision_status"],
            recorded_at=_parse_dt(row["recorded_at"]),
            last_reviewed_at=_parse_dt(row["last_reviewed_at"]),
            review_count=int(row["review_count"] or 0),
            created_at=_parse_dt(row["created_at"]),
            updated_at=_parse_dt(row["updated_at"]),
        )

    # ─── Calculator History ─────────────────────────────────────────────────

    def record_calculator_history(self, entry: CalculatorHistoryEntry) -> int:
        with self._write_lock:
            with self._cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO calculator_history
                        (subject_id, expression, result_text, angle_mode, is_error)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        entry.subject_id,
                        entry.expression,
                        entry.result_text,
                        entry.angle_mode or "DEG",
                        int(entry.is_error),
                    ),
                )
                entry.id = cur.lastrowid
                return cur.lastrowid or 0

    def get_calculator_history(self, limit: int = 50) -> List[CalculatorHistoryEntry]:
        with self._cursor() as cur:
            cur.execute(
                "SELECT * FROM calculator_history ORDER BY id DESC LIMIT ?",
                (max(1, int(limit)),),
            )
            return [
                CalculatorHistoryEntry(
                    id=r["id"],
                    subject_id=r["subject_id"],
                    expression=r["expression"],
                    result_text=r["result_text"],
                    angle_mode=r["angle_mode"],
                    is_error=bool(r["is_error"]),
                    created_at=_parse_dt(r["created_at"]),
                )
                for r in cur.fetchall()
            ]

    def clear_calculator_history(self) -> int:
        with self._write_lock:
            with self._cursor() as cur:
                cur.execute("DELETE FROM calculator_history")
                return cur.rowcount

    # ─── Revision Queue & Global Workspace Summary ──────────────────────────

    def get_revision_queue(self, subject_id: Optional[int] = None) -> dict:
        """Return questions and mistakes flagged for revision (per subject or workspace-wide)."""
        q_sql = "SELECT * FROM study_questions WHERE (status='needs_revision' OR needs_revision=1)"
        m_sql = "SELECT * FROM study_mistakes WHERE revision_status != 'mastered'"
        q_params: list = []
        m_params: list = []
        if subject_id is not None:
            q_sql += " AND subject_id=?"
            m_sql += " AND subject_id=?"
            q_params.append(subject_id)
            m_params.append(subject_id)
        q_sql += " ORDER BY updated_at DESC, id DESC"
        m_sql += " ORDER BY updated_at DESC, id DESC"

        with self._cursor() as cur:
            cur.execute(q_sql, q_params)
            questions = [self._row_to_study_question(r) for r in cur.fetchall()]
            cur.execute(m_sql, m_params)
            mistakes = [self._row_to_mistake(r) for r in cur.fetchall()]
        return {"questions": questions, "mistakes": mistakes}
