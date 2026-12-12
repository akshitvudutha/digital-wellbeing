"""Subject Overview panel: real progress KPIs, Topics checklist, Recent Activity & Revision snapshot."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from database.models import StudyTopic
from database.repository import Repository
from ui.pages.study_workspace._style import QUESTION_STATUS_META, clear_layout, make_status_pill


class SubjectProgressPanel(QWidget):
    """Overview section showing real progress metrics, Topics/Units, Recent Activity & Revision snapshot."""

    open_question_requested = Signal(int)
    open_mistakes_requested = Signal()
    open_section_requested = Signal(int)   # 0=Overview, 1=Materials, 2=Practice, 3=Revision
    open_note_requested = Signal(int)      # note_id
    open_document_requested = Signal(int)  # document_id
    topics_changed = Signal()

    def __init__(self, repo: Optional[Repository] = None, parent=None) -> None:
        super().__init__(parent)
        self._repo = repo or Repository()
        self._subject_id: Optional[int] = None
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        self._layout = QVBoxLayout(inner)
        self._layout.setContentsMargins(0, 0, 4, 16)
        self._layout.setSpacing(12)
        scroll.setWidget(inner)
        root.addWidget(scroll, 1)

        # 1. KPI & Quick Launch Card
        kpi_card = QFrame()
        kpi_card.setObjectName("sw_card")
        kl = QVBoxLayout(kpi_card)
        kl.setContentsMargins(16, 14, 16, 14)
        kl.setSpacing(10)

        hdr = QHBoxLayout()
        title = QLabel("Subject Progress Overview")
        title.setObjectName("sw_section_title")
        hdr.addWidget(title)
        hdr.addStretch()
        self._progress_text = QLabel("0% completed")
        self._progress_text.setObjectName("sw_code_badge")
        hdr.addWidget(self._progress_text)
        kl.addLayout(hdr)

        self._progress_bar = QProgressBar()
        self._progress_bar.setMaximum(100)
        self._progress_bar.setMaximumHeight(9)
        self._progress_bar.setTextVisible(False)
        kl.addWidget(self._progress_bar)

        self._metrics_grid = QGridLayout()
        self._metrics_grid.setSpacing(8)
        kl.addLayout(self._metrics_grid)

        quick_row = QHBoxLayout()
        quick_row.setSpacing(8)
        for label, sec_idx in [("Open Materials →", 1), ("Start Practice →", 2), ("Review Mistakes && Queue →", 3)]:
            b = QPushButton(label)
            b.setObjectName("sw_secondary_btn")
            b.clicked.connect(lambda _c=False, idx=sec_idx: self.open_section_requested.emit(idx))
            quick_row.addWidget(b)
        quick_row.addStretch()
        kl.addLayout(quick_row)
        self._layout.addWidget(kpi_card)

        # 2. Units & Topics Card
        topics_card = QFrame()
        topics_card.setObjectName("sw_card")
        tl = QVBoxLayout(topics_card)
        tl.setContentsMargins(16, 14, 16, 14)
        tl.setSpacing(8)

        t_hdr = QHBoxLayout()
        t_title = QLabel("Units & Topics")
        t_title.setObjectName("sw_section_title")
        t_hdr.addWidget(t_title)
        t_hdr.addStretch()
        add_topic_btn = QPushButton("+ Add Topic / Unit")
        add_topic_btn.setObjectName("sw_primary_btn")
        add_topic_btn.clicked.connect(self._add_topic)
        t_hdr.addWidget(add_topic_btn)
        tl.addLayout(t_hdr)

        self._topics_layout = QVBoxLayout()
        self._topics_layout.setSpacing(6)
        tl.addLayout(self._topics_layout)
        self._layout.addWidget(topics_card)

        # 3. Recent Activity Card
        recent_card = QFrame()
        recent_card.setObjectName("sw_card")
        rcl = QVBoxLayout(recent_card)
        rcl.setContentsMargins(16, 14, 16, 14)
        rcl.setSpacing(8)

        rc_hdr = QHBoxLayout()
        rc_title = QLabel("Recent Activity")
        rc_title.setObjectName("sw_section_title")
        rc_hdr.addWidget(rc_title)
        rc_hdr.addStretch()
        self._recent_meta_lbl = QLabel("")
        self._recent_meta_lbl.setObjectName("sw_hint")
        rc_hdr.addWidget(self._recent_meta_lbl)
        rcl.addLayout(rc_hdr)

        self._recent_layout = QVBoxLayout()
        self._recent_layout.setSpacing(6)
        rcl.addLayout(self._recent_layout)
        self._layout.addWidget(recent_card)

        # 4. Revision Snapshot Card (full queue lives in Revision section)
        rev_card = QFrame()
        rev_card.setObjectName("sw_card")
        rl = QVBoxLayout(rev_card)
        rl.setContentsMargins(16, 14, 16, 14)
        rl.setSpacing(8)

        r_hdr = QHBoxLayout()
        r_title = QLabel("Revision Snapshot")
        r_title.setObjectName("sw_section_title")
        r_hdr.addWidget(r_title)
        r_hdr.addStretch()
        view_r_btn = QPushButton("Open Revision Section →")
        view_r_btn.setObjectName("sw_primary_btn")
        view_r_btn.clicked.connect(lambda: self.open_section_requested.emit(3))
        r_hdr.addWidget(view_r_btn)
        view_m_btn = QPushButton("Mistake Notebook")
        view_m_btn.setObjectName("sw_secondary_btn")
        view_m_btn.clicked.connect(self.open_mistakes_requested.emit)
        r_hdr.addWidget(view_m_btn)
        rl.addLayout(r_hdr)

        self._rev_layout = QVBoxLayout()
        self._rev_layout.setSpacing(6)
        rl.addLayout(self._rev_layout)
        self._layout.addWidget(rev_card)
        self._layout.addStretch()

    def set_subject(self, subject_id: Optional[int]) -> None:
        self._subject_id = subject_id
        self.refresh()

    def refresh(self) -> None:
        if self._subject_id is None:
            return
        summaries = self._repo.get_all_subjects_workspace_summary(active_only=False)
        info = next((row for row in summaries if row["subject"].id == self._subject_id), None)
        if info is None:
            return

        pct = int(info["progress_pct"])
        self._progress_bar.setValue(pct)
        self._progress_text.setText(
            f"{pct}% complete ({info['questions_completed']}/{info['questions_total']} questions)"
            if info["questions_total"] > 0
            else f"{pct}% topics complete"
        )

        # Populate KPI Tiles
        clear_layout(self._metrics_grid)
        kpis = [
            ("Total Questions", str(info["questions_total"])),
            ("Completed", str(info["questions_completed"])),
            ("Practicing", str(info["questions_practicing"])),
            ("Needs Revision", str(info["questions_revision"])),
            ("Topics Done", f"{info['topics_completed']}/{info['topics_total']}"),
            ("PDFs Uploaded", str(info["docs_count"])),
            ("Notes", str(info["notes_count"])),
            ("Formulas", str(info["formulas_count"])),
        ]
        for idx, (label, val) in enumerate(kpis):
            tile = QFrame()
            tile.setObjectName("sw_inner_card")
            tl = QVBoxLayout(tile)
            tl.setContentsMargins(10, 8, 10, 8)
            tl.setSpacing(2)
            v = QLabel(val)
            v.setObjectName("sw_metric_val")
            c = QLabel(label)
            c.setObjectName("sw_hint")
            tl.addWidget(v)
            tl.addWidget(c)
            self._metrics_grid.addWidget(tile, idx // 4, idx % 4)

        # Populate Topics Checklist
        clear_layout(self._topics_layout)
        topics = self._repo.get_study_topics(self._subject_id)
        if not topics:
            hint = QLabel("No topics added yet. Organize units and chapters with '+ Add Topic / Unit'.")
            hint.setObjectName("sw_hint")
            hint.setWordWrap(True)
            self._topics_layout.addWidget(hint)
        else:
            for t in topics:
                row = QFrame()
                row.setObjectName("sw_inner_card")
                rl = QHBoxLayout(row)
                rl.setContentsMargins(10, 6, 10, 6)

                cb = QCheckBox(f"{t.unit_name + ' · ' if t.unit_name else ''}{t.name}")
                cb.setChecked(t.is_completed)
                cb.toggled.connect(lambda checked, tid=t.id: self._toggle_topic(tid, checked))
                rl.addWidget(cb, 1)

                del_btn = QPushButton("Remove")
                del_btn.setObjectName("sw_secondary_btn")
                del_btn.clicked.connect(lambda _c=False, tid=t.id, nm=t.name: self._delete_topic(tid, nm))
                rl.addWidget(del_btn)
                self._topics_layout.addWidget(row)

        # Populate Recent Activity from real subject records
        self._populate_recent_activity()

        # Populate concise Revision Snapshot
        clear_layout(self._rev_layout)
        queue = self._repo.get_revision_queue(self._subject_id)
        rev_questions = queue["questions"]
        rev_mistakes = queue["mistakes"]

        if not rev_questions and not rev_mistakes:
            hint = QLabel("Nothing currently flagged for revision. Mark tricky questions or mistakes in Practice or Revision.")
            hint.setObjectName("sw_hint")
            hint.setWordWrap(True)
            self._rev_layout.addWidget(hint)
        else:
            for q in rev_questions[:3]:
                row = QFrame()
                row.setObjectName("sw_inner_card")
                rl = QHBoxLayout(row)
                rl.setContentsMargins(10, 8, 10, 8)
                rl.addWidget(make_status_pill("Question", "warning"))
                lbl = QLabel(f"{q.question_number + ' · ' if q.question_number else ''}{q.title or q.statement[:70]}")
                lbl.setWordWrap(True)
                rl.addWidget(lbl, 1)

                open_btn = QPushButton("Open")
                open_btn.setObjectName("sw_secondary_btn")
                open_btn.clicked.connect(lambda _c=False, qid=q.id: self.open_question_requested.emit(int(qid)))
                rl.addWidget(open_btn)

                done_btn = QPushButton("Mark Revised")
                done_btn.setObjectName("sw_primary_btn")
                done_btn.clicked.connect(lambda _c=False, qid=q.id: self._mark_q_revised(int(qid)))
                rl.addWidget(done_btn)
                self._rev_layout.addWidget(row)

            for m in rev_mistakes[:2]:
                row = QFrame()
                row.setObjectName("sw_inner_card")
                rl = QHBoxLayout(row)
                rl.setContentsMargins(10, 8, 10, 8)
                rl.addWidget(make_status_pill("Mistake", "danger"))
                lbl = QLabel(m.question_text[:90])
                lbl.setWordWrap(True)
                rl.addWidget(lbl, 1)

                rev_btn = QPushButton("Mark Mastered")
                rev_btn.setObjectName("sw_secondary_btn")
                rev_btn.clicked.connect(lambda _c=False, mid=m.id: self._mark_mistake_mastered(int(mid)))
                rl.addWidget(rev_btn)
                self._rev_layout.addWidget(row)

            remaining = max(0, len(rev_questions) - 3) + max(0, len(rev_mistakes) - 2)
            if remaining > 0:
                more_lbl = QLabel(f"+ {remaining} more item(s) waiting in the Revision section.")
                more_lbl.setObjectName("sw_hint")
                self._rev_layout.addWidget(more_lbl)

    def _populate_recent_activity(self) -> None:
        clear_layout(self._recent_layout)
        if self._subject_id is None:
            return

        events: list[tuple[datetime, str, str, str, callable]] = []
        for q in self._repo.get_study_questions(self._subject_id):
            dt = q.updated_at or q.created_at or datetime.min
            label = f"{q.question_number + ' · ' if q.question_number else ''}{q.title or q.statement[:60]}"
            status_txt = QUESTION_STATUS_META.get(q.status, (q.status, ""))[0]
            events.append((
                dt,
                "Question",
                f"{label} ({status_txt})",
                "info",
                lambda qid=q.id: self.open_question_requested.emit(int(qid)),
            ))

        for n in self._repo.get_study_notes(self._subject_id):
            dt = n.updated_at or n.created_at or datetime.min
            events.append((
                dt,
                "Note",
                n.title,
                "success",
                lambda nid=n.id: self.open_note_requested.emit(int(nid)),
            ))

        for d in self._repo.get_study_documents(self._subject_id):
            dt = d.updated_at or d.created_at or datetime.min
            events.append((
                dt,
                "PDF",
                f"{d.title} (P.{d.last_page})",
                "neutral",
                lambda did=d.id: self.open_document_requested.emit(int(did)),
            ))

        for m in self._repo.get_study_mistakes(self._subject_id):
            dt = m.updated_at or m.recorded_at or datetime.min
            events.append((
                dt,
                "Mistake",
                m.question_text[:70],
                "warning",
                self.open_mistakes_requested.emit,
            ))

        today = date.today()
        sessions = self._repo.get_student_study_sessions_for_range(
            today - timedelta(days=30), today, subject_id=self._subject_id
        )
        for sess in sessions[:5]:
            mins = max(1, int(round(sess.actual_work_s / 60)))
            events.append((
                sess.ended_at or sess.started_at,
                "Focus",
                f"{sess.goal or 'Study session'} · {mins}m",
                "success",
                lambda: None,
            ))

        events.sort(key=lambda item: item[0], reverse=True)
        self._recent_meta_lbl.setText(f"{len(events)} total items" if events else "")

        if not events:
            empty = QLabel(
                "No recent activity for this subject yet. Upload a PDF, write a note, or create a practice question."
            )
            empty.setObjectName("sw_hint")
            empty.setWordWrap(True)
            self._recent_layout.addWidget(empty)
            return

        for dt, kind, text, variant, action in events[:6]:
            row = QFrame()
            row.setObjectName("sw_inner_card")
            rl = QHBoxLayout(row)
            rl.setContentsMargins(10, 7, 10, 7)
            rl.setSpacing(8)
            rl.addWidget(make_status_pill(kind, variant))

            txt_lbl = QLabel(text)
            txt_lbl.setWordWrap(True)
            rl.addWidget(txt_lbl, 1)

            if dt and dt != datetime.min:
                ts_lbl = QLabel(dt.strftime("%d %b %H:%M"))
                ts_lbl.setObjectName("sw_hint")
                rl.addWidget(ts_lbl)

            if kind != "Focus":
                open_btn = QPushButton("Open")
                open_btn.setObjectName("sw_secondary_btn")
                open_btn.clicked.connect(lambda _c=False, cb=action: cb())
                rl.addWidget(open_btn)
            self._recent_layout.addWidget(row)

    def _add_topic(self) -> None:
        if self._subject_id is None:
            return
        name, ok = QInputDialog.getText(self, "Add Topic", "Topic / chapter name:")
        if not ok or not name.strip():
            return
        unit, ok_unit = QInputDialog.getText(self, "Unit (Optional)", "Unit label (optional):", text="Unit 1")
        if not ok_unit:
            unit = ""
        try:
            self._repo.save_study_topic(
                StudyTopic(subject_id=self._subject_id, unit_name=unit.strip(), name=name.strip())
            )
            self.refresh()
            self.topics_changed.emit()
        except Exception as exc:
            QMessageBox.warning(self, "Topic Error", str(exc))

    def _toggle_topic(self, topic_id: int, checked: bool) -> None:
        self._repo.set_study_topic_completed(topic_id, checked)
        self.refresh()
        self.topics_changed.emit()

    def _delete_topic(self, topic_id: int, name: str) -> None:
        ans = QMessageBox.question(
            self,
            "Delete Topic?",
            f"Remove topic '{name}'? Linked questions and notes remain preserved.",
            QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
            QMessageBox.StandardButton.Cancel,
        )
        if ans == QMessageBox.StandardButton.Yes:
            self._repo.delete_study_topic(topic_id)
            self.refresh()
            self.topics_changed.emit()

    def _mark_q_revised(self, question_id: int) -> None:
        self._repo.mark_question_revised(question_id, completed=True)
        self.refresh()
        self.topics_changed.emit()

    def _mark_mistake_mastered(self, mistake_id: int) -> None:
        self._repo.mark_mistake_reviewed(mistake_id, status="mastered")
        self.refresh()
        self.topics_changed.emit()
