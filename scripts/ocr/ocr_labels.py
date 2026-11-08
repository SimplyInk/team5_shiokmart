"""OCR the product label photos with Tesseract (local, no paid API).

Reads   data/images/product_labels/label_<SKU>.jpg
Writes  data/images/product_labels/.ocr-tesseract/label_<SKU>.txt   (raw OCR text)
        data/images/product_labels/.ocr-tesseract/label_<SKU>.lines.json (each line, its words and confidence)
        data/images/product_labels/.ocr-tesseract/index.json         (per-label confidence summary)

Usage (from the repository root):
    conda run -n shiokmart python scripts/ocr_labels.py

or, with the environment active:
    conda activate shiokmart
    python scripts/ocr_labels.py

What it does:
- Reads every label_*.jpg and writes one .txt and one .lines.json per label, plus index.json.
- Each line gives its text, min_conf (the lowest word, used for checks) and mean_conf, with its words inside.
- Overwrites the files in .ocr-tesseract/ on each run, so re-running is safe.
- Prints one line per SKU and lists labels with any word below 60 confidence. The checks use each line's lowest word confidence (min_conf), not the label average.
- Needs no API key: Tesseract runs locally, within the course endpoint rule.
- Does not print OCR text, to keep client data out of logs.

Label text is client data. The output folder sits under data/, which is git-ignored.
Do not print OCR text to shared logs or commit it.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytesseract
from PIL import Image

REPO = Path(__file__).resolve().parent.parent.parent  # scripts/ocr/ -> repo root
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # label_store.py and spend_log.py live in scripts/
import label_store  # noqa: E402

SRC = REPO / "data" / "images" / "product_labels"
OUT = SRC / ".ocr-tesseract"
DB_PATH = label_store.default_db_path()  # global store, also written by extract_labels.py
PSM = 6  # assume a single uniform block of text, which suits a product label
LANG = "eng"


LOW_CONF = 60  # Tesseract scores words 0-100; below this, a word needs a photo check


def ocr_one(path: Path) -> tuple[str, list[dict]]:
    """Return the raw text and every recognised word with its confidence."""
    img = Image.open(path).convert("L")  # greyscale helps with the coloured headers
    text = pytesseract.image_to_string(img, lang=LANG, config=f"--psm {PSM}")
    data = pytesseract.image_to_data(
        img, lang=LANG, config=f"--psm {PSM}", output_type=pytesseract.Output.DICT
    )
    words = [
        {
            "text": t,
            "conf": float(c),
            "block": int(bn), "par": int(pn), "line": int(ln),
        }
        for c, t, bn, pn, ln in zip(
            data["conf"], data["text"], data["block_num"], data["par_num"], data["line_num"]
        )
        if t.strip() and float(c) >= 0
    ]
    return text, words


def group_lines(words: list[dict]) -> list[dict]:
    """Group words into lines (same block, paragraph and line number), with line confidence."""
    grouped: dict[tuple[int, int, int], list[dict]] = {}
    for w in words:
        grouped.setdefault((w["block"], w["par"], w["line"]), []).append({"text": w["text"], "conf": w["conf"]})
    out = []
    for (block, par, line), line_words in grouped.items():
        confs = [w["conf"] for w in line_words]
        # Key order matters for reading: position, then summary, then the words
        out.append({
            "block": block, "par": par, "line": line,
            "text": " ".join(w["text"] for w in line_words),
            "min_conf": round(min(confs), 1),
            "mean_conf": round(sum(confs) / len(confs), 1),
            "words": line_words,
        })
    return out


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}


def list_images(folder: Path) -> list[Path]:
    """Every image file directly in the folder, whatever its name. Sorted for a stable order."""
    return sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES)


def main() -> int:
    images = list_images(SRC)
    if not images:
        print(f"No image files found in {SRC}", file=sys.stderr)
        return 1

    OUT.mkdir(exist_ok=True)
    conn = label_store.connect(DB_PATH)
    index_path = OUT / "index.json"
    previous = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else {}
    index = {}
    skipped = 0
    for path in images:
        key = path.stem  # the file name without extension; no prefix or SKU format is assumed
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if label_store.ocr_done(conn, path.name, digest):
            skipped += 1
            # keep the earlier summary for an unchanged image, so a rerun does not wipe index.json
            if previous.get(key, {}).get("file_hash") == digest:
                index[key] = previous[key]
            print(f"{key}: already OCR'd, same content; skipped")
            continue
        try:
            text, words = ocr_one(path)
        except Exception as exc:  # graceful: record the failure, keep going
            label_store.record_ocr(conn, path.name, digest, status="failed", psm=PSM, lang=LANG)
            print(f"{key}: OCR failed ({type(exc).__name__})")
            continue
        confs = [w["conf"] for w in words]
        mean_conf = sum(confs) / len(confs) if confs else 0.0
        min_conf = min(confs) if confs else 0.0
        (OUT / f"{key}.txt").write_text(text, encoding="utf-8")
        lines = group_lines(words)
        # One line per object (human-readable), with its words inside
        body = ",\n".join(json.dumps(l, ensure_ascii=False) for l in lines)
        (OUT / f"{key}.lines.json").write_text(
            '{\n"file": ' + json.dumps(path.name) + ',\n"lines": [\n' + body + "\n]\n}\n", encoding="utf-8"
        )
        index[key] = {
            "source_image": path.name,
            "file_hash": digest,
            "mean_confidence": round(mean_conf, 1),
            "min_word_confidence": round(min_conf, 1),
            "words_below_threshold": sum(c < LOW_CONF for c in confs),
            "words": len(words),
            "chars": len(text),
        }
        label_store.record_ocr(
            conn, path.name, digest, status="ok", psm=PSM, lang=LANG,
            summary={"mean_confidence": index[key]["mean_confidence"],
                     "min_word_confidence": index[key]["min_word_confidence"],
                     "words_below_threshold": index[key]["words_below_threshold"],
                     "words": index[key]["words"]},
            text=text,
        )
        print(f"{key}: {len(words)} words, mean {mean_conf:.1f}, lowest word {min_conf:.1f}")

    conn.close()
    index_path.write_text(json.dumps(index, indent=2), encoding="utf-8")
    flagged = [k for k, v in index.items() if v["words_below_threshold"]]
    print(f"Done: {len(index)} read, {skipped} skipped. Images with words below {LOW_CONF}: {flagged or 'none'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
