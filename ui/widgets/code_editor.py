"""Syntax-highlighted monospace code editor with line numbers for PPS and C/code practice."""
from __future__ import annotations

import re

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QPainter,
    QSyntaxHighlighter,
    QTextCharFormat,
    QTextDocument,
)
from PySide6.QtWidgets import QPlainTextEdit, QWidget

from ui.theme import ThemeManager


class CodeSyntaxHighlighter(QSyntaxHighlighter):
    """Syntax highlighter supporting C, C++, and Python code cleanly in Light & Dark themes."""

    _C_KEYWORDS = (
        "auto", "break", "case", "char", "const", "continue", "default", "do",
        "double", "else", "enum", "extern", "float", "for", "goto", "if",
        "inline", "int", "long", "register", "restrict", "return", "short",
        "signed", "sizeof", "static", "struct", "switch", "typedef", "union",
        "unsigned", "void", "volatile", "while", "bool", "true", "false",
        "NULL", "size_t", "printf", "scanf", "malloc", "calloc", "free",
    )
    _PY_KEYWORDS = (
        "and", "as", "assert", "async", "await", "break", "class", "continue",
        "def", "del", "elif", "else", "except", "False", "finally", "for",
        "from", "global", "if", "import", "in", "is", "lambda", "None",
        "nonlocal", "not", "or", "pass", "raise", "return", "True", "try",
        "while", "with", "yield",
    )

    def __init__(self, document: QTextDocument, language: str = "c") -> None:
        super().__init__(document)
        self._language = (language or "c").lower()
        self._rules: list[tuple[re.Pattern, QTextCharFormat]] = []
        self._comment_fmt = QTextCharFormat()
        self._rebuild_formats()

    def set_language(self, language: str) -> None:
        lang = (language or "c").lower()
        if lang != self._language:
            self._language = lang
            self._rebuild_formats()
            self.rehighlight()

    def refresh_theme(self) -> None:
        self._rebuild_formats()
        self.rehighlight()

    def _rebuild_formats(self) -> None:
        is_dark = ThemeManager.instance().is_dark
        self._rules.clear()

        kw_fmt = QTextCharFormat()
        kw_fmt.setForeground(QColor("#818CF8" if is_dark else "#4F46E5"))
        kw_fmt.setFontWeight(QFont.Weight.Bold)

        preproc_fmt = QTextCharFormat()
        preproc_fmt.setForeground(QColor("#F472B6" if is_dark else "#BE185D"))

        num_fmt = QTextCharFormat()
        num_fmt.setForeground(QColor("#F59E0B" if is_dark else "#B45309"))

        str_fmt = QTextCharFormat()
        str_fmt.setForeground(QColor("#34D399" if is_dark else "#047857"))

        fn_fmt = QTextCharFormat()
        fn_fmt.setForeground(QColor("#38BDF8" if is_dark else "#0369A1"))

        self._comment_fmt = QTextCharFormat()
        self._comment_fmt.setForeground(QColor("#64748B" if is_dark else "#6B7280"))
        self._comment_fmt.setFontItalic(True)

        keywords = self._PY_KEYWORDS if self._language == "python" else self._C_KEYWORDS
        if self._language in ("c", "cpp", "python"):
            for kw in keywords:
                self._rules.append((re.compile(rf"\b{re.escape(kw)}\b"), kw_fmt))
            self._rules.append((re.compile(r"\b[0-9]+(?:\.[0-9]+)?(?:[uUlLfF]*)\b"), num_fmt))
            self._rules.append((re.compile(r"\b[A-Za-z_][A-Za-z0-9_]*(?=\s*\()"), fn_fmt))

        if self._language in ("c", "cpp"):
            self._rules.append((re.compile(r"^\s*#\s*[A-Za-z_]+.*$"), preproc_fmt))
            self._rules.append((re.compile(r"//[^\n]*"), self._comment_fmt))
        elif self._language == "python":
            self._rules.append((re.compile(r"#[^\n]*"), self._comment_fmt))

        self._rules.append((re.compile(r'"(?:\\.|[^"\\])*"'), str_fmt))
        self._rules.append((re.compile(r"'(?:\\.|[^'\\])*'"), str_fmt))

    def highlightBlock(self, text: str) -> None:
        for pattern, fmt in self._rules:
            for match in pattern.finditer(text):
                self.setFormat(match.start(), match.end() - match.start(), fmt)

        if self._language not in ("c", "cpp"):
            return

        # Multi-line /* ... */ block comments
        self.setCurrentBlockState(0)
        start_idx = 0
        if self.previousBlockState() != 1:
            start_idx = text.find("/*")
        while start_idx >= 0:
            end_idx = text.find("*/", start_idx + 2)
            if end_idx == -1:
                self.setCurrentBlockState(1)
                comment_len = len(text) - start_idx
                self.setFormat(start_idx, comment_len, self._comment_fmt)
                break
            else:
                comment_len = end_idx - start_idx + 2
                self.setFormat(start_idx, comment_len, self._comment_fmt)
                start_idx = text.find("/*", start_idx + comment_len)


class _LineNumberArea(QWidget):
    def __init__(self, editor: "CodeEditorWidget") -> None:
        super().__init__(editor)
        self._editor = editor

    def sizeHint(self) -> QSize:
        return QSize(self._editor.line_number_area_width(), 0)

    def paintEvent(self, event) -> None:
        self._editor.paint_line_numbers(event)


class CodeEditorWidget(QPlainTextEdit):
    """Monospace code editor with line numbers and C/Python syntax highlighting."""

    def __init__(self, language: str = "c", parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("sw_code_editor")
        font = QFont("Consolas")
        if not font.exactMatch():
            font = QFont("Courier New")
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setPointSize(10)
        self.setFont(font)
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)

        self._line_area = _LineNumberArea(self)
        self._highlighter = CodeSyntaxHighlighter(self.document(), language=language)

        self.blockCountChanged.connect(self._update_line_area_width)
        self.updateRequest.connect(self._update_line_area)
        ThemeManager.instance().theme_changed.connect(self._on_theme_changed)

        self._update_line_area_width(0)

    def set_language(self, language: str) -> None:
        self._highlighter.set_language(language)

    def line_number_area_width(self) -> int:
        digits = max(2, len(str(max(1, self.blockCount()))))
        return 14 + self.fontMetrics().horizontalAdvance("9") * digits

    def _update_line_area_width(self, _count: int) -> None:
        self.setViewportMargins(self.line_number_area_width(), 0, 0, 0)

    def _update_line_area(self, rect: QRect, dy: int) -> None:
        if dy:
            self._line_area.scroll(0, dy)
        else:
            self._line_area.update(0, rect.y(), self._line_area.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self._update_line_area_width(0)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        cr = self.contentsRect()
        self._line_area.setGeometry(
            QRect(cr.left(), cr.top(), self.line_number_area_width(), cr.height())
        )

    def paint_line_numbers(self, event) -> None:
        tm = ThemeManager.instance()
        painter = QPainter(self._line_area)
        gutter_bg = QColor("#0E1219" if tm.is_dark else "#F1F5F9")
        gutter_fg = QColor("#64748B" if tm.is_dark else "#64748B")
        painter.fillRect(event.rect(), gutter_bg)

        block = self.firstVisibleBlock()
        block_number = block.blockNumber()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + round(self.blockBoundingRect(block).height())

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                painter.setPen(gutter_fg)
                painter.drawText(
                    0,
                    top,
                    self._line_area.width() - 6,
                    self.fontMetrics().height(),
                    Qt.AlignmentFlag.AlignRight,
                    str(block_number + 1),
                )
            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            block_number += 1

    def _on_theme_changed(self, _is_dark: bool) -> None:
        self._highlighter.refresh_theme()
        self._line_area.update()
