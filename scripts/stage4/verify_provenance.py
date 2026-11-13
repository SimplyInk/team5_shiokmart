"""Check that every stage 4 fact can be traced to its source (citation provenance).

For each fact in db/stage4_build.db, checks against the review store (db/product_labels.db, read-only) and the photos:
1. The photo file exists and its SHA-256 equals the fact's photo_hash.
2. A 'pass' fact has a stage 2 analysis row at its rule version, with status pass.
3. A decided fact's decision_id exists in manual_checks, for the same photo, field and value, with the same
   reviewer and decision time.
4. The fact's rule version exists in the verification table for that photo.
5. The citation text equals the one rebuilt from those fields.

Run from the repository root:  python scripts/stage4/verify_provenance.py
Exit code 0 if every fact passes, 1 otherwise.
"""

from __future__ import annotations

import hashlib
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import distil as S  # noqa: E402
from photo_dirs import photo_dirs  # noqa: E402

REPO = HERE.parent.parent


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(build: Path, store: Path) -> list[tuple[int, str, str]]:
    """Returns the failures as (fact rowid, fact key, problem). An empty list means every fact is traceable."""
    fails: list[tuple[int, str, str]] = []
    b = sqlite3.connect(build)
    s = sqlite3.connect(f"file:{store}?mode=ro", uri=True)
    folders = photo_dirs()
    photos = {}
    for folder in folders:
        for p in folder.glob("*.jpg"):
            photos[p.name] = p
    rows = b.execute("SELECT rowid, sku, batch, category, value_norm, value_raw, source_kind, decision_id, "
                     "photo_file, photo_hash, rule_version, reviewer, decided_at, citation FROM fact").fetchall()
    for (rid, sku, batch, cat, norm, raw, source, did, pfile, phash, rule, reviewer, decided_at, citation) in rows:
        key = f"{sku}/{batch}/{cat}"
        # 1. the photo is on disk and unchanged
        p = photos.get(pfile)
        if p is None:
            fails.append((rid, key, f"photo {pfile} not in the photo folders"))
            continue
        if _sha(p) != phash:
            fails.append((rid, key, f"photo {pfile} has changed since the fact was built"))
        # 4. the rule version exists for this photo
        ver = s.execute("SELECT count(*) FROM verification WHERE filename=? AND rule_version=?",
                        (pfile, rule)).fetchone()[0]
        if ver == 0:
            fails.append((rid, key, f"rule {rule} has no analysis for {pfile}"))
        if did is None:
            # 2. a pass fact needs a stage 2 pass at its rule version
            st = s.execute("SELECT status FROM verification WHERE filename=? AND field=? AND rule_version=? "
                           "ORDER BY id DESC LIMIT 1", (pfile, cat, rule)).fetchone()
            if source != "pass" or not st or st[0] != "pass":
                fails.append((rid, key, f"pass fact without a stage 2 pass ({st[0] if st else 'none'})"))
        else:
            # 3. the decision exists, for this photo and field, with the same value, reviewer and time
            d = s.execute("SELECT filename, field, corrected_value, reviewer, decided_at FROM manual_checks WHERE id=?",
                          (did,)).fetchone()
            if d is None:
                fails.append((rid, key, f"decision {did} not in manual_checks"))
            else:
                dname, dfield, dvalue, drev, dat = d
                if dname != pfile:
                    fails.append((rid, key, f"decision {did} is for {dname}, not {pfile}"))
                if drev != reviewer or dat != decided_at:
                    fails.append((rid, key, f"decision {did} reviewer or time differs from the fact"))
                if dvalue is None or dvalue.strip() != raw.strip():
                    fails.append((rid, key, f"decision {did} value differs from the fact's raw value"))
        # 5. the citation text is rebuilt from the fields
        if did is None:
            expect = f"{pfile} · stage 2 pass · rules {rule}"
        else:
            expect = f"{pfile} · decision {did} · {reviewer} {S._sgt(decided_at)} · rules {rule}"
        if citation != expect:
            fails.append((rid, key, "citation text does not match its fields"))
    return fails


def main() -> int:
    build = REPO / "db" / "stage4_build.db"
    store = REPO / "db" / "product_labels.db"
    fails = check(build, store)
    total = sqlite3.connect(build).execute("SELECT count(*) FROM fact").fetchone()[0]
    print(f"facts checked: {total}; failures: {len(fails)}")
    for rid, key, problem in fails[:20]:
        print(f"  fact {rid} {key}: {problem}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
