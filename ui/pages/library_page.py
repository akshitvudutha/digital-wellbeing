"""Library: keep important documents, links and notes in collections — searchable by content."""
from __future__ import annotations

import html
import re
import shutil
from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import QProcess, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QTextBrowser,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from database.models import LibraryCollection, LibraryItem
from database.repository import Repository
from ui.icons import get_icon
from ui.pages.study_workspace._style import apply_study_workspace_theme
from ui.theme import ThemeManager, parse_css_color

_ROLE = Qt.ItemDataRole.UserRole + 1
_IMAGE_EXT = {"png", "jpg", "jpeg", "gif", "bmp", "webp"}

# type badge text + colour
_TYPE_STYLE = {
    "pdf": ("PDF", "#EF4444"),
    "docx": ("DOC", "#3B82F6"), "doc": ("DOC", "#3B82F6"), "odt": ("DOC", "#3B82F6"),
    "pptx": ("PPT", "#F97316"), "ppt": ("PPT", "#F97316"),
    "xlsx": ("XLS", "#10B981"), "xls": ("XLS", "#10B981"), "csv": ("CSV", "#10B981"),
    "png": ("IMG", "#A855F7"), "jpg": ("IMG", "#A855F7"), "jpeg": ("IMG", "#A855F7"), "webp": ("IMG", "#A855F7"),
    "zip": ("ZIP", "#64748B"), "txt": ("TXT", "#94A3B8"), "md": ("MD", "#94A3B8"),
    "link": ("URL", "#6366F1"), "note": ("NOTE", "#F59E0B"),
}
_COLLECTION_COLORS = ["#10B981", "#3B82F6", "#F59E0B", "#EF4444", "#A855F7", "#06B6D4", "#EC4899"]

NAV_ALL, NAV_PINNED, NAV_UNSORTED = "all", "pinned", "unsorted"


def _fmt_size(n: int) -> str:
    if n >= 1024 * 1024:
        return f"{n / (1024 * 1024):.1f} MB"
    if n >= 1024:
        return f"{max(1, n // 1024)} KB"
    return f"{n} B" if n else ""


def _type_of(item: LibraryItem) -> tuple[str, str]:
    if item.kind in ("link", "note"):
        return _TYPE_STYLE[item.kind]
    ext = item.extension
    return _TYPE_STYLE.get(ext, ((ext[:4] or "FILE").upper(), "#64748B"))


class _ItemDelegate(QStyledItemDelegate):
    ROW_H = 60

    def sizeHint(self, option, index) -> QSize:
        return QSize(option.rect.width(), self.ROW_H)

    def paint(self, painter: QPainter, option, index) -> None:
        meta = index.data(_ROLE) or {}
        tm = ThemeManager.instance()
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(option.rect).adjusted(2, 2, -2, -2)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        if selected or hover:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(parse_css_color(tm.color("accent_primary_bg" if selected else "surface_hover")))
            painter.drawRoundedRect(r, 10, 10)

        # File-type badge
        label, color = meta.get("badge", ("FILE", "#64748B"))
        badge = QRectF(r.left() + 10, r.center().y() - 18, 36, 36)
        bg = QColor(color)
        bg.setAlpha(38)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(bg)
        painter.drawRoundedRect(badge, 9, 9)
        f = QFont(option.font)
        f.setBold(True)
        f.setPointSizeF(max(6.5, option.font.pointSizeF() - 2.5))
        painter.setFont(f)
        painter.setPen(QColor(color))
        painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, label)

        x = badge.right() + 12
        right = r.right() - 10
        if meta.get("pinned"):
            painter.setPen(parse_css_color(tm.color("warning_text")))
            painter.drawText(QRectF(right - 14, r.top() + 10, 14, 16), Qt.AlignmentFlag.AlignCenter, "★")
            right -= 18
        ft = QFont(option.font)
        ft.setWeight(QFont.Weight.DemiBold)
        painter.setFont(ft)
        painter.setPen(parse_css_color(tm.color("text_main")))
        title = painter.fontMetrics().elidedText(meta.get("title", ""), Qt.TextElideMode.ElideRight, int(right - x))
        painter.drawText(QRectF(x, r.top() + 10, right - x, 18), Qt.AlignmentFlag.AlignVCenter, title)
        fs = QFont(option.font)
        fs.setPointSizeF(max(7.0, option.font.pointSizeF() - 1.0))
        painter.setFont(fs)
        painter.setPen(parse_css_color(tm.color("text_muted", "#64748B")))
        sub = painter.fontMetrics().elidedText(meta.get("sub", ""), Qt.TextElideMode.ElideRight, int(r.right() - 10 - x))
        painter.drawText(QRectF(x, r.top() + 31, r.right() - 10 - x, 16), Qt.AlignmentFlag.AlignVCenter, sub)
        painter.restore()


class _LinkNoteDialog(QDialog):
    def __init__(self, kind: str, collections: List[LibraryCollection], default_collection: Optional[int], parent=None):
        super().__init__(parent)
        self.setObjectName("study_workspace_root")
        apply_study_workspace_theme(self)
        self.setWindowTitle("Save a link" if kind == "link" else "New note")
        self.resize(520, 360 if kind == "note" else 240)
        lay = QVBoxLayout(self)
        lay.setSpacing(8)
        self.title = QLineEdit()
        self.title.setPlaceholderText("Title (e.g. GSoC 2027 timeline)")
        self.url = QLineEdit()
        self.url.setPlaceholderText("https://…")
        self.body = QPlainTextEdit()
        self.body.setPlaceholderText("Write anything you want to keep…")
        if kind == "link":
            lay.addWidget(QLabel("Link"))
            lay.addWidget(self.url)
        lay.addWidget(QLabel("Title"))
        lay.addWidget(self.title)
        if kind == "note":
            lay.addWidget(self.body, 1)
        self.collection = QComboBox()
        self.collection.addItem("No collection", None)
        for c in collections:
            self.collection.addItem(c.name, c.id)
        self.collection.setCurrentIndex(max(0, self.collection.findData(default_collection)))
        lay.addWidget(QLabel("Collection"))
        lay.addWidget(self.collection)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)


class LibraryPage(QWidget):
    """Personal Library page."""

    data_changed = Signal()

    def __init__(self, repo: Optional[Repository] = None, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("study_workspace_root")
        self.setAcceptDrops(True)
        self._repo = repo or Repository()
        self._nav: object = NAV_ALL  # NAV_* or collection id
        self._kind: Optional[str] = None
        self._current: Optional[LibraryItem] = None
        self._loading = False
        self._collections: List[LibraryCollection] = []

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(500)
        self._save_timer.timeout.connect(self._save_details)
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(220)
        self._search_timer.timeout.connect(self.reload_items)

        self._build_ui()
        apply_study_workspace_theme(self)
        ThemeManager.instance().theme_changed.connect(lambda _=None: (apply_study_workspace_theme(self), self.refresh()))
        self.refresh()

    # ─── UI ──────────────────────────────────────────────────────────────────

    def _icon_btn(self, icon: str, tip: str, slot) -> QToolButton:
        b = QToolButton()
        b.setObjectName("sw_icon_btn")
        b.setIcon(get_icon(icon, "text_sub", 17))
        b.setIconSize(QSize(17, 17))
        b.setToolTip(tip)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.clicked.connect(lambda _c=False: slot())
        return b

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 18)
        root.setSpacing(14)

        head = QHBoxLayout()
        head.setSpacing(10)
        tcol = QVBoxLayout()
        tcol.setSpacing(2)
        title = QLabel("Library")
        title.setObjectName("sw_title")
        tcol.addWidget(title)
        sub = QLabel("Keep important documents, links and notes in one place. Search finds words inside your files.")
        sub.setObjectName("sw_subtitle")
        sub.setWordWrap(True)
        tcol.addWidget(sub)
        head.addLayout(tcol, 1)

        self._search = QLineEdit()
        self._search.setObjectName("sw_search")
        self._search.setPlaceholderText("Search titles, tags and text inside files…")
        self._search.setClearButtonEnabled(True)
        self._search.addAction(get_icon("search", "text_sub", 16), QLineEdit.ActionPosition.LeadingPosition)
        self._search.setMinimumWidth(240)
        self._search.setMaximumWidth(380)
        self._search.textChanged.connect(lambda _t: self._search_timer.start())
        head.addWidget(self._search)

        add_btn = QPushButton("Add files")
        add_btn.setObjectName("sw_primary_btn")
        add_btn.setIcon(get_icon("upload", "#FFFFFF", 15))
        add_btn.clicked.connect(self._prompt_add_files)
        head.addWidget(add_btn)
        link_btn = QPushButton("Link")
        link_btn.setObjectName("sw_secondary_btn")
        link_btn.setIcon(get_icon("globe", "text_main", 14))
        link_btn.clicked.connect(lambda: self._add_link_or_note("link"))
        head.addWidget(link_btn)
        note_btn = QPushButton("Note")
        note_btn.setObjectName("sw_secondary_btn")
        note_btn.setIcon(get_icon("note", "text_main", 14))
        note_btn.clicked.connect(lambda: self._add_link_or_note("note"))
        head.addWidget(note_btn)
        root.addLayout(head)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        split.setHandleWidth(10)

        # ── Left: navigation ───────────────────────────────────────────────
        nav = QFrame()
        nav.setObjectName("sw_inner_card")
        nl = QVBoxLayout(nav)
        nl.setContentsMargins(8, 10, 8, 10)
        nl.setSpacing(6)
        self._nav_list = QListWidget()
        self._nav_list.setObjectName("lib_nav")
        self._nav_list.currentItemChanged.connect(self._on_nav_changed)
        self._nav_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._nav_list.customContextMenuRequested.connect(self._nav_menu)
        nl.addWidget(self._nav_list, 1)
        new_col = QPushButton("New collection")
        new_col.setObjectName("sw_secondary_btn")
        new_col.setIcon(get_icon("plus", "text_main", 14))
        new_col.clicked.connect(self._new_collection)
        nl.addWidget(new_col)
        nav.setMinimumWidth(170)
        split.addWidget(nav)

        # ── Middle: items ──────────────────────────────────────────────────
        mid = QFrame()
        mid.setObjectName("sw_inner_card")
        ml = QVBoxLayout(mid)
        ml.setContentsMargins(10, 10, 10, 10)
        ml.setSpacing(8)
        kinds = QHBoxLayout()
        kinds.setSpacing(6)
        self._kind_group = QButtonGroup(self)
        for i, (label, key) in enumerate([("All", None), ("Files", "file"), ("Links", "link"), ("Notes", "note")]):
            b = QPushButton(label)
            b.setObjectName("sw_subnav_btn")
            b.setCheckable(True)
            b.setChecked(i == 0)
            b.clicked.connect(lambda _c=False, k=key: self._set_kind(k))
            self._kind_group.addButton(b)
            kinds.addWidget(b)
        kinds.addStretch()
        self._count_lbl = QLabel("")
        self._count_lbl.setObjectName("sw_hint")
        kinds.addWidget(self._count_lbl)
        ml.addLayout(kinds)

        self._items_stack = QStackedWidget()
        self._list = QListWidget()
        self._list.setObjectName("sw_question_list")
        self._list.setItemDelegate(_ItemDelegate(self._list))
        self._list.setMouseTracking(True)
        self._list.setUniformItemSizes(True)
        self._list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self._list.currentItemChanged.connect(self._on_item_selected)
        self._list.itemDoubleClicked.connect(lambda _i: self.open_current())
        self._items_stack.addWidget(self._list)

        self._empty = QFrame()
        self._empty.setObjectName("sw_empty_state")
        el = QVBoxLayout(self._empty)
        el.setContentsMargins(24, 30, 24, 30)
        el.setSpacing(10)
        el.addStretch()
        ei = QLabel()
        ei.setPixmap(get_icon("archive", "text_sub", 44).pixmap(44, 44))
        ei.setAlignment(Qt.AlignmentFlag.AlignCenter)
        el.addWidget(ei)
        self._empty_title = QLabel("Drop your files here")
        self._empty_title.setObjectName("sw_section_title")
        self._empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        el.addWidget(self._empty_title)
        self._empty_hint = QLabel(
            "Proposals, offer letters, certificates, slides, important links. Notch keeps a safe copy, "
            "so it stays here even if the original moves."
        )
        self._empty_hint.setObjectName("sw_hint")
        self._empty_hint.setWordWrap(True)
        self._empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        el.addWidget(self._empty_hint)
        eb = QPushButton("Add files")
        eb.setObjectName("sw_primary_btn")
        eb.clicked.connect(self._prompt_add_files)
        el.addWidget(eb, 0, Qt.AlignmentFlag.AlignHCenter)
        el.addStretch()
        self._items_stack.addWidget(self._empty)
        ml.addWidget(self._items_stack, 1)
        mid.setMinimumWidth(260)
        split.addWidget(mid)

        # ── Right: details ─────────────────────────────────────────────────
        det = QFrame()
        det.setObjectName("sw_inner_card")
        dl = QVBoxLayout(det)
        dl.setContentsMargins(14, 12, 14, 12)
        dl.setSpacing(7)
        self._d_title = QLineEdit()
        self._d_title.setObjectName("lib_title_edit")
        self._d_title.textEdited.connect(lambda _t: self._save_timer.start())
        dl.addWidget(self._d_title)
        self._d_meta = QLabel("")
        self._d_meta.setObjectName("sw_hint")
        self._d_meta.setWordWrap(True)
        dl.addWidget(self._d_meta)

        row = QHBoxLayout()
        row.setSpacing(6)
        self._d_collection = QComboBox()
        self._d_collection.currentIndexChanged.connect(lambda _i: self._save_timer.start() if not self._loading else None)
        row.addWidget(self._d_collection, 1)
        self._d_pin = QToolButton()
        self._d_pin.setObjectName("sw_icon_btn")
        self._d_pin.setCheckable(True)
        self._d_pin.setIcon(get_icon("star", "warning_text", 17))
        self._d_pin.setToolTip("Pin to the top")
        self._d_pin.toggled.connect(lambda _c: self._save_timer.start() if not self._loading else None)
        row.addWidget(self._d_pin)
        dl.addLayout(row)

        self._d_tags = QLineEdit()
        self._d_tags.setPlaceholderText("Tags, comma separated (gsoc, proposal, 2027)")
        self._d_tags.textEdited.connect(lambda _t: self._save_timer.start())
        dl.addWidget(self._d_tags)
        self._d_url = QLineEdit()
        self._d_url.setPlaceholderText("https://…")
        self._d_url.textEdited.connect(lambda _t: self._save_timer.start())
        dl.addWidget(self._d_url)

        lbl = QLabel("NOTES")
        lbl.setObjectName("sw_label")
        dl.addWidget(lbl)
        self._d_note = QPlainTextEdit()
        self._d_note.setPlaceholderText("Why this matters, deadlines, what to do next…")
        self._d_note.setMaximumHeight(110)
        self._d_note.textChanged.connect(lambda: self._save_timer.start() if not self._loading else None)
        dl.addWidget(self._d_note)

        self._preview_lbl = QLabel("PREVIEW")
        self._preview_lbl.setObjectName("sw_label")
        dl.addWidget(self._preview_lbl)
        self._preview = QTextBrowser()
        self._preview.setObjectName("sw_statement")
        self._preview.setOpenExternalLinks(True)
        dl.addWidget(self._preview, 1)
        self._image = QLabel()
        self._image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._image.setVisible(False)
        dl.addWidget(self._image, 1)

        acts = QHBoxLayout()
        acts.setSpacing(6)
        self._open_btn = QPushButton("Open")
        self._open_btn.setObjectName("sw_primary_btn")
        self._open_btn.setIcon(get_icon("external", "#FFFFFF", 14))
        self._open_btn.clicked.connect(self.open_current)
        acts.addWidget(self._open_btn)
        self._folder_btn = self._icon_btn("folder", "Show the file in Explorer", self._show_in_folder)
        acts.addWidget(self._folder_btn)
        self._save_copy_btn = self._icon_btn("download", "Save a copy somewhere else", self._save_copy)
        acts.addWidget(self._save_copy_btn)
        self._copy_btn = self._icon_btn("copy", "Copy link / text", self._copy_current)
        acts.addWidget(self._copy_btn)
        acts.addStretch()
        self._del_btn = self._icon_btn("trash", "Delete from Library", self._delete_current)
        acts.addWidget(self._del_btn)
        dl.addLayout(acts)
        det.setMinimumWidth(280)
        self._details = det
        split.addWidget(det)

        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 2)
        split.setStretchFactor(2, 2)
        split.setSizes([200, 420, 380])
        root.addWidget(split, 1)
        self._show_details(None)

    # ─── Navigation ─────────────────────────────────────────────────────────

    def refresh(self) -> None:
        self._reload_nav()
        self.reload_items()

    def _reload_nav(self) -> None:
        counts = self._repo.get_library_counts()
        cols = self._repo.get_library_collections()
        self._collections = cols
        keep = self._nav
        self._nav_list.blockSignals(True)
        self._nav_list.clear()

        def add(text: str, key, icon: str, color: str = "text_sub") -> None:
            it = QListWidgetItem(get_icon(icon, color, 16), text)
            it.setData(Qt.ItemDataRole.UserRole, key)
            self._nav_list.addItem(it)

        add(f"All items  ·  {counts['total']}", NAV_ALL, "apps")
        add(f"Pinned  ·  {counts['pinned']}", NAV_PINNED, "star", "warning_text")
        add(f"Unsorted  ·  {counts['loose']}", NAV_UNSORTED, "archive")
        hdr = QListWidgetItem("COLLECTIONS")
        hdr.setFlags(Qt.ItemFlag.NoItemFlags)
        f = hdr.font()
        f.setPointSizeF(max(7.0, f.pointSizeF() - 1.5))
        f.setBold(True)
        hdr.setFont(f)
        hdr.setForeground(parse_css_color(ThemeManager.instance().color("text_muted", "#64748B")))
        self._nav_list.addItem(hdr)
        for c in cols:
            pm = QPixmap(12, 12)
            pm.fill(Qt.GlobalColor.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(c.color))
            p.drawRoundedRect(1, 1, 10, 10, 3, 3)
            p.end()
            it = QListWidgetItem(f"{c.name}  ·  {c.item_count}")
            it.setIcon(pm)
            it.setData(Qt.ItemDataRole.UserRole, c.id)
            self._nav_list.addItem(it)
        row = 0
        for i in range(self._nav_list.count()):
            if self._nav_list.item(i).data(Qt.ItemDataRole.UserRole) == keep:
                row = i
        self._nav_list.setCurrentRow(row)
        self._nav = self._nav_list.item(row).data(Qt.ItemDataRole.UserRole)
        self._nav_list.blockSignals(False)

        self._d_collection.blockSignals(True)
        self._d_collection.clear()
        self._d_collection.addItem("No collection", None)
        for c in cols:
            self._d_collection.addItem(c.name, c.id)
        if self._current is not None:
            self._d_collection.setCurrentIndex(max(0, self._d_collection.findData(self._current.collection_id)))
        self._d_collection.blockSignals(False)

    def _on_nav_changed(self, item: Optional[QListWidgetItem], _prev) -> None:
        if item is None:
            return
        key = item.data(Qt.ItemDataRole.UserRole)
        if key is None:
            return
        self._flush()
        self._nav = key
        self.reload_items()

    def _set_kind(self, kind: Optional[str]) -> None:
        self._flush()
        self._kind = kind
        self.reload_items()

    def _nav_menu(self, pos) -> None:
        item = self._nav_list.itemAt(pos)
        if item is None:
            return
        cid = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(cid, int):
            return
        col = next((c for c in self._collections if c.id == cid), None)
        if col is None:
            return
        menu = QMenu(self)
        menu.addAction("Rename…", lambda: self._rename_collection(col))
        menu.addAction("Delete collection (keep items)", lambda: self._delete_collection(col))
        menu.exec(self._nav_list.mapToGlobal(pos))

    def _new_collection(self) -> Optional[int]:
        name, ok = QInputDialog.getText(self, "New collection", "Name (e.g. GSoC, Internships, College):")
        if not ok or not name.strip():
            return None
        color = _COLLECTION_COLORS[len(self._repo.get_library_collections()) % len(_COLLECTION_COLORS)]
        try:
            cid = self._repo.save_library_collection(LibraryCollection(name=name.strip(), color=color))
        except Exception:
            QMessageBox.information(self, "Collection exists", f"You already have a collection called '{name.strip()}'.")
            return None
        self._nav = cid
        self.refresh()
        return cid

    def _rename_collection(self, col: LibraryCollection) -> None:
        name, ok = QInputDialog.getText(self, "Rename collection", "Name:", text=col.name)
        if ok and name.strip():
            col.name = name.strip()
            try:
                self._repo.save_library_collection(col)
            except Exception:
                QMessageBox.information(self, "Name taken", "Another collection already uses that name.")
            self.refresh()

    def _delete_collection(self, col: LibraryCollection) -> None:
        ans = QMessageBox.question(
            self, "Delete collection?",
            f"Delete the collection '{col.name}'? Its {col.item_count} item(s) stay in your Library under Unsorted.",
            QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
            QMessageBox.StandardButton.Cancel,
        )
        if ans == QMessageBox.StandardButton.Yes:
            self._repo.delete_library_collection(int(col.id))
            self._nav = NAV_ALL
            self.refresh()

    # ─── Items ──────────────────────────────────────────────────────────────

    def _query(self) -> List[LibraryItem]:
        nav = self._nav
        items = self._repo.get_library_items(
            collection_id=nav if isinstance(nav, int) else None,
            search=self._search.text(),
            pinned_only=nav == NAV_PINNED,
            kind=self._kind,
        )
        if nav == NAV_UNSORTED:
            items = [i for i in items if i.collection_id is None]
        return items

    def reload_items(self, select_id: Optional[int] = None) -> None:
        items = self._query()
        names = {c.id: c.name for c in getattr(self, "_collections", [])}
        target = select_id or (self._current.id if self._current else None)
        self._list.blockSignals(True)
        self._list.clear()
        row = 0 if items else -1
        for i, it in enumerate(items):
            bits = []
            if it.collection_id in names:
                bits.append(names[it.collection_id])
            if it.kind == "file":
                bits.append(it.extension.upper() or "File")
                if it.file_size_bytes:
                    bits.append(_fmt_size(it.file_size_bytes))
            elif it.kind == "link":
                bits.append(re.sub(r"^https?://(www\.)?", "", it.url)[:60])
            else:
                bits.append((it.note or "").replace("\n", " ")[:60])
            if it.tags:
                bits.append("#" + "  #".join(t.strip() for t in it.tags.split(",")))
            if it.updated_at:
                bits.append(it.updated_at.strftime("%d %b"))
            li = QListWidgetItem(it.title)
            li.setData(Qt.ItemDataRole.UserRole, it.id)
            li.setData(_ROLE, {"title": it.title, "sub": "  ·  ".join(bits), "badge": _type_of(it), "pinned": it.is_pinned})
            self._list.addItem(li)
            if target is not None and it.id == target:
                row = i
        self._list.blockSignals(False)
        searching = bool(self._search.text().strip())
        self._count_lbl.setText(f"{len(items)} item{'s' if len(items) != 1 else ''}")
        if items:
            self._items_stack.setCurrentIndex(0)
            self._list.setCurrentRow(row)
            self._show_details(self._repo.get_library_item(int(self._list.item(row).data(Qt.ItemDataRole.UserRole))))
        else:
            self._items_stack.setCurrentIndex(1)
            self._empty_title.setText("Nothing matches your search" if searching else "Drop your files here")
            self._show_details(None)

    def _on_item_selected(self, item: Optional[QListWidgetItem], _prev) -> None:
        if item is None:
            return
        self._flush()
        self._show_details(self._repo.get_library_item(int(item.data(Qt.ItemDataRole.UserRole))))

    def _show_details(self, item: Optional[LibraryItem]) -> None:
        self._loading = True
        self._current = item
        has = item is not None
        self._details.setEnabled(has)
        if not has:
            self._d_title.clear()
            self._d_meta.setText("Select an item to see its details.")
            self._d_tags.clear()
            self._d_url.setVisible(False)
            self._d_note.clear()
            self._preview.clear()
            self._image.setVisible(False)
            self._loading = False
            return
        self._d_title.setText(item.title)
        meta = []
        if item.kind == "file":
            meta.append(item.original_filename)
            if item.file_size_bytes:
                meta.append(_fmt_size(item.file_size_bytes))
        if item.created_at:
            meta.append("Added " + item.created_at.strftime("%d %b %Y"))
        if item.last_opened_at:
            meta.append("Opened " + item.last_opened_at.strftime("%d %b"))
        self._d_meta.setText("  ·  ".join(meta))
        self._d_collection.setCurrentIndex(max(0, self._d_collection.findData(item.collection_id)))
        self._d_pin.setChecked(item.is_pinned)
        self._d_tags.setText(item.tags)
        self._d_url.setVisible(item.kind == "link")
        self._d_url.setText(item.url)
        self._d_note.setPlainText(item.note)
        self._folder_btn.setVisible(item.kind == "file")
        self._save_copy_btn.setVisible(item.kind == "file")
        self._open_btn.setVisible(item.kind != "note")
        is_note = item.kind == "note"
        self._d_note.setMaximumHeight(16777215 if is_note else 110)
        self._preview_lbl.setVisible(not is_note)
        self._render_preview(item)
        if is_note:
            self._preview.setVisible(False)
        self._loading = False

    def _render_preview(self, item: LibraryItem) -> None:
        self._image.setVisible(False)
        self._preview.setVisible(True)
        if item.kind == "file" and item.extension in _IMAGE_EXT:
            try:
                pm = QPixmap(str(self._repo.study_storage.resolve(item.stored_rel_path)))
                if not pm.isNull():
                    self._image.setPixmap(pm.scaled(QSize(320, 320), Qt.AspectRatioMode.KeepAspectRatio,
                                                    Qt.TransformationMode.SmoothTransformation))
                    self._image.setVisible(True)
                    self._preview.setVisible(False)
                    return
            except Exception:
                pass
        if item.kind == "link":
            u = html.escape(item.url)
            self._preview.setHtml(f"<p><a href='{u}'>{u}</a></p>")
            return
        text = item.extracted_text if item.kind == "file" else item.note
        if not text:
            self._preview.setHtml(
                "<p style='color:gray'>No text preview for this file type. Use <b>Open</b> to view it.</p>"
                if item.kind == "file" else ""
            )
            return
        body = html.escape(text[:20000])
        for word in sorted({w for w in self._search.text().split() if len(w) > 1}, key=len, reverse=True):
            body = re.sub(f"({re.escape(html.escape(word))})", r"<span style='background:#F59E0B55'>\1</span>",
                          body, flags=re.IGNORECASE)
        self._preview.setHtml(f"<div style='white-space:pre-wrap;line-height:145%'>{body}</div>")

    def _flush(self) -> None:
        if self._save_timer.isActive():
            self._save_timer.stop()
            self._save_details()

    def _save_details(self) -> None:
        it = self._current
        if it is None or self._loading:
            return
        it.title = self._d_title.text().strip() or it.title
        it.collection_id = self._d_collection.currentData()
        it.is_pinned = self._d_pin.isChecked()
        it.tags = self._d_tags.text()
        it.url = self._d_url.text()
        it.note = self._d_note.toPlainText()
        self._repo.save_library_item(it)
        # Refresh list labels/counts without losing the editor focus.
        row = self._list.currentRow()
        if row >= 0:
            li = self._list.item(row)
            meta = dict(li.data(_ROLE) or {})
            meta.update({"title": it.title, "pinned": it.is_pinned})
            li.setData(_ROLE, meta)
        self._reload_nav_counts_only()
        self.data_changed.emit()

    def _reload_nav_counts_only(self) -> None:
        cur = self._nav
        self._nav_list.blockSignals(True)
        self._reload_nav()
        self._nav = cur
        self._nav_list.blockSignals(False)

    # ─── Adding ─────────────────────────────────────────────────────────────

    def _default_collection(self) -> Optional[int]:
        return self._nav if isinstance(self._nav, int) else None

    def _prompt_add_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, "Add files to your Library")
        if files:
            self.add_files([Path(f) for f in files])

    def add_files(self, paths: List[Path]) -> List[int]:
        ids, failed = [], []
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            for p in paths:
                if not p.is_file():
                    continue
                try:
                    item = self._repo.add_library_file(p, collection_id=self._default_collection())
                    ids.append(int(item.id))
                except Exception:
                    failed.append(p.name)
        finally:
            QApplication.restoreOverrideCursor()
        if failed:
            QMessageBox.warning(self, "Some files were not added", "Could not add:\n" + "\n".join(failed))
        if ids:
            self._search.clear()
            self._reload_nav()
            self.reload_items(select_id=ids[-1])
            self.data_changed.emit()
        return ids

    def _add_link_or_note(self, kind: str) -> None:
        dlg = _LinkNoteDialog(kind, self._repo.get_library_collections(), self._default_collection(), self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        url = dlg.url.text().strip()
        if kind == "link":
            if not url:
                return
            if "://" not in url:
                url = "https://" + url
            if not url.lower().startswith(("http://", "https://")):
                QMessageBox.information(self, "Invalid link", "Links must start with http:// or https://")
                return
        title = dlg.title.text().strip() or (re.sub(r"^https?://(www\.)?", "", url)[:80] if kind == "link" else "Note")
        item = LibraryItem(title=title, kind=kind, url=url, note=dlg.body.toPlainText(),
                           collection_id=dlg.collection.currentData())
        iid = self._repo.save_library_item(item)
        self._search.clear()
        self._reload_nav()
        self.reload_items(select_id=iid)
        self.data_changed.emit()

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        paths = [Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.add_files(paths)
            event.acceptProposedAction()

    # ─── Actions ────────────────────────────────────────────────────────────

    def _file_path(self, item: LibraryItem) -> Optional[Path]:
        try:
            p = self._repo.study_storage.resolve(item.stored_rel_path)
            return p if p.exists() else None
        except Exception:
            return None

    def open_current(self) -> None:
        it = self._current
        if it is None:
            return
        self._flush()
        if it.kind == "link" and it.url:
            QDesktopServices.openUrl(QUrl(it.url))
        elif it.kind == "file":
            p = self._file_path(it)
            if p is None:
                QMessageBox.warning(self, "File missing", "The stored copy of this file could not be found.")
                return
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))
        self._repo.mark_library_item_opened(int(it.id))

    def _show_in_folder(self) -> None:
        if self._current is None:
            return
        p = self._file_path(self._current)
        if p is not None:
            QProcess.startDetached("explorer.exe", [f"/select,{p}"])

    def _save_copy(self) -> None:
        it = self._current
        if it is None or it.kind != "file":
            return
        p = self._file_path(it)
        if p is None:
            return
        dest, _ = QFileDialog.getSaveFileName(self, "Save a copy", it.original_filename)
        if dest:
            shutil.copy2(p, dest)

    def _copy_current(self) -> None:
        it = self._current
        if it is None:
            return
        text = it.url if it.kind == "link" else (it.note if it.kind == "note" else it.extracted_text)
        if text:
            QApplication.clipboard().setText(text)

    def _delete_current(self) -> None:
        it = self._current
        if it is None:
            return
        extra = " Notch's stored copy is removed; your original file elsewhere is not touched." if it.kind == "file" else ""
        ans = QMessageBox.question(
            self, "Delete from Library?", f"Delete '{it.title}' from your Library?{extra}",
            QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
            QMessageBox.StandardButton.Cancel,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        self._save_timer.stop()
        self._repo.delete_library_item(int(it.id))
        self._current = None
        self._reload_nav()
        self.reload_items()
        self.data_changed.emit()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.refresh()

    def hideEvent(self, event) -> None:
        self._flush()
        super().hideEvent(event)
