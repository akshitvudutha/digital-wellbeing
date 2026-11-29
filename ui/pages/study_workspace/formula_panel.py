"""Subject Formula Library with offline mathtext equation rendering, search, unit grouping & favourites."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from database.models import StudyFormula
from database.repository import Repository
from ui.pages.study_workspace._style import clear_layout
from ui.theme import ThemeManager
from utils.formula_renderer import render_formula_pixmap


class _FormulaDialog(QDialog):
    """Modal dialog for creating or editing a formula with live math preview."""

    def __init__(
        self,
        repo: Repository,
        subject_id: int,
        formula: Optional[StudyFormula] = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._repo = repo
        self._subject_id = subject_id
        self._formula = formula
        self.setWindowTitle("Edit Formula" if formula else "Add Formula")
        self.setMinimumWidth(520)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self._name = QLineEdit(formula.name if formula else "")
        self._name.setPlaceholderText("e.g. Quadratic Formula, Ohm's Law, Integration by Parts")

        self._unit = QLineEdit(formula.unit_name if formula else "")
        self._unit.setPlaceholderText("e.g. Unit 1 · Calculus")

        self._topic = QComboBox()
        self._topic.addItem("General (No Topic)", None)
        for t in repo.get_study_topics(subject_id):
            self._topic.addItem(t.name, t.id)
        if formula and formula.topic_id is not None:
            self._topic.setCurrentIndex(max(0, self._topic.findData(formula.topic_id)))

        self._expr = QLineEdit(formula.expression if formula else "")
        self._expr.setPlaceholderText(r"e.g. x = \frac{-b \pm \sqrt{b^2 - 4ac}}{2a}")
        self._expr.textChanged.connect(self._update_preview)

        self._preview_lbl = QLabel()
        self._preview_lbl.setMinimumHeight(56)
        self._preview_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._preview_lbl.setObjectName("sw_inner_card")

        self._vars = QLineEdit(formula.variables_desc if formula else "")
        self._vars.setPlaceholderText("e.g. a, b, c: quadratic coefficients; x: root")

        self._desc = QTextEdit(formula.description if formula else "")
        self._desc.setMaximumHeight(80)
        self._desc.setPlaceholderText("When to use, assumptions, edge cases...")

        self._fav = QCheckBox("Mark as favourite")
        self._fav.setChecked(formula.is_favourite if formula else False)

        form.addRow("Formula Name", self._name)
        form.addRow("Unit / Chapter", self._unit)
        form.addRow("Topic", self._topic)
        form.addRow("Expression (LaTeX/Math)", self._expr)
        form.addRow("Rendered Preview", self._preview_lbl)
        form.addRow("Variables", self._vars)
        form.addRow("Notes / Description", self._desc)
        form.addRow("", self._fav)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._update_preview()

    def _update_preview(self) -> None:
        expr = self._expr.text().strip()
        if not expr:
            self._preview_lbl.setPixmap(self._preview_lbl.pixmap())
            self._preview_lbl.setText("Type a math expression above to preview...")
            return
        color = "#F8FAFC" if ThemeManager.instance().is_dark else "#0F172A"
        pm = render_formula_pixmap(expr, color=color, dpi=150, max_width=420)
        if pm is not None:
            self._preview_lbl.setText("")
            self._preview_lbl.setPixmap(pm)
        else:
            self._preview_lbl.setText(expr)

    def _on_accept(self) -> None:
        if not self._name.text().strip() or not self._expr.text().strip():
            QMessageBox.warning(self, "Missing Fields", "Enter both a formula name and expression.")
            return
        self.accept()

    def build_formula(self) -> StudyFormula:
        return StudyFormula(
            id=self._formula.id if self._formula else None,
            subject_id=self._subject_id,
            topic_id=self._topic.currentData(),
            unit_name=self._unit.text().strip(),
            name=self._name.text().strip(),
            expression=self._expr.text().strip(),
            variables_desc=self._vars.text().strip(),
            description=self._desc.toPlainText().strip(),
            is_favourite=self._fav.isChecked(),
        )


class FormulaLibraryPanel(QWidget):
    """Subject-scoped Formula Library with mathematical SVG rendering, search & favourites."""

    data_updated = Signal()

    def __init__(self, repo: Optional[Repository] = None, parent=None) -> None:
        super().__init__(parent)
        self._repo = repo or Repository()
        self._subject_id: Optional[int] = None
        self._build_ui()
        ThemeManager.instance().theme_changed.connect(self._on_theme_changed)

    def _on_theme_changed(self, _is_dark: bool) -> None:
        if self._subject_id is not None and self.isVisible():
            self.reload_formulas()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

        # Toolbar
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText("Search formulas by name, expression, variables, or unit...")
        self._search_edit.textChanged.connect(lambda _: self.reload_formulas())
        bar.addWidget(self._search_edit, 2)

        self._topic_filter = QComboBox()
        self._topic_filter.currentIndexChanged.connect(lambda _: self.reload_formulas())
        bar.addWidget(self._topic_filter, 1)

        self._fav_only = QCheckBox("Favourites Only")
        self._fav_only.toggled.connect(lambda _: self.reload_formulas())
        bar.addWidget(self._fav_only)

        add_btn = QPushButton("+ Add Formula")
        add_btn.setObjectName("sw_primary_btn")
        add_btn.clicked.connect(self._add_formula)
        bar.addWidget(add_btn)
        root.addLayout(bar)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        container = QWidget()
        self._cards_layout = QVBoxLayout(container)
        self._cards_layout.setContentsMargins(0, 0, 0, 0)
        self._cards_layout.setSpacing(10)
        scroll.setWidget(container)
        root.addWidget(scroll, 1)

    def set_subject(self, subject_id: Optional[int]) -> None:
        self._subject_id = subject_id
        self.refresh_topics()
        self.reload_formulas()

    def refresh_topics(self) -> None:
        prev = self._topic_filter.currentData()
        self._topic_filter.blockSignals(True)
        self._topic_filter.clear()
        self._topic_filter.addItem("All Topics", None)
        if self._subject_id is not None:
            for t in self._repo.get_study_topics(self._subject_id):
                self._topic_filter.addItem(t.name, t.id)
        self._topic_filter.setCurrentIndex(max(0, self._topic_filter.findData(prev)))
        self._topic_filter.blockSignals(False)

    def reload_formulas(self) -> None:
        clear_layout(self._cards_layout)
        if self._subject_id is None:
            return
        topic_id = self._topic_filter.currentData()
        formulas = self._repo.get_study_formulas(
            self._subject_id,
            topic_id=int(topic_id) if topic_id is not None else None,
            favourites_only=self._fav_only.isChecked(),
            search=self._search_edit.text(),
        )
        topics_map = {t.id: t.name for t in self._repo.get_study_topics(self._subject_id)}
        eq_color = "#F8FAFC" if ThemeManager.instance().is_dark else "#0F172A"

        if not formulas:
            empty = QLabel("No formulas matching filter yet. Click '+ Add Formula' to build your sheet.")
            empty.setObjectName("sw_hint")
            self._cards_layout.addWidget(empty)
            self._cards_layout.addStretch()
            return

        for f in formulas:
            card = QFrame()
            card.setObjectName("sw_inner_card")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(14, 12, 14, 12)
            cl.setSpacing(6)

            hdr = QHBoxLayout()
            name_lbl = QLabel(f.name)
            name_lbl.setObjectName("sw_section_title")
            hdr.addWidget(name_lbl)

            tags = [x for x in (f.unit_name, topics_map.get(f.topic_id)) if x]
            if tags:
                tag_lbl = QLabel(" · ".join(tags))
                tag_lbl.setObjectName("sw_code_badge")
                hdr.addWidget(tag_lbl)
            hdr.addStretch()

            fav_btn = QPushButton("★" if f.is_favourite else "☆")
            fav_btn.setObjectName("sw_secondary_btn")
            fav_btn.setToolTip("Toggle Favourite")
            fav_btn.clicked.connect(lambda _c=False, fid=f.id, cur=f.is_favourite: self._toggle_fav(fid, not cur))
            hdr.addWidget(fav_btn)

            edit_btn = QPushButton("Edit")
            edit_btn.setObjectName("sw_secondary_btn")
            edit_btn.clicked.connect(lambda _c=False, item=f: self._edit_formula(item))
            hdr.addWidget(edit_btn)

            del_btn = QPushButton("Delete")
            del_btn.setObjectName("sw_danger_btn")
            del_btn.clicked.connect(lambda _c=False, fid=f.id, nm=f.name: self._delete_formula(fid, nm))
            hdr.addWidget(del_btn)
            cl.addLayout(hdr)

            # Rendered mathematical equation display
            eq_lbl = QLabel()
            eq_lbl.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            eq_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            pm = render_formula_pixmap(f.expression, color=eq_color, dpi=155, max_width=640)
            if pm is not None:
                eq_lbl.setPixmap(pm)
            else:
                eq_lbl.setText(f.expression)
                eq_lbl.setStyleSheet("font-family: Consolas, monospace; font-size: 14px; font-weight: 700;")
            cl.addWidget(eq_lbl)

            if f.variables_desc:
                var_lbl = QLabel(f"Variables: {f.variables_desc}")
                var_lbl.setObjectName("sw_hint")
                var_lbl.setWordWrap(True)
                cl.addWidget(var_lbl)
            if f.description:
                desc_lbl = QLabel(f.description)
                desc_lbl.setObjectName("sw_hint")
                desc_lbl.setWordWrap(True)
                cl.addWidget(desc_lbl)

            self._cards_layout.addWidget(card)
        self._cards_layout.addStretch()

    def _add_formula(self) -> None:
        if self._subject_id is None:
            return
        dlg = _FormulaDialog(self._repo, self._subject_id, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._repo.save_study_formula(dlg.build_formula())
            self.reload_formulas()
            self.data_updated.emit()

    def _edit_formula(self, formula: StudyFormula) -> None:
        if self._subject_id is None:
            return
        dlg = _FormulaDialog(self._repo, self._subject_id, formula=formula, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._repo.save_study_formula(dlg.build_formula())
            self.reload_formulas()
            self.data_updated.emit()

    def _toggle_fav(self, formula_id: int, val: bool) -> None:
        self._repo.toggle_formula_favourite(formula_id, val)
        self.reload_formulas()

    def _delete_formula(self, formula_id: int, name: str) -> None:
        ans = QMessageBox.question(
            self,
            "Delete Formula?",
            f"Delete '{name}' from Formula Library?",
            QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
            QMessageBox.StandardButton.Cancel,
        )
        if ans == QMessageBox.StandardButton.Yes:
            self._repo.delete_study_formula(formula_id)
            self.reload_formulas()
            self.data_updated.emit()
