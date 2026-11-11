"""Stage 2 run: apply the rules (rules.py) to the stored readings and write the verification table.

    python scripts/stage2/verify.py                          # today's date as the check date
    python scripts/stage2/verify.py --check-date 2026-11-09  # a fixed date, repeatable

Reads   the store: ocr_scans, ocr_lines, vlm_scans (current config only), manual_checks
        data/images/product_labels/ (hashes only, read only)
Writes  the store: verification table (one row per photo and field; a rerun with the same
        check date and rule version adds nothing)
        outputs/stage2/summary.md (counts, the review queue, the comparison with manual checks)

It never calls an API and never writes manual_checks.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # rules.py
sys.path.insert(0, str(HERE.parent))  # scripts/: label_store
sys.path.insert(0, str(HERE.parent / "stage1"))  # flatfiles, vlm_one
import rules as R  # noqa: E402
import flatfiles  # noqa: E402
import label_store  # noqa: E402
import vlm_one  # noqa: E402

REPO = HERE.parent.parent
from photo_dirs import photo_dirs, photo_files, sku_from_name  # noqa: E402
LABELS = photo_dirs()
OUT = REPO / "outputs" / "stage2"

# The manual-check field names that clear each rule field (spec 6, D2). Legacy names come
# first; stage 3 writes the rule-field names. Each safety field maps to the names that can clear it.
CHECK_FIELD = {"halal": ("halal",), "best_before": ("best_before", "expiry"),
               "ingredients": ("ingredients",), "storage": ("storage",),
               "allergens_contains": ("allergens_contains", "allergens"),
               "allergens_may_contain": ("allergens_may_contain", "allergens"),
               "product_name": ("product_name",), "net_weight": ("net_weight",),
               "batch": ("batch",), "sku": ("sku",)}
CLEARING_VERDICTS = ("confirmed", "corrected")
VLM_COLUMNS = ("halal_status", "best_before", "storage", "ingredients", "allergens_contains",
               "allergens_may_contain", "product_name", "net_weight", "batch", "sku_check", "sku_vision")


def load_lines(conn, scan_id: int) -> list[R.Line]:
    rows = conn.execute("SELECT id, text, min_conf, words_json FROM ocr_lines WHERE scan_id=? ORDER BY line_no",
                        (scan_id,)).fetchall()
    out = []
    for i, t, m, wj in rows:
        words = tuple((w.get("text", ""), w.get("conf")) for w in json.loads(wj or "[]"))
        out.append(R.Line(i, t or "", m, words))
    return out


def latest_ocr(conn, name: str, digest: str):
    row = conn.execute("SELECT id FROM ocr_scans WHERE filename=? AND file_hash=? AND status='ok' "
                       "ORDER BY id DESC LIMIT 1", (name, digest)).fetchone()
    return row[0] if row else None


def latest_vlm(conn, name: str, digest: str) -> dict | None:
    cols = ", ".join(VLM_COLUMNS)
    row = conn.execute(f"SELECT {cols} FROM vlm_scans WHERE filename=? AND file_hash=? AND status='ok' "
                       "AND config_hash=? ORDER BY id DESC LIMIT 1",
                       (name, digest, vlm_one.CONFIG_HASH)).fetchone()
    return dict(zip(VLM_COLUMNS, row)) if row else None


def evaluate(lines: list[R.Line], vlm: dict | None, check_date: date, threshold: int = R.DEFAULT_THRESHOLD,
             file_sku: str | None = None, vocab=None) -> dict:
    v = vlm or {}
    return {
        "halal": R.halal(lines, v.get("halal_status"), threshold),
        "allergens_contains": R.allergens(lines, v.get("allergens_contains"), "contains", threshold),
        "allergens_may_contain": R.allergens(lines, v.get("allergens_may_contain"), "may_contain", threshold),
        "ingredients": R.ingredients(lines, v.get("ingredients"), threshold, vocab=vocab),
        "best_before": R.best_before(lines, v.get("best_before"), check_date, threshold),
        "storage": R.storage(lines, v.get("storage"), v.get("product_name"), threshold),
        "product_name": R.product_name(lines, v.get("product_name"), threshold),
        "net_weight": R.net_weight(lines, v.get("net_weight"), threshold),
        "batch": R.batch(lines, v.get("batch"), threshold),
        "sku": R.sku(v.get("sku_check"), v.get("sku_vision"), lines, file_sku),
    }


def cleared_by(conn, digest: str, rule_field: str):
    """The current human check for this photo and field, if any: (verdict, corrected_value, reviewer, decided_at)."""
    names = CHECK_FIELD.get(rule_field)
    if names is None:
        return None
    marks = ", ".join("?" * len(names))
    row = conn.execute(
        f"SELECT verdict, corrected_value, reviewer, decided_at FROM manual_checks "
        f"WHERE file_hash=? AND field IN ({marks}) AND verdict IN (?, ?) ORDER BY id DESC LIMIT 1",
        (digest, *names, *CLEARING_VERDICTS)).fetchone()
    return row


def write_rows(conn, name: str, digest: str, results: dict, check_date: date, checked_at: str) -> int:
    before = conn.total_changes
    with conn:
        for field, res in results.items():
            conn.execute(
                "INSERT OR IGNORE INTO verification (file_hash, filename, field, class, status, reason, ocr_value, "
                "vlm_value, lowest_conf, evidence_line_id, check_date, rule_version, checked_at, clean) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (digest, name, field, res.cls, res.status, res.reason, res.ocr_value, res.vlm_value,
                 res.lowest_conf, res.evidence_line_id, check_date.isoformat(), R.RULE_VERSION, checked_at,
                 int(res.clean)))
    return conn.total_changes - before


def agrees(res: R.Result, verdict: str, corrected: str | None) -> bool:
    """Does stage 2's reading agree with a human check?"""
    if verdict == "confirmed":
        # 'expired' is a fact derived from a correct date, so a confirmed date that has passed still agrees.
        # 'missing' is ambiguous here: the check records only the verdict, not the value confirmed (see notes).
        return res.status not in ("conflict", "missing", "ambiguous")
    if verdict == "corrected":
        want = R.norm(corrected)
        seen = {R.norm(res.ocr_value), R.norm(res.vlm_value)} - {""}
        return any(want and (want == s or want in s or s in want) for s in seen)
    return True


def model_vocab(conn) -> frozenset:
    """Ingredient vocabulary: the seed plus the words of the model's ingredient and product-name values
    (the model's readings are cleaner than raw OCR, so they seed it). Built once per run."""
    import vocab as VC
    rows = conn.execute("SELECT ingredients, product_name FROM vlm_scans WHERE status='ok'").fetchall()
    texts = [t for row in rows for t in row if t]
    return VC.build_vocab(texts)


def run(conn, folder: Path, check_date: date, out_dir: Path | None = OUT) -> dict:
    checked_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    vocab = model_vocab(conn)
    photos = {}
    written = 0
    for path in photo_files(folder):
        name, digest = path.name, flatfiles.sha256_of(path)
        scan = latest_ocr(conn, name, digest)
        lines = load_lines(conn, scan) if scan else []
        vlm = latest_vlm(conn, name, digest)
        results = evaluate(lines, vlm, check_date, file_sku=sku_from_name(name), vocab=vocab)
        written += write_rows(conn, name, digest, results, check_date, checked_at)
        photos[name] = {"digest": digest, "results": results, "scan": scan, "vlm": vlm}

    summary = build_summary(conn, photos, check_date, checked_at)
    summary["rows_written"] = written
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "summary.md").write_text(summary["text"], encoding="utf-8")
    return summary


def build_summary(conn, photos: dict, check_date: date, checked_at: str) -> dict:
    lines_out = [f"# Stage 2 summary", "",
                 f"- check date: {check_date.isoformat()}",
                 f"- rule version: {R.RULE_VERSION}",
                 f"- run at: {checked_at}",
                 f"- photos: {len(photos)}", ""]
    queue = []
    counts: dict[str, dict[str, int]] = {}
    for name, p in photos.items():
        for field, res in p["results"].items():
            counts.setdefault(field, {})
            counts[field][res.status] = counts[field].get(res.status, 0) + 1
            clear = cleared_by(conn, p["digest"], field)
            if R.needs_attention(res, cleared=clear is not None):
                queue.append((name, field, res.status, res.reason, res.evidence_line_id))

    lines_out += ["## Counts by field and status", ""]
    for field in counts:
        parts = ", ".join(f"{s} {n}" for s, n in sorted(counts[field].items()))
        lines_out.append(f"- {field}: {parts}")
    lines_out += ["", f"## Review queue: {len(queue)} field readings need a person", ""]
    for name, field, status, reason, line_id in sorted(queue):
        lines_out.append(f"- {name} | {field} | {status} | {reason} (line {line_id})")

    comparison = []
    checks = conn.execute("SELECT id, sku, filename, file_hash, field, verdict, corrected_value, reviewer, decided_at "
                          "FROM manual_checks ORDER BY id").fetchall()
    for cid, sku, name, digest, field, verdict, corrected, reviewer, decided in checks:
        p = photos.get(name)
        if p is None or p["digest"] != digest:
            comparison.append(f"- check {cid} ({name}, {field}): photo no longer matches, not compared")
            continue
        rule_fields = [f for f, names in CHECK_FIELD.items() if field in names]
        for rf in rule_fields:
            res = p["results"][rf]
            ok = agrees(res, verdict, corrected)
            mark = "agrees" if ok else "DISAGREES"
            comparison.append(f"- check {cid} ({name}, {field} -> {rf}, {verdict}"
                              f"{' -> ' + corrected if corrected else ''}, {reviewer} {decided[:10]}): "
                              f"{mark}; stage 2 says {res.status}: {res.reason}")
    lines_out += ["", f"## Comparison with manual checks ({len(checks)})", ""] + comparison
    text = "\n".join(lines_out) + "\n"
    return {"text": text, "queue": len(queue), "checks": len(checks),
            "disagreements": sum(1 for c in comparison if "DISAGREES" in c)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check-date", type=date.fromisoformat, default=date.today(),
                    help="reference date for expiry, YYYY-MM-DD (default: today)")
    ap.add_argument("--db", type=Path, default=None, help="store path (default: the label store)")
    ap.add_argument("--out", type=Path, default=OUT, help="where summary.md goes")
    args = ap.parse_args(argv)
    conn = label_store.connect(args.db or label_store.default_db_path())
    try:
        summary = run(conn, LABELS, args.check_date, args.out)
    finally:
        conn.close()
    print(summary["text"])
    print(f"rows written: {summary['rows_written']} (0 means this check date was already run)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
