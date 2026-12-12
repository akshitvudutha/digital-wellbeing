"""Solve workspace: one question at a time, with a timeline of code attempts.

Every attempt keeps the code, how it went (didn't compile, crashed, wrong output,
works), the errors faced and how they were fixed, so the path from the first try
to the final working solution stays readable later.
"""
from __future__ import annotations

import difflib
import html
from pathlib import Path
from typing import List, Optional

import re

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QSizePolicy,
    QSplitter,
    QTextBrowser,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from database.models import StudyCodeAttempt, StudyQuestion, StudyTopic
from database.repository import Repository
from ui.icons import get_icon
from ui.pages.study_workspace._style import QUESTION_STATUS_META, apply_study_workspace_theme
from ui.theme import ThemeManager, parse_css_color
from ui.widgets.code_editor import CodeEditorWidget
from ui.widgets.flow_layout import FlowLayout
from utils.code_formatter import detect_language_from_filename, format_c_code
from utils.question_extractor import short_title


OUTCOME_META = {
    # key: (button label, short label, theme colour token)
    "untested": ("Not run", "Not run", "text_sub"),
    "compile_error": ("Compile err", "Compile error", "danger_text"),
    "runtime_error": ("Crashed", "Runtime error", "danger_text"),
    "wrong_output": ("Wrong output", "Wrong output", "warning_text"),
    "working": ("Works ✓", "Works", "success_text"),
}

_STATUS_COLOR = {
    "not_started": "text_sub",
    "practicing": "info_text",
    "completed": "success_text",
    "needs_revision": "warning_text",
}


def _dot_icon(color_token: str, size: int = 10):
    tm = ThemeManager.instance()
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(parse_css_color(tm.color(color_token, "#94A3B8")))
    p.drawEllipse(0, 0, size, size)
    p.end()
    return pm


_META_ROLE = Qt.ItemDataRole.UserRole + 1
_SAMPLE_RE = re.compile(r"^\s*(sample\s+)?(input|output|example|explanation|constraints?|expected(\s+output)?|note|hint)\b\s*[:=-]?\s*(.*)$", re.IGNORECASE)


def statement_html(q: StudyQuestion) -> str:
    """Readable statement: drops a repeated title line, shows sample I/O as code."""
    tm = ThemeManager.instance()
    raw = re.sub(r"(?<!sample)\s+(?=(sample\s+)?(output|explanation)\s*[:=])", "\n", q.statement or "", flags=re.IGNORECASE)
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    title = (q.title or "").strip().rstrip(".…").lower()
    if lines and title:
        first = lines[0].rstrip(".").lower()
        if first == title and len(lines) > 1:
            lines = lines[1:]
        elif len(title) > 12 and lines[0].lower().startswith(title):
            rest = lines[0][len(title):].lstrip(" .:-")
            if rest:
                lines[0] = rest
            elif len(lines) > 1:
                lines = lines[1:]
    parts = []
    for ln in lines:
        m = _SAMPLE_RE.match(ln)
        if m and (m.group(1) or m.group(4)):
            label = html.escape((m.group(1) or "") + m.group(2)).strip().capitalize()
            value = html.escape(m.group(4) or "")
            parts.append(
                f"<div style='margin-top:6px'><span style='color:{tm.color('text_sub')};font-size:11px;"
                f"font-weight:700;letter-spacing:0.5px'>{label.upper()}</span><br>"
                f"<span style='font-family:Consolas,monospace;background:{tm.color('surface_secondary')};"
                f"color:{tm.color('text_main')}'>&nbsp;{value or '&nbsp;'}&nbsp;</span></div>"
            )
        else:
            parts.append(f"<div style='margin-top:3px'>{html.escape(ln)}</div>")
    return "<div style='line-height:150%;font-size:13.5px'>" + "".join(parts) + "</div>"


class _QuestionDelegate(QStyledItemDelegate):
    """Two-line question rows: status ring, Q# badge, title, and a quiet meta line."""

    ROW_H = 54

    def sizeHint(self, option, index) -> QSize:
        return QSize(option.rect.width(), self.ROW_H)

    def paint(self, painter: QPainter, option, index) -> None:
        meta = index.data(_META_ROLE) or {}
        tm = ThemeManager.instance()
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(option.rect).adjusted(2, 2, -2, -2)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        if selected or hover:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(parse_css_color(tm.color("accent_primary_bg" if selected else "surface_hover")))
            painter.drawRoundedRect(r, 9, 9)
        if selected:
            painter.setBrush(parse_css_color(tm.color("accent")))
            painter.drawRoundedRect(QRectF(r.left(), r.top() + 10, 3, r.height() - 20), 1.5, 1.5)

        # Status ring
        status = meta.get("status", "not_started")
        col = parse_css_color(tm.color(_STATUS_COLOR.get(status, "text_sub"), "#94A3B8"))
        cx, cy = r.left() + 16, r.center().y()
        painter.setPen(QPen(col, 2))
        painter.setBrush(col if status == "completed" else Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QRectF(cx - 6, cy - 6, 12, 12))
        if status == "completed":
            painter.setPen(QPen(QColor("#FFFFFF"), 1.6))
            painter.drawLine(int(cx - 3), int(cy), int(cx - 1), int(cy + 2.5))
            painter.drawLine(int(cx - 1), int(cy + 2.5), int(cx + 3), int(cy - 2.5))

        x = r.left() + 32
        w = r.right() - x - 8
        num = meta.get("number", "")
        f_num = QFont(option.font)
        f_num.setPointSizeF(max(7.5, option.font.pointSizeF() - 1.5))
        f_num.setBold(True)
        painter.setFont(f_num)
        num_w = painter.fontMetrics().horizontalAdvance(num) + 4 if num else 0
        painter.setPen(parse_css_color(tm.color("accent" if selected else "text_sub")))
        if num:
            painter.drawText(QRectF(x, r.top() + 8, num_w, 18), Qt.AlignmentFlag.AlignVCenter, num)

        f_title = QFont(option.font)
        f_title.setWeight(QFont.Weight.DemiBold)
        painter.setFont(f_title)
        painter.setPen(parse_css_color(tm.color("text_main")))
        title_x = x + num_w + (6 if num else 0)
        title = painter.fontMetrics().elidedText(meta.get("title", ""), Qt.TextElideMode.ElideRight, int(r.right() - title_x - 8))
        painter.drawText(QRectF(title_x, r.top() + 8, r.right() - title_x - 8, 18), Qt.AlignmentFlag.AlignVCenter, title)

        f_sub = QFont(option.font)
        f_sub.setPointSizeF(max(7.5, option.font.pointSizeF() - 1.0))
        painter.setFont(f_sub)
        painter.setPen(parse_css_color(tm.color("text_muted", "#64748B")))
        sub = painter.fontMetrics().elidedText(meta.get("sub", ""), Qt.TextElideMode.ElideRight, int(w))
        painter.drawText(QRectF(x, r.top() + 28, w, 16), Qt.AlignmentFlag.AlignVCenter, sub)
        painter.restore()


def _question_sub(q: StudyQuestion, summary: Optional[dict]) -> str:
    bits = []
    if q.page_number:
        bits.append(f"p.{q.page_number}")
    n = (summary or {}).get("count", 0)
    if n:
        bits.append(f"{n} attempt{'s' if n != 1 else ''}")
        if (summary or {}).get("has_final"):
            bits.append("★ final")
        else:
            bits.append(OUTCOME_META.get(summary.get("latest_outcome", "untested"), OUTCOME_META["untested"])[1])
    else:
        bits.append("Not attempted")
    return "  ·  ".join(bits)


class _QuestionEditDialog(QDialog):
    def __init__(self, q: StudyQuestion, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Edit question")
        self.resize(560, 420)
        self.setObjectName("study_workspace_root")
        apply_study_workspace_theme(self)
        lay = QVBoxLayout(self)
        lay.setSpacing(8)
        row = QHBoxLayout()
        self.num = QLineEdit(q.question_number)
        self.num.setPlaceholderText("Q#")
        self.num.setMaximumWidth(90)
        row.addWidget(self.num)
        self.title = QLineEdit(q.title)
        self.title.setPlaceholderText("Short title")
        row.addWidget(self.title, 1)
        lay.addLayout(row)
        self.stmt = QTextEdit()
        self.stmt.setAcceptRichText(False)
        self.stmt.setPlainText(q.statement)
        lay.addWidget(self.stmt, 1)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)


class CodingWorkspacePanel(QWidget):
    """Topic -> Question -> attempt timeline (code + result + errors + fix) -> final solution."""

    open_pdf_requested = Signal(int, int)  # document_id, page_number
    open_rough_requested = Signal(int)     # question_id
    data_updated = Signal()

    def __init__(self, repo: Optional[Repository] = None, parent=None) -> None:
        super().__init__(parent)
        self._repo = repo or Repository()
        self._subject_id: Optional[int] = None
        self._current_topic_id: Optional[int] = None
        self._current_question: Optional[StudyQuestion] = None
        self._current_attempt: Optional[StudyCodeAttempt] = None
        self._attempts: List[StudyCodeAttempt] = []
        self._pending_source = "pasted"
        self._outcome = "untested"
        self._loading = False
        self._dirty = False
        self._build_ui()

    # ─── UI ──────────────────────────────────────────────────────────────────

    def _icon_btn(self, icon: str, tip: str, slot=None) -> QToolButton:
        b = QToolButton()
        b.setObjectName("sw_icon_btn")
        b.setIcon(get_icon(icon, "text_sub", 17))
        b.setIconSize(QSize(17, 17))
        b.setToolTip(tip)
        b.setAutoRaise(True)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        if slot is not None:
            b.clicked.connect(lambda _c=False: slot())
        return b

    @staticmethod
    def _section_label(text: str) -> QLabel:
        lbl = QLabel(text.upper())
        lbl.setObjectName("sw_label")
        return lbl

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(10)

        # ── Column 1: question navigator ────────────────────────────────────
        left = QFrame()
        left.setObjectName("sw_inner_card")
        ll = QVBoxLayout(left)
        ll.setContentsMargins(10, 10, 10, 10)
        ll.setSpacing(8)

        lh = QHBoxLayout()
        lt = QLabel("Questions")
        lt.setObjectName("sw_section_title")
        lh.addWidget(lt, 1)
        self._count_lbl = QLabel("")
        self._count_lbl.setObjectName("sw_hint")
        lh.addWidget(self._count_lbl)
        ll.addLayout(lh)
        self._progress = QProgressBar()
        self._progress.setObjectName("sw_thin_progress")
        self._progress.setTextVisible(False)
        self._progress.setFixedHeight(4)
        self._progress.setRange(0, 1)
        self._progress.setValue(0)
        ll.addWidget(self._progress)

        trow = QHBoxLayout()
        trow.setSpacing(4)
        self._topic_combo = QComboBox()
        self._topic_combo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._topic_combo.currentIndexChanged.connect(self._on_topic_combo_changed)
        trow.addWidget(self._topic_combo, 1)
        trow.addWidget(self._icon_btn("plus", "New topic", self._add_topic))
        ll.addLayout(trow)

        self._q_search = QLineEdit()
        self._q_search.setPlaceholderText("Filter questions…")
        self._q_search.setClearButtonEnabled(True)
        self._q_search.addAction(get_icon("search", "text_sub", 15), QLineEdit.ActionPosition.LeadingPosition)
        self._q_search.textChanged.connect(lambda _t: self.reload_questions())
        ll.addWidget(self._q_search)

        self._q_list = QListWidget()
        self._q_list.setObjectName("sw_question_list")
        self._q_list.setWordWrap(False)
        self._q_list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self._q_list.setUniformItemSizes(True)
        self._q_list.setItemDelegate(_QuestionDelegate(self._q_list))
        self._q_list.setMouseTracking(True)
        self._q_list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self._q_list.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        self._q_list.setMinimumWidth(170)
        self._q_list.currentItemChanged.connect(self._on_question_selected)
        ll.addWidget(self._q_list, 1)

        add_q_btn = QPushButton("New question")
        add_q_btn.setObjectName("sw_secondary_btn")
        add_q_btn.setIcon(get_icon("plus", "text_main", 14))
        add_q_btn.setToolTip("Add a question by hand (or use Materials → Detect questions)")
        add_q_btn.clicked.connect(self.create_coding_question)
        ll.addWidget(add_q_btn)
        self._left_panel = left
        left.setMinimumWidth(200)
        splitter.addWidget(left)

        # ── Column 2: question + attempts ───────────────────────────────────
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(8)

        # Question card
        q_card = QFrame()
        q_card.setObjectName("sw_inner_card")
        ql = QVBoxLayout(q_card)
        ql.setContentsMargins(14, 10, 14, 12)
        ql.setSpacing(6)

        q_top = QHBoxLayout()
        q_top.setSpacing(6)
        self._list_toggle = self._icon_btn("chevron_left", "Hide the question list (more room to code)", self._toggle_question_list)
        q_top.addWidget(self._list_toggle)
        self._q_num_badge = QLabel("Q")
        self._q_num_badge.setObjectName("sw_code_badge")
        q_top.addWidget(self._q_num_badge)
        self._q_title_lbl = QLabel("Select a question")
        self._q_title_lbl.setObjectName("sw_question_title")
        self._q_title_lbl.setWordWrap(True)
        self._q_title_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        q_top.addWidget(self._q_title_lbl, 1)

        self._status_combo = QComboBox()
        for key, (label, _var) in QUESTION_STATUS_META.items():
            self._status_combo.addItem(QPixmap(_dot_icon(_STATUS_COLOR.get(key, "text_sub"))), label, key)
        self._status_combo.setToolTip("Question status")
        self._status_combo.currentIndexChanged.connect(self._on_status_changed)
        q_top.addWidget(self._status_combo)

        self._pdf_ref_btn = QPushButton("PDF")
        self._pdf_ref_btn.setObjectName("sw_secondary_btn")
        self._pdf_ref_btn.setIcon(get_icon("pdf", "text_main", 14))
        self._pdf_ref_btn.setToolTip("Open the source page in the PDF reader")
        self._pdf_ref_btn.clicked.connect(self._open_pdf_ref)
        self._pdf_ref_btn.setVisible(False)
        q_top.addWidget(self._pdf_ref_btn)

        self._rough_btn = QPushButton("Rough work")
        self._rough_btn.setObjectName("sw_secondary_btn")
        self._rough_btn.setIcon(get_icon("pen", "text_main", 14))
        self._rough_btn.setToolTip("Open this question's rough book page (pen, eraser, shapes)")
        self._rough_btn.clicked.connect(self._emit_open_rough)
        q_top.addWidget(self._rough_btn)
        self._edit_q_btn = self._icon_btn("pen", "Edit question text", self._edit_question)
        self._edit_q_btn.setIcon(get_icon("settings", "text_sub", 16))
        q_top.addWidget(self._edit_q_btn)
        ql.addLayout(q_top)

        self._q_stmt = QTextBrowser()
        self._q_stmt.setObjectName("sw_statement")
        self._q_stmt.setOpenLinks(False)
        self._q_stmt.setMinimumHeight(56)
        self._q_stmt.setMaximumHeight(140)
        self._q_stmt.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        ql.addWidget(self._q_stmt)
        # Kept for callers that read the statement label directly.
        self._q_stmt_lbl = QLabel("")
        self._q_stmt_lbl.setVisible(False)

        self._notes_edit = QLineEdit()
        self._notes_edit.setPlaceholderText("Approach / constraints (e.g. O(n), handle negative numbers)…")
        self._notes_edit.editingFinished.connect(self._save_question_notes)
        ql.addWidget(self._notes_edit)
        rl.addWidget(q_card)

        # Attempt timeline
        tl_row = QHBoxLayout()
        tl_row.setSpacing(8)
        tl_row.addWidget(self._section_label("Attempts"))
        self._attempts_list = QListWidget()
        self._attempts_list.setObjectName("sw_attempt_strip")
        self._attempts_list.setFlow(QListView.Flow.LeftToRight)
        self._attempts_list.setWrapping(False)
        self._attempts_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._attempts_list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._attempts_list.setFixedHeight(46)
        self._attempts_list.setSpacing(3)
        self._attempts_list.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._attempts_list.currentItemChanged.connect(self._on_attempt_selected)
        tl_row.addWidget(self._attempts_list, 1)
        self._attempts_empty = QLabel("No attempts yet. Write your first solution below and press Ctrl+S. Every try is kept.")
        self._attempts_empty.setObjectName("sw_hint")
        self._attempts_empty.setWordWrap(True)
        self._attempts_empty.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._attempts_empty.setVisible(False)
        tl_row.addWidget(self._attempts_empty, 1)
        self._new_attempt_btn = QPushButton("New attempt")
        self._new_attempt_btn.setObjectName("sw_secondary_btn")
        self._new_attempt_btn.setIcon(get_icon("plus", "text_main", 14))
        self._new_attempt_btn.setToolTip("Start the next attempt from the current code")
        self._new_attempt_btn.clicked.connect(self.start_new_attempt)
        tl_row.addWidget(self._new_attempt_btn)
        rl.addLayout(tl_row)

        # Editor + debug log
        body_split = QSplitter(Qt.Orientation.Horizontal)
        body_split.setChildrenCollapsible(False)
        body_split.setHandleWidth(8)

        editor_box = QFrame()
        editor_box.setObjectName("sw_inner_card")
        el = QVBoxLayout(editor_box)
        el.setContentsMargins(8, 6, 8, 8)
        el.setSpacing(6)

        code_bar = FlowLayout(hSpacing=4, vSpacing=4)
        self._attempt_title = QLabel("Attempt #1")
        self._attempt_title.setObjectName("sw_section_title")
        code_bar.addWidget(self._attempt_title)
        self._filename_edit = QLineEdit("solution.c")
        self._filename_edit.setFixedWidth(130)
        self._filename_edit.setToolTip("File name")
        self._filename_edit.textChanged.connect(self._sync_language_from_filename)
        self._filename_edit.textChanged.connect(self._mark_dirty)
        code_bar.addWidget(self._filename_edit)
        self._lang_combo = QComboBox()
        for label, code in [("C", "c"), ("C++", "cpp"), ("Python", "python"), ("Plain text", "text")]:
            self._lang_combo.addItem(label, code)
        self._lang_combo.currentIndexChanged.connect(
            lambda _: self._editor.set_language(str(self._lang_combo.currentData() or "c"))
        )
        code_bar.addWidget(self._lang_combo)
        code_bar.addWidget(self._icon_btn("upload", "Load code from a file (.c, .cpp, .py)", self._upload_code_file))
        code_bar.addWidget(self._icon_btn("sparkles", "Format C/C++ code", self._format_current_code))
        code_bar.addWidget(self._icon_btn("copy", "Copy code", self.copy_code))
        code_bar.addWidget(self._icon_btn("download", "Save code to a file", self._download_code_file))
        self._diff_btn = self._icon_btn("history", "Compare with the previous attempt", self._show_diff_with_previous)
        code_bar.addWidget(self._diff_btn)
        el.addLayout(code_bar)

        self._editor = CodeEditorWidget(language="c")
        self._editor.setPlaceholderText("// Paste your code here, or load the .c file you wrote in VS Code…")
        self._editor.textChanged.connect(self._mark_dirty)
        el.addWidget(self._editor, 1)
        body_split.addWidget(editor_box)

        log_box = QFrame()
        log_box.setObjectName("sw_inner_card")
        lg = QVBoxLayout(log_box)
        lg.setContentsMargins(12, 10, 12, 10)
        lg.setSpacing(6)
        lg.addWidget(self._section_label("Result"))
        out_grid = QGridLayout()
        out_grid.setHorizontalSpacing(5)
        out_grid.setVerticalSpacing(5)
        self._outcome_group = QButtonGroup(self)
        self._outcome_group.setExclusive(True)
        self._outcome_btns: dict[str, QPushButton] = {}
        for i, (key, (label, _s, _c)) in enumerate(OUTCOME_META.items()):
            b = QPushButton(label)
            b.setObjectName("sw_outcome_btn")
            b.setProperty("outcome", key)
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip({"untested": "Not run yet", "compile_error": "Didn't compile",
                          "runtime_error": "Runtime error: crashed, segfault or infinite loop",
                          "wrong_output": "Ran, but the output was wrong",
                          "working": "Ran and gave the right output"}[key])
            b.clicked.connect(lambda _c=False, k=key: self._set_outcome(k, user=True))
            self._outcome_group.addButton(b)
            self._outcome_btns[key] = b
            out_grid.addWidget(b, i // 3, i % 3)
        lg.addLayout(out_grid)

        lg.addWidget(self._section_label("Errors I faced"))
        self._error_edit = QPlainTextEdit()
        self._error_edit.setObjectName("sw_mono")
        self._error_edit.setPlaceholderText(
            "Paste the compiler error or describe what went wrong\n"
            "e.g. error: expected ';' before 'return'"
        )
        self._error_edit.textChanged.connect(self._mark_dirty)
        lg.addWidget(self._error_edit, 1)

        lg.addWidget(self._section_label("How I fixed it"))
        self._fix_edit = QPlainTextEdit()
        self._fix_edit.setPlaceholderText("What you changed and why it works now…")
        self._fix_edit.textChanged.connect(self._mark_dirty)
        lg.addWidget(self._fix_edit, 1)

        self._attempt_notes = QLineEdit()
        self._attempt_notes.setPlaceholderText("One-line summary (shows on the attempt)")
        self._attempt_notes.textChanged.connect(self._mark_dirty)
        lg.addWidget(self._attempt_notes)
        body_split.addWidget(log_box)
        body_split.setStretchFactor(0, 3)
        body_split.setStretchFactor(1, 2)
        body_split.setSizes([600, 300])
        log_box.setMinimumWidth(220)
        rl.addWidget(body_split, 1)

        # Actions
        act = QHBoxLayout()
        act.setSpacing(8)
        self._save_attempt_btn = QPushButton("Save attempt")
        self._save_attempt_btn.setObjectName("sw_primary_btn")
        self._save_attempt_btn.setToolTip("Save this attempt (Ctrl+S)")
        self._save_attempt_btn.setShortcut("Ctrl+S")
        self._save_attempt_btn.clicked.connect(self._save_clicked)
        act.addWidget(self._save_attempt_btn)

        self._save_working_btn = QPushButton("Mark as final ★")
        self._save_working_btn.setObjectName("sw_secondary_btn")
        self._save_working_btn.setToolTip("This attempt works — keep it as the final answer and mark the question completed")
        self._save_working_btn.clicked.connect(self._save_final_clicked)
        act.addWidget(self._save_working_btn)

        self._dirty_lbl = QLabel("")
        self._dirty_lbl.setObjectName("sw_hint")
        self._dirty_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        act.addWidget(self._dirty_lbl, 1)

        self._mark_final_btn = QPushButton("Mark final")
        self._mark_final_btn.setObjectName("sw_secondary_btn")
        self._mark_final_btn.setToolTip("Mark the selected attempt as your final working solution")
        self._mark_final_btn.clicked.connect(self._mark_selected_attempt_final)
        self._mark_final_btn.setVisible(False)
        act.addWidget(self._mark_final_btn)
        del_att_btn = self._icon_btn("trash", "Delete the selected attempt", self._delete_selected_attempt)
        self._del_attempt_btn = del_att_btn
        act.addWidget(del_att_btn)
        el.addLayout(act)

        splitter.addWidget(right)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([240, 900])
        root.addWidget(splitter, 1)

        self._set_outcome("untested")
        self._set_workspace_enabled(False)

    # ─── Loading ─────────────────────────────────────────────────────────────

    def set_subject(self, subject_id: Optional[int], select_question_id: Optional[int] = None) -> None:
        self._autosave_if_dirty()
        self._subject_id = subject_id
        self._current_question = None
        self._current_attempt = None
        self._current_topic_id = None
        self.reload_topics(select_question_id=select_question_id)

    def open_question(self, question_id: int) -> None:
        self._autosave_if_dirty()
        q = self._repo.get_study_question(question_id)
        if q is None:
            return
        # Show the question even if the current topic filter would hide it.
        if self._current_topic_id is not None and q.topic_id != self._current_topic_id:
            self._current_topic_id = None
        self._q_search.blockSignals(True)
        self._q_search.clear()
        self._q_search.blockSignals(False)
        self.reload_topics(select_question_id=question_id)

    def reload_topics(self, select_question_id: Optional[int] = None) -> None:
        self._topic_combo.blockSignals(True)
        self._topic_combo.clear()
        self._topic_combo.addItem("All topics", None)
        if self._subject_id is not None:
            for t in self._repo.get_study_topics(self._subject_id):
                self._topic_combo.addItem(t.name, t.id)
        self._topic_combo.setCurrentIndex(max(0, self._topic_combo.findData(self._current_topic_id)))
        self._topic_combo.blockSignals(False)
        self.reload_questions(select_question_id=select_question_id)

    def _on_topic_combo_changed(self, _idx: int) -> None:
        self._autosave_if_dirty()
        self._current_topic_id = self._topic_combo.currentData()
        self.reload_questions()

    def reload_questions(self, select_question_id: Optional[int] = None) -> None:
        self._q_list.blockSignals(True)
        self._q_list.clear()
        if self._subject_id is None:
            self._q_list.blockSignals(False)
            self._set_workspace_enabled(False)
            return

        questions = self._repo.get_study_questions(
            self._subject_id,
            topic_id=int(self._current_topic_id) if self._current_topic_id is not None else None,
            search=self._q_search.text(),
        )
        target_id = select_question_id or (self._current_question.id if self._current_question else None)
        sel_row = 0 if questions else -1
        done = 0
        summaries = self._repo.get_code_attempt_summaries(self._subject_id)
        for idx, q in enumerate(questions):
            num = q.question_number or ""
            title = short_title(q.title or q.statement[:80])
            item = QListWidgetItem(f"{num}  {title}".strip())
            item.setToolTip(q.statement[:400])
            item.setData(Qt.ItemDataRole.UserRole, q.id)
            item.setData(_META_ROLE, {
                "number": num, "title": title, "status": q.status,
                "sub": _question_sub(q, summaries.get(q.id)),
            })
            self._q_list.addItem(item)
            if q.status == "completed":
                done += 1
            if target_id is not None and q.id == target_id:
                sel_row = idx
        self._q_list.blockSignals(False)
        self._set_progress(done, len(questions))

        if sel_row >= 0:
            self._q_list.setCurrentRow(sel_row)
            self._load_question(int(self._q_list.item(sel_row).data(Qt.ItemDataRole.UserRole)))
        else:
            self._current_question = None
            self._current_attempt = None
            self._set_workspace_enabled(False)
            self._q_num_badge.setVisible(False)
            self._q_title_lbl.setText("No questions yet")
            self._q_stmt.setHtml(
                "<p>Upload a PDF in <b>Materials</b> and click <b>Detect questions</b>, "
                "or add one with <b>New question</b>.</p>"
            )
            self._loading = True
            self._attempts_list.clear()
            self._attempts_list.setVisible(False)
            self._attempts_empty.setVisible(False)
            self._editor.clear()
            self._loading = False
            self._dirty = False

    def _set_workspace_enabled(self, enabled: bool) -> None:
        for w in (
            self._status_combo, self._notes_edit, self._filename_edit,
            self._lang_combo, self._editor, self._attempt_notes,
            self._save_attempt_btn, self._save_working_btn,
            self._attempts_list, self._mark_final_btn, self._error_edit,
            self._fix_edit, self._new_attempt_btn, self._rough_btn, self._edit_q_btn,
            self._del_attempt_btn, self._diff_btn,
        ):
            w.setEnabled(enabled)
        for b in self._outcome_btns.values():
            b.setEnabled(enabled)

    def _on_question_selected(self, item: Optional[QListWidgetItem], _prev) -> None:
        if item is None:
            return
        qid = item.data(Qt.ItemDataRole.UserRole)
        if qid is not None and (self._current_question is None or self._current_question.id != qid):
            self._autosave_if_dirty()
            self._load_question(int(qid))

    def _load_question(self, question_id: int) -> None:
        q = self._repo.get_study_question(question_id)
        if q is None:
            return
        self._current_question = q
        self._set_workspace_enabled(True)

        self._q_num_badge.setText(q.question_number or "Q")
        self._q_num_badge.setVisible(True)
        self._q_title_lbl.setText(q.title or "Question")
        self._q_stmt_lbl.setText(q.statement)
        self._q_stmt.setHtml(statement_html(q))
        self._notes_edit.setText(q.personal_notes)

        self._status_combo.blockSignals(True)
        self._status_combo.setCurrentIndex(max(0, self._status_combo.findData(q.status)))
        self._status_combo.blockSignals(False)

        if q.document_id and q.page_number:
            self._pdf_ref_btn.setText(f"PDF p.{q.page_number}")
            self._pdf_ref_btn.setVisible(True)
        else:
            self._pdf_ref_btn.setVisible(False)

        self._reload_attempts()

    def _attempt_chip_text(self, att: StudyCodeAttempt) -> str:
        star = "★ " if att.is_final_working else ""
        return f"{star}#{att.attempt_number} · {OUTCOME_META.get(att.outcome, OUTCOME_META['untested'])[1]}"

    def _reload_attempts(self, select_attempt_id: Optional[int] = None) -> None:
        self._attempts_list.blockSignals(True)
        self._attempts_list.clear()
        self._attempts = []
        if self._current_question is None or self._current_question.id is None:
            self._attempts_list.blockSignals(False)
            return

        # Oldest first reads like a story: #1 → #2 → #3 (final).
        self._attempts = list(reversed(self._repo.get_code_attempts(self._current_question.id)))
        sel_row = len(self._attempts) - 1 if self._attempts else -1
        final_idx = next((i for i, a in enumerate(self._attempts) if a.is_final_working), None)
        if select_attempt_id is None and final_idx is not None:
            sel_row = final_idx
        for idx, att in enumerate(self._attempts):
            item = QListWidgetItem(self._attempt_chip_text(att))
            color = OUTCOME_META.get(att.outcome, OUTCOME_META["untested"])[2]
            item.setIcon(QPixmap(_dot_icon(color)))
            ts = att.created_at.strftime("%d %b %H:%M") if att.created_at else ""
            tip = f"Attempt #{att.attempt_number} · {ts}"
            if att.notes:
                tip += f"\n{att.notes}"
            item.setToolTip(tip)
            item.setData(Qt.ItemDataRole.UserRole, att)
            self._attempts_list.addItem(item)
            if select_attempt_id and att.id == select_attempt_id:
                sel_row = idx
        self._attempts_list.blockSignals(False)
        self._attempts_list.setVisible(bool(self._attempts))
        self._attempts_empty.setVisible(not self._attempts)

        if sel_row >= 0:
            self._attempts_list.setCurrentRow(sel_row)
            self._attempts_list.scrollToItem(self._attempts_list.item(sel_row))
            self._load_attempt(self._attempts_list.item(sel_row).data(Qt.ItemDataRole.UserRole))
        else:
            self._current_attempt = None
            self._begin_blank_attempt(copy_code=False)

    def _begin_blank_attempt(self, copy_code: bool) -> None:
        """Editor state for an attempt that hasn't been saved yet."""
        self._loading = True
        self._current_attempt = None
        next_no = (max((a.attempt_number for a in self._attempts), default=0) + 1)
        self._attempt_title.setText(f"Attempt #{next_no} (new)")
        if not copy_code:
            qnum = (self._current_question.question_number if self._current_question else "") or "solution"
            safe = "".join(ch if ch.isalnum() else "_" for ch in qnum.lower()).strip("_") or "solution"
            self._filename_edit.setText(f"{safe}.c")
            self._editor.clear()
        self._error_edit.clear()
        self._fix_edit.clear()
        self._attempt_notes.clear()
        self._set_outcome("untested")
        self._loading = False
        self._dirty = False
        self._mark_final_btn.setVisible(False)
        self._save_working_btn.setText("Mark as final ★")
        self._save_working_btn.setEnabled(True)
        self._diff_btn.setEnabled(bool(self._attempts))
        self._update_dirty_label()

    def _on_attempt_selected(self, item: Optional[QListWidgetItem], _prev) -> None:
        if item is not None:
            att = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(att, StudyCodeAttempt):
                if self._current_attempt is None or self._current_attempt.id != att.id:
                    self._autosave_if_dirty(reload=False)
                self._load_attempt(att)

    def _load_attempt(self, att: StudyCodeAttempt) -> None:
        self._loading = True
        self._current_attempt = att
        final = "  ★ final" if att.is_final_working else ""
        self._attempt_title.setText(f"Attempt #{att.attempt_number}{final}")
        self._filename_edit.setText(att.filename)
        idx = self._lang_combo.findData(att.language)
        if idx >= 0:
            self._lang_combo.setCurrentIndex(idx)
        self._editor.set_language(att.language)
        self._editor.setPlainText(att.code_content)
        self._attempt_notes.setText(att.notes)
        self._error_edit.setPlainText(att.error_text)
        self._fix_edit.setPlainText(att.fix_notes)
        self._set_outcome(att.outcome)
        self._loading = False
        self._dirty = False
        self._mark_final_btn.setVisible(False)
        self._save_working_btn.setText("Final ★" if att.is_final_working else "Mark as final ★")
        self._save_working_btn.setEnabled(not att.is_final_working or self._dirty)
        prev = self._previous_attempt_of(att)
        self._diff_btn.setEnabled(prev is not None)
        self._update_dirty_label()

    # ─── Dirty tracking / autosave ──────────────────────────────────────────

    def _mark_dirty(self, *_args) -> None:
        if self._loading or self._current_question is None:
            return
        if not self._dirty:
            self._dirty = True
            self._save_working_btn.setEnabled(True)
            self._update_dirty_label()

    def _update_dirty_label(self) -> None:
        if self._dirty:
            self._dirty_lbl.setText("Unsaved changes — saved automatically when you switch")
        elif self._current_attempt is not None:
            self._dirty_lbl.setText("Saved")
        else:
            self._dirty_lbl.setText("")
        self._save_attempt_btn.setText(
            f"Save attempt #{self._current_attempt.attempt_number}" if self._current_attempt else "Save attempt"
        )

    def _autosave_if_dirty(self, reload: bool = True) -> None:
        if not self._dirty or self._current_question is None or self._current_question.id is None:
            return
        if self._current_attempt is not None:
            self._update_current_attempt(reload=reload)
        elif self._editor.toPlainText().strip():
            self.save_new_attempt(mark_final=False, quiet=True, reload=reload)
        self._dirty = False

    def flush_pending_save(self) -> None:
        self._autosave_if_dirty()

    # ─── Outcome ─────────────────────────────────────────────────────────────

    def _set_outcome(self, key: str, user: bool = False) -> None:
        key = key if key in OUTCOME_META else "untested"
        self._outcome = key
        for k, b in self._outcome_btns.items():
            b.setChecked(k == key)
        if user:
            self._mark_dirty()

    # ─── Actions ─────────────────────────────────────────────────────────────

    def _add_topic(self) -> None:
        if self._subject_id is None:
            return
        name, ok = QInputDialog.getText(self, "New Topic", "Topic name (e.g. Recursion, Structures):")
        if not ok or not name.strip():
            return
        try:
            topic = StudyTopic(subject_id=self._subject_id, unit_name="Core Practice", name=name.strip())
            tid = self._repo.save_study_topic(topic)
            self._current_topic_id = tid
            self.reload_topics()
            self.data_updated.emit()
        except Exception as exc:
            QMessageBox.warning(self, "Could not add topic", str(exc))

    def create_coding_question(self) -> Optional[StudyQuestion]:
        if self._subject_id is None:
            return None
        draft = StudyQuestion(subject_id=self._subject_id, statement="", question_number="", title="")
        dlg = _QuestionEditDialog(draft, self)
        dlg.setWindowTitle("New question")
        n_existing = len(self._repo.get_study_questions(self._subject_id))
        dlg.num.setText(f"Q{n_existing + 1}")
        dlg.stmt.setPlaceholderText("Paste the full question, including sample input/output…")
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        stmt = dlg.stmt.toPlainText().strip()
        title = dlg.title.text().strip()
        if not stmt and not title:
            return None
        from utils.question_extractor import make_question_title

        q = StudyQuestion(
            subject_id=self._subject_id,
            topic_id=int(self._current_topic_id) if self._current_topic_id is not None else None,
            question_number=dlg.num.text().strip(),
            title=title or make_question_title(stmt),
            statement=stmt or title,
            status="practicing",
        )
        qid = self._repo.save_study_question(q)
        self.reload_questions(select_question_id=qid)
        self.data_updated.emit()
        return q

    def _edit_question(self) -> None:
        q = self._current_question
        if q is None:
            return
        dlg = _QuestionEditDialog(q, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        q.question_number = dlg.num.text().strip()
        q.title = dlg.title.text().strip()
        q.statement = dlg.stmt.toPlainText().strip() or q.title or q.statement
        self._repo.save_study_question(q)
        self.reload_questions(select_question_id=q.id)
        self.data_updated.emit()

    def start_new_attempt(self) -> None:
        """Begin the next attempt, starting from the code currently in the editor."""
        if self._current_question is None:
            return
        self._autosave_if_dirty(reload=False)
        if self._current_attempt is not None or self._attempts:
            self._reload_attempts_keep_selection_off()
        self._begin_blank_attempt(copy_code=True)
        self._editor.setFocus()

    def _reload_attempts_keep_selection_off(self) -> None:
        # Refresh chips (an autosave may have changed labels) without loading one.
        if self._current_question is None:
            return
        self._attempts = list(reversed(self._repo.get_code_attempts(self._current_question.id)))
        self._attempts_list.blockSignals(True)
        self._attempts_list.clear()
        for att in self._attempts:
            item = QListWidgetItem(self._attempt_chip_text(att))
            item.setIcon(QPixmap(_dot_icon(OUTCOME_META.get(att.outcome, OUTCOME_META["untested"])[2])))
            item.setData(Qt.ItemDataRole.UserRole, att)
            self._attempts_list.addItem(item)
        self._attempts_list.setCurrentRow(-1)
        self._attempts_list.clearSelection()
        self._attempts_list.blockSignals(False)
        self._attempts_list.setVisible(bool(self._attempts))
        self._attempts_empty.setVisible(not self._attempts)

    def _save_clicked(self) -> None:
        if self._current_attempt is not None:
            self._update_current_attempt()
        else:
            self.save_new_attempt(mark_final=False)

    def _save_final_clicked(self) -> None:
        if self._current_attempt is not None and not self._dirty:
            if self._outcome != "working":
                self._set_outcome("working")
                self._dirty = True
            self._update_current_attempt(reload=False)
            self._mark_selected_attempt_final()
        else:
            if self._current_attempt is not None:
                # Edited an existing attempt: save edits into it, then make it final.
                if self._outcome == "untested":
                    self._set_outcome("working")
                self._update_current_attempt(reload=False)
                self._mark_selected_attempt_final()
            else:
                self.save_new_attempt(mark_final=True)

    def save_new_attempt(
        self,
        mark_final: bool = False,
        source: Optional[str] = None,
        quiet: bool = False,
        reload: bool = True,
    ) -> Optional[StudyCodeAttempt]:
        if self._current_question is None or self._current_question.id is None:
            return None
        code = self._editor.toPlainText()
        if not code.strip():
            if not quiet:
                QMessageBox.information(self, "Empty Code", "Paste or load your code before saving an attempt.")
            return None
        fname = self._filename_edit.text().strip() or "solution.c"
        lang = str(self._lang_combo.currentData() or detect_language_from_filename(fname))
        outcome = self._outcome
        if mark_final and outcome == "untested":
            outcome = "working"
        att = StudyCodeAttempt(
            question_id=self._current_question.id,
            language=lang,
            filename=fname,
            code_content=code,
            notes=self._attempt_notes.text().strip(),
            is_final_working=mark_final,
            source=source or self._pending_source,
            outcome=outcome,
            error_text=self._error_edit.toPlainText().rstrip(),
            fix_notes=self._fix_edit.toPlainText().rstrip(),
        )
        aid = self._repo.save_code_attempt(att)
        self._pending_source = "pasted"
        self._dirty = False
        if self._current_question.status == "not_started" and not mark_final:
            self._set_question_status("practicing")
        if mark_final and self._current_question.status != "completed":
            self._set_question_status("completed")
        if reload:
            self._reload_attempts(select_attempt_id=aid)
        self._refresh_current_question_item()
        self.data_updated.emit()
        return att

    def _update_current_attempt(self, reload: bool = True) -> None:
        att = self._current_attempt
        if att is None or att.id is None:
            return
        code = self._editor.toPlainText()
        if not code.strip():
            return
        att.code_content = code
        att.filename = self._filename_edit.text().strip() or att.filename
        att.language = str(self._lang_combo.currentData() or att.language)
        att.notes = self._attempt_notes.text().strip()
        att.outcome = self._outcome
        att.error_text = self._error_edit.toPlainText().rstrip()
        att.fix_notes = self._fix_edit.toPlainText().rstrip()
        self._repo.save_code_attempt(att)
        self._dirty = False
        if reload:
            self._reload_attempts(select_attempt_id=att.id)
        else:
            self._update_dirty_label()
        self.data_updated.emit()

    def _set_question_status(self, status: str) -> None:
        if self._current_question is None or self._current_question.id is None:
            return
        self._repo.set_study_question_status(self._current_question.id, status)
        self._current_question.status = status
        self._status_combo.blockSignals(True)
        self._status_combo.setCurrentIndex(max(0, self._status_combo.findData(status)))
        self._status_combo.blockSignals(False)
        self._refresh_current_question_item()

    def _set_progress(self, done: int, total: int) -> None:
        self._count_lbl.setText(f"{done} of {total} solved" if total else "")
        self._progress.setRange(0, max(1, total))
        self._progress.setValue(done)

    def _toggle_question_list(self) -> None:
        show = not self._left_panel.isVisible()
        self._left_panel.setVisible(show)
        self._list_toggle.setIcon(get_icon("chevron_left" if show else "chevron_right", "text_sub", 17))
        self._list_toggle.setToolTip("Hide the question list (more room to code)" if show else "Show the question list")

    def _refresh_current_question_item(self) -> None:
        q = self._current_question
        if q is None or self._subject_id is None:
            return
        summary = self._repo.get_code_attempt_summaries(self._subject_id).get(q.id)
        done = 0
        for i in range(self._q_list.count()):
            item = self._q_list.item(i)
            meta = dict(item.data(_META_ROLE) or {})
            if item.data(Qt.ItemDataRole.UserRole) == q.id:
                meta["status"] = q.status
                meta["sub"] = _question_sub(q, summary)
                item.setData(_META_ROLE, meta)
            if meta.get("status") == "completed":
                done += 1
        self._set_progress(done, self._q_list.count())

    def _upload_code_file(self) -> None:
        if self._current_question is None:
            return
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Load Source File", "", "Code Files (*.c *.cpp *.h *.py *.txt);;All Files (*.*)"
        )
        if not file_path:
            return
        self.load_code_from_path(Path(file_path))

    def load_code_from_path(self, path: Path) -> None:
        try:
            content = Path(path).read_text(encoding="utf-8", errors="replace")
        except Exception as exc:
            QMessageBox.warning(self, "Read Failed", f"Could not read file:\n{exc}")
            return
        # Loading a file starts a new attempt rather than overwriting a saved one.
        if self._current_attempt is not None:
            self._autosave_if_dirty(reload=False)
            self._reload_attempts_keep_selection_off()
            self._begin_blank_attempt(copy_code=True)
        self._filename_edit.setText(Path(path).name)
        lang = detect_language_from_filename(Path(path).name)
        idx = self._lang_combo.findData(lang)
        if idx >= 0:
            self._lang_combo.setCurrentIndex(idx)
        self._editor.set_language(lang)
        self._editor.setPlainText(content)
        self._pending_source = "uploaded"

    def _download_code_file(self) -> None:
        code = self._editor.toPlainText()
        if not code.strip():
            return
        default_name = self._filename_edit.text().strip() or "solution.c"
        save_path, _ = QFileDialog.getSaveFileName(
            self, "Save Source File", default_name,
            "C Source (*.c);;C++ (*.cpp);;Python (*.py);;Text (*.txt);;All Files (*.*)",
        )
        if not save_path:
            return
        Path(save_path).write_text(code, encoding="utf-8")

    def copy_code(self) -> None:
        code = self._editor.toPlainText()
        if code:
            cb = QApplication.clipboard()
            if cb:
                cb.setText(code)
                self._dirty_lbl.setText("Code copied")

    def _format_current_code(self) -> None:
        lang = str(self._lang_combo.currentData() or "c")
        if lang in ("c", "cpp"):
            self._editor.setPlainText(format_c_code(self._editor.toPlainText()))

    def _mark_selected_attempt_final(self) -> None:
        if self._current_attempt is None or self._current_attempt.id is None:
            return
        if self._current_attempt.outcome == "untested":
            self._current_attempt.outcome = "working"
            self._repo.save_code_attempt(self._current_attempt)
        self._repo.mark_code_attempt_final_working(self._current_attempt.id)
        if self._current_question and self._current_question.status != "completed":
            self._set_question_status("completed")
        self._reload_attempts(select_attempt_id=self._current_attempt.id)
        self.data_updated.emit()

    def _delete_selected_attempt(self) -> None:
        if self._current_attempt is None or self._current_attempt.id is None:
            return
        ans = QMessageBox.question(
            self,
            "Delete attempt?",
            f"Delete attempt #{self._current_attempt.attempt_number} and its error/fix notes?",
            QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
            QMessageBox.StandardButton.Cancel,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        self._repo.delete_code_attempt(self._current_attempt.id)
        self._current_attempt = None
        self._dirty = False
        self._reload_attempts()
        self.data_updated.emit()

    def _previous_attempt_of(self, att: StudyCodeAttempt) -> Optional[StudyCodeAttempt]:
        older = [a for a in self._attempts if a.attempt_number < att.attempt_number]
        return older[-1] if older else None

    def _show_diff_with_previous(self) -> None:
        if self._current_attempt is not None:
            base = self._previous_attempt_of(self._current_attempt)
            new_label = f"Attempt #{self._current_attempt.attempt_number}"
        else:
            base = self._attempts[-1] if self._attempts else None
            new_label = "Current (unsaved)"
        if base is None:
            return
        old_lines = base.code_content.splitlines()
        new_lines = self._editor.toPlainText().splitlines()
        tm = ThemeManager.instance()
        rows = []
        for line in difflib.unified_diff(old_lines, new_lines, lineterm="", n=2):
            if line.startswith(("---", "+++")):
                continue
            esc = html.escape(line) or "&nbsp;"
            if line.startswith("@@"):
                rows.append(f"<div style='color:{tm.color('info_text')}'>{esc}</div>")
            elif line.startswith("+"):
                rows.append(f"<div style='background:{tm.color('success_bg')};color:{tm.color('success_text')}'>{esc}</div>")
            elif line.startswith("-"):
                rows.append(f"<div style='background:{tm.color('danger_bg')};color:{tm.color('danger_text')}'>{esc}</div>")
            else:
                rows.append(f"<div>{esc}</div>")
        if not rows:
            rows = ["<div>No code changes between these attempts.</div>"]

        dlg = QDialog(self)
        dlg.setWindowTitle(f"What changed: Attempt #{base.attempt_number} → {new_label}")
        dlg.resize(760, 560)
        dlg.setObjectName("study_workspace_root")
        apply_study_workspace_theme(dlg)
        lay = QVBoxLayout(dlg)
        info = QLabel(
            f"<b>Attempt #{base.attempt_number}</b> ({OUTCOME_META.get(base.outcome, OUTCOME_META['untested'])[1]}) "
            f"→ <b>{new_label}</b>. Red lines were removed, green lines were added."
        )
        info.setWordWrap(True)
        lay.addWidget(info)
        view = QTextBrowser()
        view.setObjectName("sw_statement")
        view.setHtml(
            "<pre style='font-family:Consolas,monospace;font-size:12px;margin:0'>" + "".join(rows) + "</pre>"
        )
        lay.addWidget(view, 1)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(dlg.reject)
        bb.accepted.connect(dlg.accept)
        lay.addWidget(bb)
        dlg.exec()

    def _on_status_changed(self, _index: int) -> None:
        if self._current_question is None or self._current_question.id is None:
            return
        self._set_question_status(str(self._status_combo.currentData() or "not_started"))
        self.data_updated.emit()

    def _save_question_notes(self) -> None:
        if self._current_question is None:
            return
        if self._notes_edit.text() == (self._current_question.personal_notes or ""):
            return
        self._current_question.personal_notes = self._notes_edit.text()
        self._repo.save_study_question(self._current_question)
        self.data_updated.emit()

    def _open_pdf_ref(self) -> None:
        if self._current_question and self._current_question.document_id:
            self._autosave_if_dirty()
            self.open_pdf_requested.emit(
                int(self._current_question.document_id), int(self._current_question.page_number or 1)
            )

    def _emit_open_rough(self) -> None:
        if self._current_question and self._current_question.id:
            self._autosave_if_dirty()
            self.open_rough_requested.emit(int(self._current_question.id))

    def _sync_language_from_filename(self, name: str) -> None:
        lang = detect_language_from_filename(name)
        idx = self._lang_combo.findData(lang)
        if idx >= 0 and idx != self._lang_combo.currentIndex():
            self._lang_combo.setCurrentIndex(idx)
