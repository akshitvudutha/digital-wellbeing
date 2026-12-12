"""Extract searchable plain text from saved documents (docx, pptx, xlsx, pdf, text files).

Dependency-free for Office files: they are zip archives of XML, so we read the
text runs directly. PDFs use Qt's PDF module, which Notch already ships.
"""
from __future__ import annotations

import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

MAX_CHARS = 200_000

TEXT_EXTENSIONS = {
    "txt", "md", "markdown", "csv", "json", "yaml", "yml", "xml", "html", "htm",
    "py", "c", "cpp", "h", "java", "js", "ts", "rs", "go", "ipynb", "tex", "log", "ini", "toml",
}

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def _docx_text(path: Path) -> str:
    out: list[str] = []
    with zipfile.ZipFile(path) as z:
        names = ["word/document.xml"] + sorted(
            n for n in z.namelist() if re.match(r"word/(header|footer|footnotes)\d*\.xml$", n)
        )
        for name in names:
            if name not in z.namelist():
                continue
            root = ET.fromstring(z.read(name))
            for para in root.iter(f"{_W}p"):
                parts = []
                for node in para.iter():
                    if node.tag == f"{_W}t" and node.text:
                        parts.append(node.text)
                    elif node.tag == f"{_W}tab":
                        parts.append("\t")
                    elif node.tag == f"{_W}br":
                        parts.append("\n")
                line = "".join(parts).strip()
                if line:
                    out.append(line)
    return "\n".join(out)


def _pptx_text(path: Path) -> str:
    out: list[str] = []
    with zipfile.ZipFile(path) as z:
        slides = sorted(
            (n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)),
            key=lambda n: int(re.search(r"(\d+)", n.rsplit("/", 1)[-1]).group(1)),
        )
        for i, name in enumerate(slides, start=1):
            root = ET.fromstring(z.read(name))
            texts = [t.text for t in root.iter(f"{_A}t") if t.text and t.text.strip()]
            if texts:
                out.append(f"Slide {i}: " + " ".join(texts))
    return "\n".join(out)


def _xlsx_text(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        if "xl/sharedStrings.xml" not in z.namelist():
            return ""
        root = ET.fromstring(z.read("xl/sharedStrings.xml"))
        return "\n".join(
            "".join(t.text or "" for t in si.iter(f"{_S}t")).strip()
            for si in root.iter(f"{_S}si")
        ).strip()


def _pdf_text(path: Path) -> str:
    try:
        from PySide6.QtPdf import QPdfDocument
    except Exception:
        return ""
    doc = QPdfDocument()
    if doc.load(str(path)) != QPdfDocument.Error.None_:
        return ""
    parts = []
    total = 0
    for i in range(doc.pageCount()):
        t = doc.getAllText(i).text()
        parts.append(t)
        total += len(t)
        if total > MAX_CHARS:
            break
    doc.close()
    return "\n".join(parts)


def extract_text(path: str | Path) -> str:
    """Best-effort plain text for search and preview. Never raises."""
    p = Path(path)
    ext = p.suffix.lower().lstrip(".")
    try:
        if ext == "docx":
            text = _docx_text(p)
        elif ext == "pptx":
            text = _pptx_text(p)
        elif ext == "xlsx":
            text = _xlsx_text(p)
        elif ext == "pdf":
            text = _pdf_text(p)
        elif ext in TEXT_EXTENSIONS:
            text = p.read_text(encoding="utf-8", errors="replace")
        else:
            return ""
    except Exception:
        return ""
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text[:MAX_CHARS].strip()
