"""OCR one label photo with Tesseract and write the result to a flat file. No database access.

Usage (from the repository root):
    python scripts/stage1/ocr_one.py data/images/product_labels/label_SM-1001.jpg

Writes  outputs/stage1/ocr/<sha256 of the photo>.json
Local only, no API cost. The database is written later by scripts/stage1/ingest.py.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "ocr"))
import flatfiles  # noqa: E402
import ocr_labels  # noqa: E402  (ocr_one, group_lines, PSM, LANG, LOW_CONF)


def tool_version() -> str | None:
    """Version of the tesseract program that will read the photo, e.g. '5.5.3'. None if it cannot be read."""
    try:
        import pytesseract
        return str(pytesseract.get_tesseract_version())
    except Exception:
        return None


def produce(path: Path, root: Path = flatfiles.STAGE1_OUT) -> Path:
    """Run OCR on one photo and write its flat file. An OCR error is written as a failed
    result, so the batch carries on and the failure is visible to the ingester."""
    digest = flatfiles.sha256_of(path)
    base = {"filename": path.name, "engine": "tesseract", "tool_version": tool_version(),
            "psm": ocr_labels.PSM, "lang": ocr_labels.LANG, "threshold": ocr_labels.LOW_CONF}
    try:
        text, words = ocr_labels.ocr_one(path)
    except Exception as exc:  # honest failure: record the error type, not the message
        return flatfiles.write_result("ocr", digest, {**base, "status": "failed",
                                                      "error_type": type(exc).__name__}, root)
    confs = [w["conf"] for w in words]
    summary = {
        "words": len(words),
        "mean_confidence": round(sum(confs) / len(confs), 1) if confs else None,
        "min_word_confidence": min(confs) if confs else None,
        "words_below_threshold": sum(1 for c in confs if c < ocr_labels.LOW_CONF),
    }
    return flatfiles.write_result("ocr", digest, {
        **base, "status": "ok", "summary": summary, "text": text,
        "lines": ocr_labels.group_lines(words),
    }, root)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("photo", type=Path)
    args = ap.parse_args(argv)
    out = produce(args.photo)
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
