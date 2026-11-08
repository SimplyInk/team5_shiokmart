"""Decide which label photos need a human check, by comparing the two readings.

Reads   data/images/product_labels/.ocr-tesseract/label_<SKU>.lines.json (lines, words, confidence)
        data/images/product_labels/.vlm-gpt-4o-mini/label_checked.json
Writes  data/images/product_labels/.review/review_queue.json
Reads   data/images/product_labels/.review/manual_flags.json (optional, human-added flags)

This script never decides a label is correct. It only says "check this photo, because
the two readings disagree, a safety word is missing from the OCR, or a date is ambiguous".
A label with no flags is consistent between the two methods, not verified.

Checks, for safety-critical fields only:
  - net weight: the VLM number and "g" must appear in the OCR text, and the line holding
    the weight must have a lowest word confidence >= LOW_CONF.
  - halal: the VLM and OCR must give the same category (CERTIFIED, NOT_CERTIFIED,
    NON_HALAL, NONE). CERTIFIED needs the word "halal" or "MUIS" in the OCR text, because
    the stamp is a graphic and OCR often misses it; if it is missing, the label is flagged.
    Any halal claim is also flagged if the halal line's lowest word confidence is below LOW_CONF.
  - allergens: every allergen named by the VLM must appear in the OCR text.
  - best before: the date must be in a known format, must appear in the OCR text, and
    DD/MM/YY dates where both parts are 12 or less are flagged as ambiguous.
  - SKU: the VLM sku must match the file name.

Usage (from the repository root, no API calls, no cost):
    python scripts/verify_labels.py
"""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

# REPO = Path(__file__).resolve().parent.parent
REPO = Path(__file__).resolve().parent.parent.parent
LABELS = REPO / "data" / "images" / "product_labels"
OCR_DIR = LABELS / ".ocr-tesseract"
VLM_FILE = LABELS / ".vlm-gpt-4o-mini" / "label_checked.json"
REVIEW_DIR = LABELS / ".review"
QUEUE_FILE = REVIEW_DIR / "review_queue.json"

LOW_CONF = 60  # Tesseract confidence (0-100); a line whose lowest word is below this is not trusted
ALLERGENS = [
    "gluten", "wheat", "crustacean", "prawn", "shellfish", "fish", "milk", "egg",
    "soy", "peanut", "nuts", "sesame", "pork", "mollusc", "sulphite",
]
MONTHS = "Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec"


def norm(text: str) -> str:
    text = text.lower().replace("–", "-").replace("—", "-")
    return re.sub(r"\s+", " ", text)


def halal_category(text: str) -> str:
    t = norm(text)
    if re.search(r"non[\s-]*halal", t):
        return "NON_HALAL"
    if re.search(r"not\s+certified", t):
        return "NOT_CERTIFIED"
    if re.search(r"certified|muis|halal", t):
        return "CERTIFIED"
    return "NONE"


def vlm_halal_category(value: str | None) -> str:
    if not value:
        return "NONE"
    return halal_category(value)


def line_min_conf(lines: list[dict], pattern: str) -> float | None:
    """Lowest line confidence among lines whose text matches the pattern, or None."""
    hits = [l["min_conf"] for l in lines if re.search(pattern, l["text"], re.I)]
    return min(hits) if hits else None


def check_label(sku: str, vlm: dict, ocr_text: str, words: list[dict], lines: list[dict]) -> list[dict]:
    flags = []
    text = norm(ocr_text)
    compact = re.sub(r"\s+", "", text)

    if vlm.get("sku") != sku:
        flags.append({"field": "sku", "reason": f"VLM sku {vlm.get('sku')!r} does not match file name"})

    # net weight
    m = re.search(r"(\d+)\s*g\b", str(vlm.get("net_weight") or ""), re.I)
    if not m:
        flags.append({"field": "net_weight", "reason": "VLM net weight missing or not in grams"})
    else:
        number = m.group(1)
        if not re.search(rf"\b{number}\s*g\b", text) and f"{number}g" not in compact:
            flags.append({"field": "net_weight", "reason": f"{number}g not found in OCR text"})
        else:
            conf = line_min_conf(lines, rf"\b{number}\s*g\b")
            if conf is not None and conf < LOW_CONF:
                flags.append({"field": "net_weight", "reason": f"lowest OCR confidence on the weight line is {conf:.0f}"})

    # halal
    # Read both VLM fields: the status line and the allergen line can each state the halal position
    v_cat = vlm_halal_category(f"{vlm.get('halal_status') or ''} {vlm.get('allergens_contains') or ''}")
    o_cat = halal_category(ocr_text)
    if v_cat != o_cat:
        flags.append({"field": "halal", "reason": f"VLM says {v_cat}, OCR says {o_cat}"})
    elif v_cat == "CERTIFIED":
        # The MUIS stamp is a graphic, so OCR may not show it; flag when no word backs it up
        if not re.search(r"halal|muis", text):
            flags.append({"field": "halal", "reason": "certified halal per VLM, but no halal or MUIS text in OCR"})
    if v_cat != "NONE":
        conf = line_min_conf(lines, r"halal|certified|muis")
        if conf is not None and conf < LOW_CONF:
            flags.append({"field": "halal", "reason": f"lowest OCR confidence on the halal line is {conf:.0f}"})
    if v_cat == "NONE":
        if re.search(r"halal", text):
            flags.append({"field": "halal", "reason": "OCR mentions halal but VLM says no halal statement"})

    # allergens
    contains = str(vlm.get("allergens_contains") or "").lower()
    for allergen in ALLERGENS:
        if allergen in contains and allergen not in text:
            flags.append({"field": "allergens", "reason": f"'{allergen}' named by VLM, not found in OCR text"})

    # best before
    bb = str(vlm.get("best_before") or "")
    if re.fullmatch(r"\d{2}/\d{4}", bb) or re.fullmatch(rf"\d{{1,2}} (?:{MONTHS}) \d{{4}}", bb):
        date_ok = True
        ambiguous = False
    elif re.fullmatch(r"\d{2}/\d{2}/\d{2}", bb):
        date_ok = True
        a, b, _ = (int(x) for x in bb.split("/"))
        ambiguous = a <= 12 and b <= 12
    else:
        date_ok = False
        ambiguous = False
    if not date_ok:
        flags.append({"field": "best_before", "reason": f"unknown date format {bb!r}"})
    else:
        if ambiguous:
            flags.append({"field": "best_before", "reason": f"{bb} could be DD/MM or MM/DD"})
        digits = re.findall(r"\d+", bb)
        if digits and not all(d in text for d in digits):
            flags.append({"field": "best_before", "reason": f"date {bb} not fully found in OCR text"})

    return flags


def main() -> int:
    if not VLM_FILE.exists():
        print(f"Missing {VLM_FILE}", file=sys.stderr)
        return 1
    vlm_rows = {r["sku"]: r for r in json.loads(VLM_FILE.read_text(encoding="utf-8"))}

    labels = {}
    for vlm_sku, vlm in sorted(vlm_rows.items()):
        txt = OCR_DIR / f"label_{vlm_sku}.txt"
        lines_file = OCR_DIR / f"label_{vlm_sku}.lines.json"
        if not txt.exists() or not lines_file.exists():
            labels[vlm_sku] = {"needs_review": True, "flags": [{"field": "ocr", "reason": "no OCR output"}]}
            continue
        lines = json.loads(lines_file.read_text(encoding="utf-8"))["lines"]
        words = [w for l in lines for w in l["words"]]
        flags = check_label(vlm_sku, vlm, txt.read_text(encoding="utf-8"), words, lines)
        labels[vlm_sku] = {"needs_review": bool(flags), "flags": flags}

    # Manual flags (e.g. a conflict found in another source) survive re-runs
    manual_file = REVIEW_DIR / "manual_flags.json"
    if manual_file.exists():
        for sku, extra in json.loads(manual_file.read_text(encoding="utf-8")).items():
            entry = labels.setdefault(sku, {"needs_review": False, "flags": []})
            entry["flags"].extend(extra)
            entry["needs_review"] = True

    flagged = [s for s, v in labels.items() if v["needs_review"]]
    queue = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "rules": {"low_conf": LOW_CONF, "allergen_keywords": ALLERGENS},
        "summary": {"labels": len(labels), "needs_review": len(flagged), "consistent": len(labels) - len(flagged)},
        "labels": labels,
    }
    REVIEW_DIR.mkdir(exist_ok=True)
    QUEUE_FILE.write_text(json.dumps(queue, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"{len(labels)} labels: {len(flagged)} need a photo check, {len(labels) - len(flagged)} consistent.")
    print(f"Queue written to {QUEUE_FILE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
