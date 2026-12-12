"""Personal Library: collections, file import with text extraction, search, edits and delete."""
import zipfile
from pathlib import Path

from database.models import LibraryCollection, LibraryItem
from database.repository import Repository


def _docx(path: Path, *paragraphs: str) -> Path:
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(
            "word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body>{body}</w:body></w:document>",
        )
    return path


def _pptx(path: Path, text: str) -> Path:
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(
            "ppt/slides/slide1.xml",
            '<p:sld xmlns:p="x" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            f"<a:t>{text}</a:t></p:sld>",
        )
    return path


def test_text_extraction_for_office_pdf_and_text(tmp_path: Path, make_text_pdf):
    from utils.document_text import extract_text

    assert extract_text(_docx(tmp_path / "a.docx", "GSoC proposal", "Mentor: Alice")) == "GSoC proposal\nMentor: Alice"
    assert "OpenCV" in extract_text(_pptx(tmp_path / "b.pptx", "OpenCV timeline"))
    assert "Integrate" in extract_text(make_text_pdf(tmp_path / "c.pdf", "Integrate x dx"))
    (tmp_path / "d.md").write_text("# Notes\nhello", encoding="utf-8")
    assert "hello" in extract_text(tmp_path / "d.md")
    (tmp_path / "e.bin").write_bytes(b"\x00\x01")
    assert extract_text(tmp_path / "e.bin") == ""
    (tmp_path / "broken.docx").write_bytes(b"not a zip")
    assert extract_text(tmp_path / "broken.docx") == ""


def test_library_repository_roundtrip(tmp_path: Path):
    Repository.set_db_path_override(tmp_path / "lib.db")
    repo = Repository()
    try:
        cid = repo.save_library_collection(LibraryCollection(name="GSoC"))
        src = _docx(tmp_path / "GSoC Proposal.docx", "Proposal for OpenCV")
        item = repo.add_library_file(src, collection_id=cid, tags="gsoc, #Proposal, GSoC")
        assert item.title == "GSoC Proposal" and item.tags == "gsoc, Proposal"
        stored = repo.study_storage.resolve(item.stored_rel_path)
        assert stored.exists() and src.exists()  # original untouched, copy stored

        link_id = repo.save_library_item(LibraryItem(title="GSoC timeline", kind="link", url="https://summerofcode.withgoogle.com"))
        assert [i.title for i in repo.get_library_items(search="opencv")] == ["GSoC Proposal"]  # found by content
        assert {i.id for i in repo.get_library_items(search="gsoc")} == {item.id, link_id}
        assert repo.get_library_collections()[0].item_count == 1

        repo.delete_library_collection(cid)
        assert repo.get_library_item(item.id).collection_id is None  # item kept
        assert repo.delete_library_item(item.id) and not stored.exists()
    finally:
        repo.close()
        Repository.set_db_path_override(None)


def test_library_page_add_edit_search_and_delete(qapp, tmp_path: Path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    from ui.pages.library_page import LibraryPage

    Repository.set_db_path_override(tmp_path / "libui.db")
    repo = Repository()
    try:
        cid = repo.save_library_collection(LibraryCollection(name="GSoC"))
        page = LibraryPage(repo=repo)
        page._nav = cid
        page.refresh()
        ids = page.add_files([_docx(tmp_path / "Offer Letter.docx", "Stipend details")])
        assert len(ids) == 1 and repo.get_library_item(ids[0]).collection_id == cid
        assert page._list.count() == 1

        page._d_tags.setText("gsoc, offer")
        page._d_tags.textEdited.emit("gsoc, offer")
        page._d_pin.setChecked(True)
        page._flush()
        saved = repo.get_library_item(ids[0])
        assert saved.tags == "gsoc, offer" and saved.is_pinned and saved.collection_id == cid

        page._search.setText("stipend")
        page.reload_items()
        assert page._list.count() == 1
        page._search.setText("nothing-like-this")
        page.reload_items()
        assert page._list.count() == 0 and page._items_stack.currentIndex() == 1

        page._search.clear()
        page.reload_items()
        monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
        page._delete_current()
        assert repo.get_library_items() == []
    finally:
        repo.close()
        Repository.set_db_path_override(None)
