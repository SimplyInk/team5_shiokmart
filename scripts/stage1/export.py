"""Export the current stage 1 results from the label store to outputs/, in the formats the older scripts used.

Written after each stage 1 run, so outputs/ and the store always show the same results:
  outputs/ocr-tesseract/label_<stem>.txt         OCR text (latest successful scan per current photo)
  outputs/ocr-tesseract/label_<stem>.lines.json  lines and words with confidence
  outputs/ocr-tesseract/index.json               per-label confidence summary
  outputs/label_extract.json                     VLM rows (latest successful scan per current photo)

Whale's outputs/label_checked.json is never written here.
Files are written to a temporary name and then replaced, so a crash cannot leave a half-written file.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

VLM_FIELDS = ["sku_vision", "sku_check", "product_name", "net_weight", "ingredients", "allergens_contains",
              "allergens_may_contain", "halal_status", "best_before", "batch", "storage"]


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def export(conn, outdir: Path, current: dict[str, str]) -> dict[str, int]:
    """current maps each photo file name to the hash of the file on disk now. Only results for
    exactly that content are exported, so a photo changed since its last scan is left out."""
    ocr_dir = outdir / "ocr-tesseract"
    counts = {"ocr": 0, "vlm": 0}
    ocr_rows = [r for r in conn.execute(
        """SELECT s.id, s.filename, s.file_hash, s.text, s.mean_conf, s.min_word_conf,
                  s.words_below_threshold, s.word_count
           FROM ocr_scans s
           WHERE s.status='ok'
             AND s.id = (SELECT MAX(id) FROM ocr_scans t WHERE t.filename=s.filename AND t.status='ok')
           ORDER BY s.filename""").fetchall() if current.get(r[1]) == r[2]]
    index = {}
    for sid, name, digest, text, mean, low, below, words in ocr_rows:
        stem = name.removesuffix(".jpg")
        from photo_dirs import sku_from_name
        sku = sku_from_name(name) or stem
        lines = []
        for lid, block, par, line, ltext, lmin, lmean, wj in conn.execute(
                "SELECT id, block, par, line, text, min_conf, mean_conf, words_json FROM ocr_lines "
                "WHERE scan_id=? ORDER BY line_no", (sid,)):
            lines.append({"block": block, "par": par, "line": line, "text": ltext,
                          "min_conf": lmin, "mean_conf": lmean, "words": json.loads(wj or "[]")})
        _write(ocr_dir / f"{stem}.txt", text or "")
        _write(ocr_dir / f"{stem}.lines.json",
               json.dumps({"sku": sku, "lines": lines}, indent=2, ensure_ascii=False) + "\n")
        index[stem] = {"source_image": name, "file_hash": digest, "mean_confidence": mean,
                       "min_word_confidence": low, "words_below_threshold": below,
                       "words": words, "chars": len(text or "")}
        counts["ocr"] += 1
    _write(ocr_dir / "index.json", json.dumps(index, indent=2) + "\n")

    vlm_rows = [r for r in conn.execute(
        f"""SELECT v.filename, v.file_hash, {", ".join("v." + f for f in VLM_FIELDS)}, v.model, v.scanned_at,
                  v.id, v.verified
            FROM vlm_scans v
            WHERE v.status='ok'
              AND v.id = (SELECT MAX(id) FROM vlm_scans t WHERE t.filename=v.filename AND t.status='ok')
            ORDER BY v.filename""").fetchall() if current.get(r[0]) == r[1]]
    extract = []
    for r in vlm_rows:
        name = r[0]
        row = dict(zip(VLM_FIELDS, r[2:2 + len(VLM_FIELDS)]))
        row.update({"source_file": name, "model": r[2 + len(VLM_FIELDS)], "scanned_at": r[3 + len(VLM_FIELDS)]})
        # Drafts stay drafts: verified is 0 until a person sets it, and problems travel with the row.
        row["verified"] = bool(r[5 + len(VLM_FIELDS)])
        row["problems"] = [p for (p,) in conn.execute(
            "SELECT problem FROM vlm_problems WHERE scan_id=? ORDER BY rowid", (r[4 + len(VLM_FIELDS)],))]
        extract.append(row)
    # Guard: never replace a non-empty file with an empty list. An empty store (no VLM rows yet)
    # must not wipe rows written by an earlier run, such as the legacy extraction.
    extract_path = outdir / "label_extract.json"
    if not extract and _has_rows(extract_path):
        counts["vlm_kept"] = 1
    else:
        _write(extract_path, json.dumps(extract, indent=2, ensure_ascii=False) + "\n")
    counts["vlm"] = len(extract)
    return counts


def _has_rows(path: Path) -> bool:
    """True if the file exists and holds a non-empty JSON list. Unreadable files count as
    having rows, so they are never overwritten silently."""
    if not path.exists():
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return True
    return not isinstance(data, list) or len(data) > 0
