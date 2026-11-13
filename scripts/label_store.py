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
    text                  TEXT,            -- client data: never print or commit
    low_conf_threshold    INTEGER          -- the threshold used for words_below_threshold
);
"""

MANUAL_SCHEMA = """
CREATE TABLE IF NOT EXISTS manual_checks (
    id              INTEGER PRIMARY KEY,
    sku             TEXT NOT NULL,
    filename        TEXT NOT NULL,
    file_hash       TEXT NOT NULL,       -- the photo the reviewer looked at
    field           TEXT NOT NULL,       -- halal | expiry | ingredients
    verdict         TEXT NOT NULL CHECK (verdict IN ('confirmed', 'corrected', 'unclear')),
    corrected_value TEXT,
    reviewer        TEXT NOT NULL,
    decided_at      TEXT NOT NULL,
    note            TEXT
);
CREATE TRIGGER IF NOT EXISTS manual_checks_no_update BEFORE UPDATE ON manual_checks
BEGIN SELECT RAISE(ABORT, 'manual_checks is append-only: add a new check instead'); END;
CREATE TRIGGER IF NOT EXISTS manual_checks_no_delete BEFORE DELETE ON manual_checks
BEGIN SELECT RAISE(ABORT, 'manual_checks is append-only: add a new check instead'); END;
"""
LINES_SCHEMA = """
CREATE TABLE IF NOT EXISTS ocr_lines (
    id          INTEGER PRIMARY KEY,
    scan_id     INTEGER NOT NULL REFERENCES ocr_scans(id),
    line_no     INTEGER NOT NULL,        -- order of the line on the photo
    block       INTEGER,
    par         INTEGER,
    line        INTEGER,                 -- Tesseract's line number inside the paragraph
    text        TEXT NOT NULL,           -- client data: never print or commit
    min_conf    REAL,                    -- lowest word on the line
    mean_conf   REAL,
    words_json  TEXT                     -- [{"text": ..., "conf": ...}, ...]
);
CREATE INDEX IF NOT EXISTS ocr_lines_scan ON ocr_lines (scan_id);
"""
MANIFEST_SCHEMA = """
CREATE TABLE IF NOT EXISTS manifest (
    filename    TEXT PRIMARY KEY,
    file_hash   TEXT NOT NULL,           -- the photo the stage states below refer to
    present     INTEGER NOT NULL,        -- 1 on disk now, 0 removed from data/
    ocr_state   TEXT NOT NULL,           -- pending | ok | failed
    vlm_state   TEXT NOT NULL,           -- pending | ok | failed
    flag        TEXT,                    -- why a person should look (failed stage), or NULL
    updated_at  TEXT NOT NULL
);
"""
VERIFICATION_SCHEMA = """
CREATE TABLE IF NOT EXISTS verification (
    id              INTEGER PRIMARY KEY,
    file_hash       TEXT NOT NULL,
    filename        TEXT NOT NULL,
    field           TEXT NOT NULL,
    class           TEXT NOT NULL CHECK (class IN ('safety', 'standard')),
    status          TEXT NOT NULL,
    reason          TEXT NOT NULL,
    ocr_value       TEXT,
    vlm_value       TEXT,
    lowest_conf     REAL,
    evidence_line_id INTEGER,
    check_date      TEXT NOT NULL,
    rule_version    TEXT NOT NULL,
    checked_at      TEXT NOT NULL,
    clean           INTEGER,             -- 1 when the rule found the readings agreeing (stage 3 may accept an empty cell)
    UNIQUE (file_hash, field, check_date, rule_version)
);
"""

ALL_SCHEMA = SCHEMA + MANUAL_SCHEMA + MANIFEST_SCHEMA + LINES_SCHEMA + VERIFICATION_SCHEMA

# At most one finished result per photo content. Failed attempts are not limited, so a
# failure can be recorded again before a later success. Enforced by the database, so a
# second writer cannot create a duplicate even if its own check is wrong.
UNIQUE_SCHEMA = """
CREATE UNIQUE INDEX IF NOT EXISTS ux_ocr_one_ok ON ocr_scans(filename, file_hash) WHERE status = 'ok';
CREATE UNIQUE INDEX IF NOT EXISTS ux_vlm_one_ok ON vlm_scans(filename, file_hash) WHERE status = 'ok';
"""

# "Current" = the finished result whose hash is the photo's hash in the manifest, for a photo
# still on disk. A changed photo's old results drop out of these views without any row being
# edited. Views are dropped and recreated on each connect, so their definition stays in step.
CURRENT_VIEWS = """
DROP VIEW IF EXISTS current_ocr_scans;
CREATE VIEW current_ocr_scans AS
  SELECT s.* FROM ocr_scans s
  JOIN manifest m ON m.filename = s.filename AND m.file_hash = s.file_hash
  WHERE s.status = 'ok' AND m.present = 1;
DROP VIEW IF EXISTS current_vlm_scans;
CREATE VIEW current_vlm_scans AS
  SELECT s.* FROM vlm_scans s
  JOIN manifest m ON m.filename = s.filename AND m.file_hash = s.file_hash
  WHERE s.status = 'ok' AND m.present = 1;
"""
# Legacy names (expiry, allergens) stay valid so the 40 existing checks keep their meaning.
# Stage 3 (docs/data/etl/stage3-spec.md) writes the rule-field names below.
CHECK_FIELDS = ("halal", "expiry", "ingredients", "storage", "allergens",
                "best_before", "allergens_contains", "allergens_may_contain",
                "product_name", "net_weight", "batch", "sku")
CHECK_SOURCES = ("human_typed", "ai_accepted", "human_confirmed_suggestion")
VLM_FIELDS = [
    "product_name", "net_weight", "ingredients", "allergens_contains", "allergens_may_contain",
    "halal_status", "best_before", "batch", "sku", "storage",
]


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, decl: str) -> None:
    """Add a column to a store created before it existed. Existing rows keep NULL."""
    cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
        conn.commit()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


REQUIRED_TABLES = {"images", "vlm_scans", "vlm_problems", "ocr_scans"}


class StoreError(RuntimeError):
    """The store file is not a usable label store. Nothing was changed."""


def _ensure_constraints(conn: sqlite3.Connection) -> None:
    """Add the one-finished-result index and the current views.

    If the store already holds two finished results for one photo content, the index cannot
    be added. Then StoreError is raised and nothing is changed: the duplicates must be
    resolved by a person first, since choosing one would be a guess."""
    for table in ("ocr_scans", "vlm_scans"):
        dup = conn.execute(
            f"SELECT filename, file_hash, COUNT(*) FROM {table} WHERE status = 'ok' "
            "GROUP BY filename, file_hash HAVING COUNT(*) > 1 LIMIT 5").fetchall()
        if dup:
            raise StoreError(f"{table} has more than one finished result for the same photo content "
                             f"({[(d[0], d[1][:12], d[2]) for d in dup]}). The store was not changed; "
                             "resolve the duplicates first.")
    conn.executescript(UNIQUE_SCHEMA)
    conn.executescript(CURRENT_VIEWS)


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
        conn.executescript(ALL_SCHEMA)
        _ensure_column(conn, "vlm_scans", "config_hash", "TEXT")
        _ensure_column(conn, "vlm_scans", "temperature", "REAL")
        _ensure_column(conn, "ocr_scans", "tool_version", "TEXT")
        _ensure_column(conn, "images", "relative_path", "TEXT")
        _ensure_column(conn, "manual_checks", "source", "TEXT")
        _ensure_column(conn, "manual_checks", "ai_status", "TEXT")
        _ensure_column(conn, "manual_checks", "rule_version", "TEXT")
        _ensure_column(conn, "manual_checks", "readings_hash", "TEXT")
        _ensure_column(conn, "verification", "clean", "INTEGER")
        _ensure_constraints(conn)
        print(f"Label store: created new store at {path}")
        return conn

    # Open read-write only if it exists: mode=rw never creates a file.
    conn = None
    try:
        conn = sqlite3.connect(f"file:{path.as_posix()}?mode=rw", uri=True, timeout=5)
        found = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    except sqlite3.Error as exc:
        if conn is not None:
            conn.close()  # release the file, so it is not left locked (Windows)
        raise StoreError(f"{path} exists but cannot be opened as SQLite ({type(exc).__name__}). "
                         "It was not changed. Move it aside and rerun to create a new store.") from exc
    missing = REQUIRED_TABLES - found
    if missing:
        conn.close()
        raise StoreError(f"{path} exists but is not a label store (missing {sorted(missing)}). "
                         "It was not changed. Move it aside and rerun to create a new store.")
    conn.executescript(ALL_SCHEMA)  # no-op for existing tables; adds only the missing tables
    _ensure_column(conn, "ocr_scans", "low_conf_threshold", "INTEGER")
    _ensure_column(conn, "vlm_scans", "config_hash", "TEXT")
    _ensure_column(conn, "vlm_scans", "temperature", "REAL")
    _ensure_column(conn, "ocr_scans", "tool_version", "TEXT")
    _ensure_column(conn, "images", "relative_path", "TEXT")
    _ensure_column(conn, "manual_checks", "source", "TEXT")
    _ensure_column(conn, "manual_checks", "ai_status", "TEXT")
    _ensure_column(conn, "manual_checks", "rule_version", "TEXT")
    _ensure_column(conn, "manual_checks", "readings_hash", "TEXT")
    _ensure_column(conn, "verification", "clean", "INTEGER")
    try:
        _ensure_constraints(conn)
    except StoreError:
        conn.close()
        raise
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


def set_image_location(conn: sqlite3.Connection, name: str, digest: str, relative_path: str) -> None:
    """Record where the photo sits, relative to the repository root, so a citation can be opened."""
    with conn:
        conn.execute(
            "INSERT INTO images (filename, file_hash, status, last_seen, relative_path) "
            "VALUES (?, ?, 'current', ?, ?) "
            "ON CONFLICT(filename) DO UPDATE SET relative_path=excluded.relative_path",
            (name, digest, _now(), relative_path),
        )


def record_vlm(conn: sqlite3.Connection, name: str, digest: str, *, model: str,
               row: dict | None = None, error_type: str | None = None,
               input_tokens: int | None = None, output_tokens: int | None = None,
               est_cost_usd: str | None = None, config_hash: str | None = None,
               temperature: float | None = None) -> int:
    """Store one VLM read (row set) or one failure (error_type set). Returns the new scan id.
    config_hash and temperature record the settings the reading was made with (None for legacy rows)."""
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
                "input_tokens, output_tokens, est_cost_usd, config_hash, temperature) "
                "VALUES (?, ?, ?, ?, 'failed', ?, ?, ?, ?, ?, ?)",
                (name, digest, _now(), model, error_type, input_tokens, output_tokens, est_cost_usd,
                 config_hash, temperature),
            )
            scan_id = cur.lastrowid
        else:
            values = [row.get(f) if not isinstance(row.get(f), (list, dict)) else json.dumps(row.get(f), ensure_ascii=False)
                      for f in VLM_FIELDS]
            cur = conn.execute(
                "INSERT INTO vlm_scans (filename, file_hash, scanned_at, model, status, sku_vision, sku_check, "
                "product_name, net_weight, ingredients, allergens_contains, allergens_may_contain, halal_status, "
                "best_before, batch, storage, verified, input_tokens, output_tokens, est_cost_usd, "
                "config_hash, temperature) "
                "VALUES (?, ?, ?, ?, 'ok', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?)",
                (name, digest, _now(), model, values[8], row.get("sku_check"), *values[:8], values[9],
                 input_tokens, output_tokens, est_cost_usd, config_hash, temperature),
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
               engine: str = "tesseract", lines: list[dict] | None = None,
               threshold: int | None = None, tool_version: str | None = None) -> int:
    """Store one OCR result: the label-level summary and text, the confidence threshold used,
    and (if given) each line with its words, in the same transaction."""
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
            "min_word_conf, words_below_threshold, word_count, text, low_conf_threshold, tool_version) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (name, digest, _now(), engine, psm, lang, status, s.get("mean_confidence"),
             s.get("min_word_confidence"), s.get("words_below_threshold"), s.get("words"), text, threshold,
             tool_version),
        )
        scan_id = cur.lastrowid
        add_ocr_lines(conn, scan_id, lines or [])
        _touch_image(conn, name, digest)
    return scan_id


def add_ocr_lines(conn: sqlite3.Connection, scan_id: int, lines: list[dict]) -> None:
    """Insert the lines of one OCR scan. The caller owns the transaction."""
    for n, ln in enumerate(lines, start=1):
        conn.execute(
            "INSERT INTO ocr_lines (scan_id, line_no, block, par, line, text, min_conf, mean_conf, words_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (scan_id, n, ln.get("block"), ln.get("par"), ln.get("line"), ln.get("text", ""),
             ln.get("min_conf"), ln.get("mean_conf"), json.dumps(ln.get("words", []), ensure_ascii=False)),
        )


def ocr_done(conn: sqlite3.Connection, name: str, digest: str) -> bool:
    """True if this exact file content already has a successful OCR row (the dedupe check)."""
    return conn.execute(
        "SELECT 1 FROM ocr_scans WHERE filename=? AND file_hash=? AND status='ok'", (name, digest)
    ).fetchone() is not None


def record_manual_check(conn: sqlite3.Connection, *, sku: str, filename: str, file_hash: str,
                        field: str, verdict: str, reviewer: str,
                        corrected_value: str | None = None, note: str = "",
                        source: str | None = None, ai_status: str | None = None,
                        rule_version: str | None = None, readings_hash: str | None = None) -> int:
    """Append one human check. Never updates or deletes an earlier check.

    source: None (legacy checks), 'human_typed', or 'ai_accepted' (an empty review cell that
    took the AI analysis value; then verdict is 'confirmed' and corrected_value holds that value).
    ai_status: the stage 2 status of the field when the person decided.
    rule_version: the stage 2 rule version the person was looking at (for the record).
    readings_hash: a fingerprint of the readings the person saw (see decide.readings_fingerprint). A decision
    reopens when the readings change, not when the rule version changes."""
    if field not in CHECK_FIELDS:
        raise ValueError(f"field must be one of {CHECK_FIELDS}")
    if verdict not in ("confirmed", "corrected", "unclear"):
        raise ValueError("verdict must be confirmed, corrected or unclear")
    if verdict == "corrected" and not corrected_value:
        raise ValueError("a corrected verdict needs the corrected value")
    if source is not None and source not in CHECK_SOURCES:
        raise ValueError(f"source must be one of {CHECK_SOURCES}")
    if source in ("ai_accepted", "human_confirmed_suggestion") and (verdict != "confirmed" or not corrected_value):
        raise ValueError(f"a {source} check must be confirmed and carry the value")
    if not reviewer.strip():
        raise ValueError("a reviewer name is required")
    cur = conn.execute(
        "INSERT INTO manual_checks (sku, filename, file_hash, field, verdict, corrected_value, "
        "reviewer, decided_at, note, source, ai_status, rule_version, readings_hash) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (sku, filename, file_hash, field, verdict, corrected_value, reviewer.strip(), _now(), note,
         source, ai_status, rule_version, readings_hash),
    )
    conn.commit()
    return cur.lastrowid


def load_manifest(conn: sqlite3.Connection) -> dict[str, dict]:
    rows = conn.execute("SELECT filename, file_hash, present, ocr_state, vlm_state, flag FROM manifest").fetchall()
    return {r[0]: {"file_hash": r[1], "present": r[2], "ocr_state": r[3], "vlm_state": r[4], "flag": r[5]}
            for r in rows}


def save_manifest(conn: sqlite3.Connection, name: str, *, file_hash: str, present: int,
                  ocr_state: str, vlm_state: str, flag: str | None) -> None:
    """The manifest is the current state, so it is updated in place (unlike the result tables)."""
    for label, value in (("ocr_state", ocr_state), ("vlm_state", vlm_state)):
        if value not in ("pending", "ok", "failed"):
            raise ValueError(f"{label} must be pending, ok or failed")
    conn.execute(
        "INSERT INTO manifest (filename, file_hash, present, ocr_state, vlm_state, flag, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(filename) DO UPDATE SET file_hash=excluded.file_hash, "
        "present=excluded.present, ocr_state=excluded.ocr_state, vlm_state=excluded.vlm_state, "
        "flag=excluded.flag, updated_at=excluded.updated_at",
        (name, file_hash, present, ocr_state, vlm_state, flag, _now()),
    )
    conn.commit()

