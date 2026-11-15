"""Dump, load and check the label store (db/product_labels.db), for handing the reviewed data to another machine.

  python scripts/store_io.py dump  [--db DB] --out FILE.sql     write an SQL dump and print its SHA-256
  python scripts/store_io.py load  FILE.sql --db NEW.db          create a NEW store from a dump (refuses to overwrite)
  python scripts/store_io.py check [--db DB]                     print the counts to compare with the expected values
  python scripts/store_io.py photos [--db DB] [--folder DIR]     compare each photo's SHA-256 with the store

Run from the repository root with the shiokmart environment. The dump contains client photo text and reviewer
names: keep it out of git and share it only through the team's approved channel.
"""

from __future__ import annotations

import argparse
import hashlib
import sqlite3
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DEFAULT_DB = REPO / "db" / "product_labels.db"

CHECKS = {
    "photos (manifest)": "SELECT count(*) FROM manifest",
    "OCR scans ok": "SELECT count(*) FROM ocr_scans WHERE status='ok'",
    "VLM scans ok": "SELECT count(*) FROM vlm_scans WHERE status='ok'",
    "manual checks": "SELECT count(*) FROM manual_checks",
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dump(db: Path, out: Path) -> None:
    if out.exists():
        raise SystemExit(f"refusing to overwrite {out}")
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        with out.open("w", encoding="utf-8") as fh:
            for line in conn.iterdump():
                fh.write(line + "\n")
    finally:
        conn.close()
    print(f"wrote {out}\nsha256 {sha256(out)}")


def load(sql: Path, db: Path) -> None:
    if db.exists():
        raise SystemExit(f"refusing to overwrite {db}: choose a new file name")
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db)
    try:
        conn.executescript(sql.read_text(encoding="utf-8"))
        conn.commit()
    finally:
        conn.close()
    print(f"loaded {db}. Now run: python scripts/store_io.py check --db {db}")


def check(db: Path) -> None:
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        for label, sql in CHECKS.items():
            print(f"{label:20} {conn.execute(sql).fetchone()[0]}")
        for version, n in conn.execute("SELECT rule_version, count(*) FROM verification "
                                       "GROUP BY rule_version ORDER BY rule_version"):
            print(f"verification {version:12} {n}")
    finally:
        conn.close()


def photos(db: Path, folder: Path) -> int:
    """Every photo in the folder must have the hash the store holds for its name. Returns the mismatch count."""
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        stored = dict(conn.execute("SELECT filename, file_hash FROM manifest WHERE present=1").fetchall())
    finally:
        conn.close()
    on_disk = {p.name: sha256(p) for p in sorted(folder.glob("*.jpg"))}
    missing = sorted(set(stored) - set(on_disk))
    extra = sorted(set(on_disk) - set(stored))
    changed = sorted(n for n in set(stored) & set(on_disk) if stored[n] != on_disk[n])
    print(f"photos in store {len(stored)}, in folder {len(on_disk)}")
    for label, names in (("missing", missing), ("not in store", extra), ("hash differs", changed)):
        for n in names:
            print(f"  {label}: {n}")
    ok = not (missing or extra or changed)
    print("all photos match" if ok else "photos do not match the store: fix before using the store")
    return 0 if ok else 1


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("dump"); d.add_argument("--db", type=Path, default=DEFAULT_DB); d.add_argument("--out", type=Path, required=True)
    l = sub.add_parser("load"); l.add_argument("sql", type=Path); l.add_argument("--db", type=Path, required=True)
    c = sub.add_parser("check"); c.add_argument("--db", type=Path, default=DEFAULT_DB)
    ph = sub.add_parser("photos"); ph.add_argument("--db", type=Path, default=DEFAULT_DB)
    ph.add_argument("--folder", type=Path, default=REPO / "data" / "images" / "product_labels")
    a = ap.parse_args(argv)
    if a.cmd == "dump":
        dump(a.db, a.out)
    elif a.cmd == "load":
        load(a.sql, a.db)
    elif a.cmd == "photos":
        return photos(a.db, a.folder)
    else:
        check(a.db)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
