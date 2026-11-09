"""Read the current human check for a SKU and field from the label store.

A check counts only while the photo it was made on is still the current photo
(its hash matches the images table). A changed photo therefore has no current
check, without any row being edited. Read-only: this module never writes.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any


class ManualCheckReader:
    def __init__(self, db_path: Path):
        self.db_path = db_path

    def current(self, sku: str, field: str) -> dict[str, Any] | None:
        if not self.db_path.exists():
            return None
        try:
            conn = sqlite3.connect(f"file:{self.db_path.as_posix()}?mode=ro", uri=True, timeout=5)
        except sqlite3.Error:
            return None
        try:
            row = conn.execute(
                "SELECT c.verdict, c.corrected_value, c.reviewer, c.decided_at, c.file_hash "
                "FROM manual_checks c "
                "JOIN images i ON i.filename = c.filename AND i.file_hash = c.file_hash "
                "AND i.status = 'current' "
                "WHERE c.sku = ? AND c.field = ? ORDER BY c.id DESC LIMIT 1",
                (sku, field),
            ).fetchone()
        except sqlite3.Error:
            return None  # no table yet, or unreadable: treated as no check
        finally:
            conn.close()
        if row is None:
            return None
        verdict, corrected, reviewer, decided_at, file_hash = row
        return {"verdict": verdict, "corrected_value": corrected, "reviewer": reviewer,
                "decided_at": decided_at, "file_hash": file_hash}
