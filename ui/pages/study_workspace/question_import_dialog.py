"""Review dialog for questions auto-detected in an uploaded PDF."""
from __future__ import annotations

from typing import List, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from database.models import StudyQuestion, StudyTopic
from ui.pages.study_workspace._style import apply_study_workspace_theme
from utils.question_extractor import DetectedQuestion, filter_new_questions


class _QuestionRow(QFrame):
    def __init__(self, q: DetectedQuestion, exists: bool, parent=None, updatable: bool = False) -> None:
        super().__init__(parent)
        self.question = q
        self.exists = exists
        self.updatable = updatable
        self.setObjectName("sw_inner_card")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 8, 12, 8)
        lay.setSpacing(10)

        self.check = QCheckBox()
        self.check.setChecked((not exists) or updatable)
        lay.addWidget(self.check, 0, Qt.AlignmentFlag.AlignTop)

        col = QVBoxLayout()
        col.setSpacing(3)
        head = QHBoxLayout()
        head.setSpacing(8)
        num = QLabel(q.number)
        num.setObjectName("sw_code_badge")
        head.addWidget(num)
        page = QLabel(f"Page {q.page_number}")
        page.setObjectName("sw_hint")
        head.addWidget(page)
        if exists and updatable:
            tag = QLabel("Already added · tick to update its text")
            tag.setObjectName("sw_pill_info")
            head.addWidget(tag)
        elif exists:
            tag = QLabel("Already in your questions")
            tag.setObjectName("sw_pill_neutral")
            head.addWidget(tag)
        head.addStretch()
        col.addLayout(head)

        body = QLabel(q.text if len(q.text) <= 420 else q.text[:417] + "…")
        body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body.setObjectName("sw_banner_text")
        col.addWidget(body)
        lay.addLayout(col, 1)

        # Clicking anywhere on the row toggles it.
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.check.setChecked(not self.check.isChecked())
        super().mousePressEvent(event)


class QuestionImportDialog(QDialog):
    """Lets the student tick which detected questions to add to the subject."""

    def __init__(
        self,
        detected: List[DetectedQuestion],
        existing_statements: List[str],
        topics: List[StudyTopic],
        document_title: str = "",
        default_topic_id: Optional[int] = None,
        parent=None,
        existing_by_number: Optional[dict] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Questions found in PDF")
        self.setModal(True)
        self.resize(720, 620)
        self.setObjectName("study_workspace_root")
        apply_study_workspace_theme(self)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(10)

        from utils.question_extractor import normalize_statement

        by_num = existing_by_number or {}
        pairs = []
        updatable_flags = []
        for q, ex in filter_new_questions(detected, existing_statements):
            old = by_num.get(q.number)
            if old is not None and not ex:
                # Same PDF + number, but the text changed (e.g. cleaner detection).
                pairs.append((q, True))
                updatable_flags.append(normalize_statement(old.statement) != normalize_statement(q.text))
            else:
                pairs.append((q, ex or old is not None))
                updatable_flags.append(False)
        new_count = sum(1 for (_q, ex), up in zip(pairs, updatable_flags) if not ex or up)

        title = QLabel(f"{len(pairs)} questions found" + (f" in “{document_title}”" if document_title else ""))
        title.setObjectName("sw_title")
        title.setWordWrap(True)
        root.addWidget(title)
        sub = QLabel(
            "Untick anything that isn't a real question. Each one you import gets its own space "
            "for code attempts, errors, fixes and rough work."
        )
        sub.setObjectName("sw_hint")
        sub.setWordWrap(True)
        root.addWidget(sub)

        tools = QHBoxLayout()
        tools.setSpacing(8)
        all_btn = QPushButton("Select all")
        all_btn.setObjectName("sw_secondary_btn")
        all_btn.clicked.connect(lambda: self._set_all(True))
        none_btn = QPushButton("Select none")
        none_btn.setObjectName("sw_secondary_btn")
        none_btn.clicked.connect(lambda: self._set_all(False))
        tools.addWidget(all_btn)
        tools.addWidget(none_btn)
        tools.addStretch()
        tools.addWidget(QLabel("Topic:"))
        self._topic_combo = QComboBox()
        self._topic_combo.addItem("No topic", None)
        for t in topics:
            self._topic_combo.addItem(t.name, t.id)
        self._topic_combo.setCurrentIndex(max(0, self._topic_combo.findData(default_topic_id)))
        tools.addWidget(self._topic_combo)
        root.addLayout(tools)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        host = QWidget()
        hl = QVBoxLayout(host)
        hl.setContentsMargins(0, 0, 6, 0)
        hl.setSpacing(6)
        self._rows: List[_QuestionRow] = []
        for (q, exists), up in zip(pairs, updatable_flags):
            row = _QuestionRow(q, exists, updatable=up)
            row.check.toggled.connect(self._update_count)
            self._rows.append(row)
            hl.addWidget(row)
        hl.addStretch()
        scroll.setWidget(host)
        root.addWidget(scroll, 1)

        foot = QHBoxLayout()
        self._count_lbl = QLabel("")
        self._count_lbl.setObjectName("sw_hint")
        foot.addWidget(self._count_lbl, 1)
        cancel = QPushButton("Cancel")
        cancel.setObjectName("sw_secondary_btn")
        cancel.clicked.connect(self.reject)
        foot.addWidget(cancel)
        self._ok_btn = QPushButton("Import")
        self._ok_btn.setObjectName("sw_primary_btn")
        self._ok_btn.setDefault(True)
        self._ok_btn.setMinimumWidth(170)
        self._ok_btn.clicked.connect(self.accept)
        foot.addWidget(self._ok_btn)
        root.addLayout(foot)
        self._update_count()
        if new_count == 0:
            self._count_lbl.setText("Every detected question is already in this subject, with the same text.")

    def _set_all(self, on: bool) -> None:
        for r in self._rows:
            r.check.setChecked(on)

    def _update_count(self) -> None:
        n = len(self.selected_questions())
        self._ok_btn.setText(f"Import {n} question{'s' if n != 1 else ''}")
        self._ok_btn.setEnabled(n > 0)
        self._count_lbl.setText(f"{n} of {len(self._rows)} selected")

    def selected_questions(self) -> List[DetectedQuestion]:
        return [r.question for r in self._rows if r.check.isChecked()]

    def selected_topic_id(self) -> Optional[int]:
        return self._topic_combo.currentData()


def build_questions_from_detected(
    detected: List[DetectedQuestion],
    subject_id: int,
    document_id: Optional[int],
    topic_id: Optional[int] = None,
) -> List[StudyQuestion]:
    """Turn detected questions into unsaved StudyQuestion records."""
    out = []
    for q in detected:
        out.append(
            StudyQuestion(
                subject_id=subject_id,
                topic_id=topic_id,
                document_id=document_id or None,
                page_number=q.page_number,
                question_number=q.number,
                title=q.title,
                statement=q.text,
                status="not_started",
            )
        )
    return out
