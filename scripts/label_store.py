"""SQLite store for label scans (VLM and OCR). Durable state: it holds scan history and human review flags.

Location: db/product_labels.db at the repo root (git-ignored). Override with LABEL_DB in .env.
Do not keep it in outputs/, which the scripts rewrite.

Rules
- A scan is keyed by filename AND content hash (SHA-256 of the image bytes).
- A file whose hash changed gets a new scan. The old 'ok' scan becomes 'superseded'.
- A file with the same hash and an 'ok' scan is skipped, so its human 'verified' flag is kept.
- A file that is no longer on disk is marked 'missing' on the images table. Nothing is deleted.
- A failed read is stored as a row (status 'failed', error type only), so the next run retries it.
- Each write runs in one transaction, so a crash cannot leave a file with no current row.

Tables: images, vlm_scans, vlm_problems, ocr_scans.
"""

from __future__ import annotations

import json
import sqlite3
import os
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def default_db_path() -> Path:
    """db/product_labels.db at the repo root, or the LABEL_DB path from .env if set."""
    try:
        from dotenv import load_dotenv
        load_dotenv(REPO / ".env")  # so LABEL_DB works even when called before the script loads .env
    except ImportError:
        pass
    value = os.getenv("LABEL_DB", "")
    if value:
        path = Path(value).expanduser()
        return path if path.is_absolute() else REPO / path
    return REPO / "db" / "product_labels.db"


SCHEMA = """
CREATE TABLE IF NOT EXISTS images (
    filename   TEXT PRIMARY KEY,
    file_hash  TEXT NOT NULL,
    status     TEXT NOT NULL,            -- current | missing
    last_seen  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS vlm_scans (
    id                  INTEGER PRIMARY KEY,
    filename            TEXT NOT NULL,
    file_hash           TEXT NOT NULL,
    scanned_at          TEXT NOT NULL,
    model               TEXT,
    status              TEXT NOT NULL,   -- ok | failed | superseded
    error_type          TEXT,            -- exception class name only, never the message
    sku_vision          TEXT,            -- SKU as read from the label
    sku_check           TEXT,            -- ok | missing | not_in_filename (catalogue check comes later)
    product_name        TEXT,
    net_weight          TEXT,            -- as printed; unit conversion happens elsewhere
    ingredients         TEXT,
    allergens_contains  TEXT,
    allergens_may_contain TEXT,
    halal_status        TEXT,
    best_before         TEXT,
    batch               TEXT,
    storage             TEXT,
    verified            INTEGER NOT NULL DEFAULT 0,
    input_tokens        INTEGER,
    output_tokens       INTEGER,
    est_cost_usd        TEXT
);
CREATE TABLE IF NOT EXISTS vlm_problems (
    scan_id  INTEGER NOT NULL REFERENCES vlm_scans(id),
    problem  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ocr_scans (
    id                    INTEGER PRIMARY KEY,
    filename              TEXT NOT NULL,
    file_hash             TEXT NOT NULL,
    scanned_at            TEXT NOT NULL,
    engine                TEXT NOT NULL,   -- tesseract
    psm                   INTEGER,
    lang                  TEXT,
    status                TEXT NOT NULL,   -- ok | failed | superseded
    mean_conf             REAL,
    min_word_conf         REAL,
    words_below_threshold INTEGER,
    word_count            INTEGER,
    text                  TEXT             -- client data: never print or commit
);
"""

VLM_FIELDS = [
    "product_name", "net_weight", "ingredients", "allergens_contains", "allergens_may_contain",
    "halal_status", "best_before", "batch", "sku", "storage",
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


REQUIRED_TABLES = {"images", "vlm_scans", "vlm_problems", "ocr_scans"}


class StoreError(RuntimeError):
    """The store file is not a usable label store. Nothing was changed."""


def connect(path: Path) -> sqlite3.Connection:
    """Open the global store, checking the file before deciding what to do with it.

    - Missing file: create it with the schema.
    - Existing file with the four tables: open it as it is. Existing rows are kept.
    - Existing file that is not a label store (wrong tables, not SQLite, unreadable):
      stop with StoreError. The file is not modified, deleted or replaced.
    """
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, timeout=5)
        conn.executescript(SCHEMA)
        print(f"Label store: created new store at {path}")
        return conn

    # Open read-write only if it exists: mode=rw never creates a file.
    try:
        conn = sqlite3.connect(f"file:{path.as_posix()}?mode=rw", uri=True, timeout=5)
        found = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    except sqlite3.Error as exc:
        raise StoreError(f"{path} exists but cannot be opened as SQLite ({type(exc).__name__}). "
                         "It was not changed. Move it aside and rerun to create a new store.") from exc
    missing = REQUIRED_TABLES - found
    if missing:
        conn.close()
        raise StoreError(f"{path} exists but is not a label store (missing {sorted(missing)}). "
                         "It was not changed. Move it aside and rerun to create a new store.")
    conn.executescript(SCHEMA)  # no-op for existing tables; adds nothing that is missing
    scans = conn.execute("SELECT COUNT(*) FROM vlm_scans").fetchone()[0]
    print(f"Label store: using existing store at {path} ({scans} VLM scans)")
    return conn


def pending(conn: sqlite3.Connection, hashes: dict[str, str]) -> list[str]:
    """Filenames whose current content has no successful VLM scan yet (new, changed, or failed)."""
    todo = []
    for name, digest in sorted(hashes.items()):
        done = conn.execute(
            "SELECT 1 FROM vlm_scans WHERE filename=? AND file_hash=? AND status='ok'", (name, digest)
        ).fetchone()
        if not done:
            todo.append(name)
    return todo


def mark_missing(conn: sqlite3.Connection, present: set[str]) -> list[str]:
    """Mark images that are no longer on disk. Returns their filenames so the caller can report them."""
    with conn:
        gone = [r[0] for r in conn.execute(
            "SELECT filename FROM images WHERE status='current' AND filename NOT IN (SELECT value FROM json_each(?))",
            (json.dumps(sorted(present)),),
        )]
        conn.execute(
            "UPDATE images SET status='missing' WHERE status='current' AND filename NOT IN (SELECT value FROM json_each(?))",
            (json.dumps(sorted(present)),),
        )
    return gone


def _touch_image(conn: sqlite3.Connection, name: str, digest: str) -> None:
    conn.execute(
        "INSERT INTO images (filename, file_hash, status, last_seen) VALUES (?, ?, 'current', ?) "
        "ON CONFLICT(filename) DO UPDATE SET file_hash=excluded.file_hash, status='current', last_seen=excluded.last_seen",
        (name, digest, _now()),
    )


def record_vlm(conn: sqlite3.Connection, name: str, digest: str, *, model: str,
               row: dict | None = None, error_type: str | None = None,
               input_tokens: int | None = None, output_tokens: int | None = None,
               est_cost_usd: str | None = None) -> int:
    """Store one VLM read (row set) or one failure (error_type set). Returns the new scan id."""
    if (row is None) == (error_type is None):
        raise ValueError("pass exactly one of row or error_type")
    with conn:
        # Old successful scans of this file, with a different hash, are no longer about the current image.
        conn.execute(
            "UPDATE vlm_scans SET status='superseded' WHERE filename=? AND status='ok' AND file_hash<>?",
            (name, digest),
        )
        if row is None:
            cur = conn.execute(
                "INSERT INTO vlm_scans (filename, file_hash, scanned_at, model, status, error_type, "
                "input_tokens, output_tokens, est_cost_usd) VALUES (?, ?, ?, ?, 'failed', ?, ?, ?, ?)",
                (name, digest, _now(), model, error_type, input_tokens, output_tokens, est_cost_usd),
            )
            scan_id = cur.lastrowid
        else:
            values = [row.get(f) if not isinstance(row.get(f), (list, dict)) else json.dumps(row.get(f), ensure_ascii=False)
                      for f in VLM_FIELDS]
            cur = conn.execute(
                "INSERT INTO vlm_scans (filename, file_hash, scanned_at, model, status, sku_vision, sku_check, "
                "product_name, net_weight, ingredients, allergens_contains, allergens_may_contain, halal_status, "
                "best_before, batch, storage, verified, input_tokens, output_tokens, est_cost_usd) "
                "VALUES (?, ?, ?, ?, 'ok', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)",
                (name, digest, _now(), model, values[8], row.get("sku_check"), *values[:8], values[9],
                 input_tokens, output_tokens, est_cost_usd),
            )
            scan_id = cur.lastrowid
            conn.executemany(
                "INSERT INTO vlm_problems (scan_id, problem) VALUES (?, ?)",
                [(scan_id, p) for p in row.get("problems", [])],
            )
        _touch_image(conn, name, digest)
    return scan_id


def record_ocr(conn: sqlite3.Connection, name: str, digest: str, *, status: str, summary: dict | None = None,
               text: str | None = None, psm: int | None = None, lang: str | None = None,
               engine: str = "tesseract") -> int:
    """Store one OCR result. summary holds the numbers from ocr_labels.py's index.json entry."""
    if status not in ("ok", "failed"):
        raise ValueError("status must be ok or failed")
    with conn:
        conn.execute(
            "UPDATE ocr_scans SET status='superseded' WHERE filename=? AND status='ok' AND file_hash<>?",
            (name, digest),
        )
        s = summary or {}
        cur = conn.execute(
            "INSERT INTO ocr_scans (filename, file_hash, scanned_at, engine, psm, lang, status, mean_conf, "
            "min_word_conf, words_below_threshold, word_count, text) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (name, digest, _now(), engine, psm, lang, status, s.get("mean_confidence"),
             s.get("min_word_confidence"), s.get("words_below_threshold"), s.get("words"), text),
        )
        _touch_image(conn, name, digest)
    return cur.lastrowid


def ocr_done(conn: sqlite3.Connection, name: str, digest: str) -> bool:
    """True if this exact file content already has a successful OCR row (the dedupe check)."""
    return conn.execute(
        "SELECT 1 FROM ocr_scans WHERE filename=? AND file_hash=? AND status='ok'", (name, digest)
    ).fetchone() is not None
