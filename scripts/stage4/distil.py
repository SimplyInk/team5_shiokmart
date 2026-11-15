"""Stage 4: distil the human-verified label facts for the chatbot (docs/data/etl/stage4-spec.md).

Reads db/product_labels.db read-only and writes db/stage4_build.db, rebuilt from scratch each run.

Rules (stage4-spec §2, §3a, §3b, §4, §6):
- Only a current human decision (stage 3) makes a fact, or a stage 2 'pass' where no check is needed.
- Facts are keyed by (sku, batch). The batch is the photo's own batch decision. No decided batch: gap batch_unknown.
- Halal wording becomes one code: CERTIFIED, NOT_CERTIFIED, NON_HALAL or NONE. Other wording is a gap.
- Two photos with the same (sku, batch, category) and different values: a conflict. Both become gaps.
- Nothing is copied from one batch to another.

Run from the repository root:  python scripts/stage4/distil.py [--out db/stage4_build.db]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent / "stage1"))
sys.path.insert(0, str(HERE.parent / "stage2"))
sys.path.insert(0, str(HERE.parent / "stage3"))
import decide as D  # noqa: E402
import rules as R  # noqa: E402
from photo_dirs import photo_dirs  # noqa: E402

REPO = HERE.parent.parent
DEFAULT_OUT = REPO / "db" / "stage4_build.db"
# The label categories that become facts (the batch and SKU are the key, not facts).
CATEGORIES = ("product_name", "net_weight", "ingredients", "allergens_contains", "allergens_may_contain",
              "halal", "best_before", "storage")
HALAL_CODES = ("CERTIFIED", "NOT_CERTIFIED", "NON_HALAL", "NONE")


def halal_code(text: str | None) -> str | None:
    """One halal code from the stage 3 wording (stage4-spec §3a). Order matters: 'non halal' before 'halal'."""
    t = (text or "").lower()
    if not t.strip():
        return None
    if re.search(r"non[\s-]*halal", t):
        return "NON_HALAL"
    if re.search(r"not\s+certified", t):
        return "NOT_CERTIFIED"
    if re.search(r"\bmuis\b|certified", t):
        return "CERTIFIED"
    if re.search(r"no\s+halal|none|nothing", t):
        return "NONE"
    return None


def _sgt(iso: str) -> str:
    """A stored UTC timestamp as Singapore time, the same display as the review page."""
    from zoneinfo import ZoneInfo
    if not iso:
        return ""
    try:
        return f"{datetime.fromisoformat(iso).astimezone(ZoneInfo('Asia/Singapore')):%d %b %Y %H:%M} SGT"
    except ValueError:
        return iso


def _norm_value(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def best_before_norm(text: str) -> tuple[str | None, str | None]:
    """(ISO date, None) for a readable date; (None, reason) otherwise. Month-only dates are the last day of
    the month and ambiguous day/month orders are not guessed (stage 2 rules, spec S3 and S4)."""
    kind, d = R.parse_best_before(text)
    if kind == "date" and d is not None:
        return d.isoformat(), None
    return None, "ambiguous" if kind == "ambiguous" else "date_unreadable"


def build(store: Path, folder: list[Path], out: Path) -> dict[str, int]:
    """Read the store read-only, build the fact and gap tables in a temporary file, then replace out."""
    conn = sqlite3.connect(f"file:{store}?mode=ro", uri=True)
    conn.row_factory = None
    facts, gaps = [], []
    try:
        views = D.photo_views(conn, folder, only_open=False)
        for v in views:
            sku = v["sku"] or ""
            batch_fd = v["fields"]["batch"]
            if batch_fd["state"] == "pass":
                batch = (batch_fd.get("suggestion") or batch_fd.get("vlm_value") or "").strip().upper()
            elif batch_fd["state"] == "decided" and batch_fd["decided"]:
                batch = (batch_fd["decided"].get("corrected_value") or "").strip().upper()
            else:
                batch = ""
            for cat in CATEGORIES:
                fd = v["fields"][cat]
                if not batch:
                    gaps.append((sku, "", cat, "batch_unknown", v["filename"], ""))
                    continue
                if fd["state"] == "pass":
                    value, source, decision_id = (fd.get("suggestion") or fd.get("vlm_value") or "").strip(), "pass", None
                    reviewer, decided_at = "", ""
                elif fd["state"] == "decided" and fd["decided"] and fd["decided"].get("corrected_value"):
                    d = fd["decided"]
                    value, source, decision_id = d["corrected_value"].strip(), d.get("source") or "human_typed", d["id"]
                    reviewer, decided_at = d.get("reviewer") or "", d.get("decided_at") or ""
                else:
                    reason = "unclear" if (fd["decided"] or {}).get("verdict") == "unclear" else "no_decision"
                    seen = (fd.get("suggestion") or fd.get("vlm_value") or "").strip()
                    gaps.append((sku, batch, cat, reason, v["filename"], seen))
                    continue
                if not value:
                    gaps.append((sku, batch, cat, "no_decision", v["filename"], ""))
                    continue
                if cat == "halal":
                    code = halal_code(value)
                    if code is None:
                        gaps.append((sku, batch, cat, "halal_unmapped", v["filename"], value))
                        continue
                    norm = code
                elif cat == "best_before":
                    norm, reason = best_before_norm(value)
                    if norm is None:
                        gaps.append((sku, batch, cat, reason, v["filename"], value))
                        continue
                else:
                    norm = _norm_value(value)
                rule = fd.get("rule_version") or R.RULE_VERSION
                if decision_id is None:
                    citation = f"{v['filename']} · stage 2 pass · rules {rule}"
                else:
                    citation = (f"{v['filename']} · decision {decision_id} · {reviewer} "
                                f"{_sgt(decided_at)} · rules {rule}")
                facts.append({"sku": sku, "batch": batch, "category": cat, "value_norm": norm,
                              "value_raw": value, "source_kind": source, "decision_id": decision_id,
                              "photo_file": v["filename"], "photo_hash": v["digest"],
                              "rule_version": rule, "reviewer": reviewer, "decided_at": decided_at,
                              "citation": citation})
    finally:
        conn.close()

    # Conflicts: the same (sku, batch, category) with different values from different photos.
    by_key: dict[tuple, set[str]] = {}
    for f in facts:
        by_key.setdefault((f["sku"], f["batch"], f["category"]), set()).add(f["value_norm"])
    conflict_keys = {k for k, vals in by_key.items() if len(vals) > 1}
    for f in facts:
        if (f["sku"], f["batch"], f["category"]) in conflict_keys:
            gaps.append((f["sku"], f["batch"], f["category"], "conflict", f["photo_file"], f["value_raw"]))
    facts = [f for f in facts if (f["sku"], f["batch"], f["category"]) not in conflict_keys]

    built_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    tmp = out.with_suffix(".tmp")
    if tmp.exists():
        tmp.unlink()
    tmp.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(tmp)
    db.executescript("""
        CREATE TABLE fact (sku TEXT NOT NULL, batch TEXT NOT NULL, category TEXT NOT NULL,
            value_norm TEXT NOT NULL, value_raw TEXT, source_kind TEXT NOT NULL, decision_id INTEGER,
            photo_file TEXT NOT NULL, photo_hash TEXT NOT NULL, rule_version TEXT, reviewer TEXT,
            decided_at TEXT, citation TEXT NOT NULL, built_at TEXT NOT NULL,
            PRIMARY KEY (sku, batch, category));
        CREATE TABLE gap (sku TEXT NOT NULL, batch TEXT NOT NULL, category TEXT NOT NULL, reason TEXT NOT NULL,
            photo_file TEXT, value_seen TEXT, built_at TEXT NOT NULL);
        CREATE TABLE build_log (built_at TEXT NOT NULL, rule_version TEXT NOT NULL, counts_json TEXT NOT NULL);
    """)
    db.executemany("INSERT INTO fact VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   [(f["sku"], f["batch"], f["category"], f["value_norm"], f["value_raw"], f["source_kind"],
                     f["decision_id"], f["photo_file"], f["photo_hash"], f["rule_version"], f["reviewer"],
                     f["decided_at"], f["citation"], built_at) for f in facts])
    db.executemany("INSERT INTO gap VALUES (?,?,?,?,?,?,?)", [(*g, built_at) for g in gaps])
    counts = {"photos": len(views), "facts": len(facts), "gaps": len(gaps), "conflicts": len(conflict_keys)}
    db.execute("INSERT INTO build_log VALUES (?,?,?)", (built_at, R.RULE_VERSION, json.dumps(counts)))
    db.commit()
    db.close()
    os.replace(tmp, out)
    return counts


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--store", type=Path, default=REPO / "db" / "product_labels.db")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    a = ap.parse_args(argv)
    counts = build(a.store, photo_dirs(), a.out)
    print(f"wrote {a.out}: {counts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
