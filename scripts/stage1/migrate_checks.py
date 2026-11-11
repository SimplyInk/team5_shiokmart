"""Export the human manual checks from one label store and import them into another, unchanged.

    python scripts/stage1/migrate_checks.py export --db db/product_labels.db --out .ai/archive/manual_checks.json
    python scripts/stage1/migrate_checks.py import --src .ai/archive/manual_checks.json --db <target store>

export  opens the source store read-only. It writes every row with its original decided_at,
        reviewer and note, plus a SHA-256 of the row list so the file can be checked later.
import  inserts each row with its original decided_at (record_manual_check would stamp the
        current time, so it is not used). It refuses to run if the target already holds any
        manual check, so a row is never inserted twice. Then it compares the target with the file
        row by row and reports any difference. It also reports checks whose photo hash no longer
        matches the photo on disk, but keeps them: a stale check is information, not an error.

The row ids are not kept. They are assigned by the target store. The content of every
check is kept exactly.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))  # scripts/: label_store
import label_store  # noqa: E402
import flatfiles  # noqa: E402

REPO = HERE.parent.parent
from photo_dirs import photo_dirs, photo_files  # noqa: E402
LABELS = photo_dirs()
COLUMNS = ("sku", "filename", "file_hash", "field", "verdict", "corrected_value",
           "reviewer", "decided_at", "note")


def _rows(conn) -> list[dict]:
    rows = conn.execute(f"SELECT {', '.join(COLUMNS)} FROM manual_checks ORDER BY id").fetchall()
    return [dict(zip(COLUMNS, r)) for r in rows]


def _digest(rows: list[dict]) -> str:
    return hashlib.sha256(json.dumps(rows, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def export(db: Path, out: Path) -> int:
    conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        rows = _rows(conn)
    finally:
        conn.close()
    payload = {"count": len(rows), "sha256_of_rows": _digest(rows), "source_db": db.name, "rows": rows}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"exported {len(rows)} manual checks to {out}")
    print(f"sha256 of rows: {payload['sha256_of_rows']}")
    return 0


def _stale_report(rows: list[dict], folder: Path) -> list[str]:
    current = {}
    for p in photo_files(folder):
        current[p.name] = flatfiles.sha256_of(p)
    stale = []
    for r in rows:
        if current.get(r["filename"]) is None:
            stale.append(f"{r['filename']} ({r['field']}): photo not on disk")
        elif current[r["filename"]] != r["file_hash"]:
            stale.append(f"{r['filename']} ({r['field']}): photo changed since the check")
    return stale


def import_checks(src: Path, db: Path, folder: Path = LABELS) -> int:
    payload = json.loads(src.read_text(encoding="utf-8"))
    rows = payload["rows"]
    if len(rows) != payload["count"] or _digest(rows) != payload["sha256_of_rows"]:
        print("REFUSED: the file does not match its own count or checksum. Nothing imported.")
        return 2

    conn = label_store.connect(db)
    try:
        existing = conn.execute("SELECT COUNT(*) FROM manual_checks").fetchone()[0]
        if existing:
            print(f"REFUSED: the target already has {existing} manual checks. Nothing imported.")
            return 2
        with conn:
            conn.executemany(
                f"INSERT INTO manual_checks ({', '.join(COLUMNS)}) VALUES ({', '.join('?' * len(COLUMNS))})",
                [tuple(r[c] for c in COLUMNS) for r in rows],
            )
        back = _rows(conn)
    finally:
        conn.close()

    ok = back == rows and _digest(back) == payload["sha256_of_rows"]
    print(f"imported {len(rows)} rows; target now has {len(back)}")
    print("verification:", "PASS (every row identical, checksum matches)" if ok else "FAIL (see below)")
    for r_file, r_back in zip(rows, back):
        if r_file != r_back:
            print("  differs:", r_file["filename"], r_file["field"])
    stale = _stale_report(rows, folder)
    print(f"checks whose photo no longer matches: {len(stale)}")
    for line in stale:
        print("  ", line)
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("--db", type=Path, required=True)
    e.add_argument("--out", type=Path, required=True)
    i = sub.add_parser("import")
    i.add_argument("--src", type=Path, required=True)
    i.add_argument("--db", type=Path, required=True)
    args = ap.parse_args(argv)
    if args.cmd == "export":
        return export(args.db, args.out)
    return import_checks(args.src, args.db)


if __name__ == "__main__":
    raise SystemExit(main())
