"""Data access for the personal Library (saved files, links and notes in collections)."""
from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from database.models import LibraryCollection, LibraryItem

_KINDS = {"file", "link", "note"}


def _dt(raw: Optional[str]) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(raw) if raw else None
    except (TypeError, ValueError):
        return None


def _clean_tags(tags: str) -> str:
    seen, out = set(), []
    for t in (tags or "").replace(";", ",").split(","):
        t = t.strip().lstrip("#")
        if t and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return ", ".join(out)


class LibraryRepositoryMixin:
    """Mixed into database.repository.Repository."""

    # ─── Collections ────────────────────────────────────────────────────────

    def get_library_collections(self) -> List[LibraryCollection]:
        with self._cursor() as cur:
            cur.execute(
                """
                SELECT c.*, (SELECT COUNT(*) FROM library_items i WHERE i.collection_id = c.id) AS n
                FROM library_collections c ORDER BY c.name COLLATE NOCASE
                """
            )
            return [
                LibraryCollection(
                    id=r["id"], name=r["name"], color=r["color"],
                    created_at=_dt(r["created_at"]), item_count=int(r["n"]),
                )
                for r in cur.fetchall()
            ]

    def save_library_collection(self, collection: LibraryCollection) -> int:
        name = (collection.name or "").strip()
        if not name:
            raise ValueError("Collection name cannot be empty.")
        with self._write_lock:
            with self._cursor() as cur:
                if collection.id is None:
                    cur.execute(
                        "INSERT INTO library_collections (name, color) VALUES (?, ?)",
                        (name, collection.color or "#10B981"),
                    )
                    collection.id = cur.lastrowid
                else:
                    cur.execute(
                        "UPDATE library_collections SET name=?, color=? WHERE id=?",
                        (name, collection.color or "#10B981", collection.id),
                    )
                return int(collection.id)

    def delete_library_collection(self, collection_id: int) -> bool:
        """Delete a collection; its items stay in the Library (uncategorised)."""
        with self._write_lock:
            with self._cursor() as cur:
                cur.execute("UPDATE library_items SET collection_id=NULL WHERE collection_id=?", (collection_id,))
                cur.execute("DELETE FROM library_collections WHERE id=?", (collection_id,))
                return cur.rowcount > 0

    # ─── Items ──────────────────────────────────────────────────────────────

    def add_library_file(
        self, source_path: Path, collection_id: Optional[int] = None, title: str = "", tags: str = ""
    ) -> LibraryItem:
        from utils.document_text import extract_text

        rel, original, size = self._study_storage.import_library_file(Path(source_path))
        text = extract_text(self._study_storage.resolve(rel))
        item = LibraryItem(
            title=title.strip() or Path(original).stem.replace("_", " "),
            kind="file",
            collection_id=collection_id,
            original_filename=original,
            stored_rel_path=rel,
            tags=tags,
            extracted_text=text,
            file_size_bytes=size,
        )
        self.save_library_item(item)
        return item

    def save_library_item(self, item: LibraryItem) -> int:
        if item.kind not in _KINDS:
            raise ValueError(f"Unknown library item kind: {item.kind}")
        title = (item.title or "").strip() or (item.url or "Untitled")
        tags = _clean_tags(item.tags)
        with self._write_lock:
            with self._cursor() as cur:
                if item.id is None:
                    cur.execute(
                        """
                        INSERT INTO library_items
                            (collection_id, kind, title, original_filename, stored_rel_path, url, note,
                             tags, extracted_text, file_size_bytes, is_pinned)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            item.collection_id, item.kind, title, item.original_filename,
                            item.stored_rel_path, item.url.strip(), item.note, tags,
                            item.extracted_text, int(item.file_size_bytes), int(item.is_pinned),
                        ),
                    )
                    item.id = cur.lastrowid
                else:
                    cur.execute(
                        """
                        UPDATE library_items
                        SET collection_id=?, title=?, url=?, note=?, tags=?, is_pinned=?,
                            updated_at=datetime('now', 'localtime')
                        WHERE id=?
                        """,
                        (item.collection_id, title, item.url.strip(), item.note, tags, int(item.is_pinned), item.id),
                    )
                item.title, item.tags = title, tags
                return int(item.id)

    def get_library_items(
        self,
        collection_id: Optional[int] = None,
        search: str = "",
        pinned_only: bool = False,
        kind: Optional[str] = None,
    ) -> List[LibraryItem]:
        where, params = [], []
        if collection_id is not None:
            where.append("collection_id=?")
            params.append(collection_id)
        if pinned_only:
            where.append("is_pinned=1")
        if kind in _KINDS:
            where.append("kind=?")
            params.append(kind)
        for word in (search or "").split():
            like = f"%{word}%"
            where.append(
                "(title LIKE ? OR tags LIKE ? OR note LIKE ? OR url LIKE ? "
                "OR original_filename LIKE ? OR extracted_text LIKE ?)"
            )
            params.extend([like] * 6)
        sql = "SELECT * FROM library_items"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY is_pinned DESC, updated_at DESC, id DESC"
        with self._cursor() as cur:
            cur.execute(sql, params)
            return [self._row_to_library_item(r) for r in cur.fetchall()]

    def get_library_item(self, item_id: int) -> Optional[LibraryItem]:
        with self._cursor() as cur:
            cur.execute("SELECT * FROM library_items WHERE id=?", (item_id,))
            row = cur.fetchone()
            return self._row_to_library_item(row) if row else None

    def mark_library_item_opened(self, item_id: int) -> None:
        with self._write_lock:
            with self._cursor() as cur:
                cur.execute(
                    "UPDATE library_items SET last_opened_at=datetime('now', 'localtime') WHERE id=?", (item_id,)
                )

    def delete_library_item(self, item_id: int) -> bool:
        item = self.get_library_item(item_id)
        if item is None:
            return False
        with self._write_lock:
            with self._cursor() as cur:
                cur.execute("DELETE FROM library_items WHERE id=?", (item_id,))
                deleted = cur.rowcount > 0
        if deleted and item.stored_rel_path:
            self._study_storage.delete_stored_file(item.stored_rel_path)
        return deleted

    def get_library_counts(self) -> dict:
        with self._cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) AS total, SUM(is_pinned) AS pinned, "
                "SUM(CASE WHEN collection_id IS NULL THEN 1 ELSE 0 END) AS loose FROM library_items"
            )
            r = cur.fetchone()
            return {"total": int(r["total"] or 0), "pinned": int(r["pinned"] or 0), "loose": int(r["loose"] or 0)}

    @staticmethod
    def _row_to_library_item(row: sqlite3.Row) -> LibraryItem:
        return LibraryItem(
            id=row["id"],
            collection_id=row["collection_id"],
            kind=row["kind"],
            title=row["title"],
            original_filename=row["original_filename"],
            stored_rel_path=row["stored_rel_path"],
            url=row["url"],
            note=row["note"],
            tags=row["tags"],
            extracted_text=row["extracted_text"],
            file_size_bytes=int(row["file_size_bytes"] or 0),
            is_pinned=bool(row["is_pinned"]),
            last_opened_at=_dt(row["last_opened_at"]),
            created_at=_dt(row["created_at"]),
            updated_at=_dt(row["updated_at"]),
        )
