"""Local file storage manager for uploaded PDFs, attachments, code files, and rough exports."""
from __future__ import annotations

import re
import shutil
import uuid
from pathlib import Path
from typing import Tuple


_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def sanitize_filename(name: str, fallback: str = "file") -> str:
    """Return a filesystem-safe filename preserving extension when present."""
    raw = Path(name).name.strip()
    if not raw:
        return fallback
    cleaned = _SAFE_FILENAME_RE.sub("_", raw).strip("._")
    if not cleaned:
        return fallback
    return cleaned[:120]


class StudyStorageManager:
    """Manages persistent study workspace binary/text artifacts alongside SQLite storage."""

    def __init__(self, db_path: Path) -> None:
        self._base_dir = Path(db_path).resolve().parent / "study_workspace_files"
        self._base_dir.mkdir(parents=True, exist_ok=True)

    @property
    def base_dir(self) -> Path:
        return self._base_dir

    def _safe_target(self, rel_path: str) -> Path:
        candidate = (self._base_dir / rel_path).resolve()
        if not candidate.is_relative_to(self._base_dir.resolve()):
            raise ValueError(f"Unsafe storage path outside workspace: {rel_path}")
        return candidate

    def resolve(self, rel_path: str) -> Path:
        """Resolve a stored relative path into an absolute Path inside study_workspace_files."""
        if not rel_path:
            raise ValueError("Stored relative path cannot be empty.")
        return self._safe_target(rel_path)

    def import_pdf(self, source_path: Path, subject_id: int) -> Tuple[str, str, int]:
        """Copy an original PDF into local managed storage without altering the source."""
        src = Path(source_path)
        if not src.exists() or not src.is_file():
            raise FileNotFoundError(f"PDF file not found: {source_path}")
        if src.suffix.lower() != ".pdf":
            raise ValueError("Only PDF files (.pdf) are supported in the PDF Reader.")

        original_name = src.name
        safe_name = sanitize_filename(original_name, "document.pdf")
        if not safe_name.lower().endswith(".pdf"):
            safe_name += ".pdf"

        rel_dir = Path("pdfs") / f"subject_{int(subject_id)}"
        target_dir = self._safe_target(str(rel_dir))
        target_dir.mkdir(parents=True, exist_ok=True)

        unique_name = f"{uuid.uuid4().hex[:10]}_{safe_name}"
        rel_path = (rel_dir / unique_name).as_posix()
        dest = self._safe_target(rel_path)
        shutil.copy2(src, dest)
        return rel_path, original_name, dest.stat().st_size

    def import_attachment(self, source_path: Path, question_id: int) -> Tuple[str, str]:
        """Copy an attachment file for a study question into managed storage."""
        src = Path(source_path)
        if not src.exists() or not src.is_file():
            raise FileNotFoundError(f"Attachment not found: {source_path}")

        original_name = src.name
        safe_name = sanitize_filename(original_name, "attachment.bin")
        rel_dir = Path("attachments") / f"question_{int(question_id)}"
        target_dir = self._safe_target(str(rel_dir))
        target_dir.mkdir(parents=True, exist_ok=True)

        unique_name = f"{uuid.uuid4().hex[:10]}_{safe_name}"
        rel_path = (rel_dir / unique_name).as_posix()
        dest = self._safe_target(rel_path)
        shutil.copy2(src, dest)
        return rel_path, original_name

    def import_library_file(self, source_path: Path) -> Tuple[str, str, int]:
        """Copy any file into the personal Library store; the original is left untouched."""
        src = Path(source_path)
        if not src.exists() or not src.is_file():
            raise FileNotFoundError(f"File not found: {source_path}")
        original_name = src.name
        safe_name = sanitize_filename(original_name, "file.bin")
        rel_dir = Path("library")
        self._safe_target(str(rel_dir)).mkdir(parents=True, exist_ok=True)
        rel_path = (rel_dir / f"{uuid.uuid4().hex[:10]}_{safe_name}").as_posix()
        dest = self._safe_target(rel_path)
        shutil.copy2(src, dest)
        return rel_path, original_name, dest.stat().st_size

    def delete_stored_file(self, rel_path: str) -> bool:
        """Delete a stored artifact if it exists inside managed workspace storage."""
        if not rel_path:
            return False
        try:
            target = self._safe_target(rel_path)
            if target.exists() and target.is_file():
                target.unlink()
                return True
        except Exception:
            return False
        return False

    def delete_subject_directory(self, subject_id: int) -> None:
        """Remove all managed PDFs for a deleted subject."""
        try:
            sub_dir = self._safe_target((Path("pdfs") / f"subject_{int(subject_id)}").as_posix())
            if sub_dir.exists() and sub_dir.is_dir():
                shutil.rmtree(sub_dir, ignore_errors=True)
        except Exception:
            pass
