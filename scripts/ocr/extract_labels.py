"""Read label photos with gpt-4o-mini, save the fields to JSON and to the SQLite label store.

The output is a DRAFT. Check each row against its photo before using it,
especially allergens.

Reads   data/images/product_labels/*.jpg
Writes  outputs/label_extract.json  (this run's rows, for human checking; overwritten each run)
        db/product_labels.db        (global store: scans keyed by filename + SHA-256; only new or changed files are read)
        docs/spend/<member>.jsonl   (this run's spend, via scripts/spend_log.py)

Usage (from the repository root):
    python scripts/extract_labels.py --limit 3     # default: first 3 pending labels
    python scripts/extract_labels.py --limit 0     # all pending labels
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
import sys
from decimal import Decimal
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent  # scripts/ocr/ -> repo root
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # label_store.py and spend_log.py live in scripts/
import label_store  # noqa: E402
import spend_log  # noqa: E402

LABELS = REPO / "data" / "images" / "product_labels"
OUT_JSON = REPO / "outputs" / "label_extract.json"
DB_PATH = label_store.default_db_path()
MODEL = "gpt-4o-mini"
SCRIPT = "scripts/extract_labels.py"
# Worst case per label (about 25k input tokens plus output). Checked before each paid call.
RESERVE_USD = Decimal("0.01")

# "Exactly as printed" and "null" stop the model from tidying or guessing.
# Dates stay as printed (some are month-only, like 04/2027), so we can audit them later.
PROMPT = (
    "Read this product label. Return JSON with these keys: product_name, net_weight, "
    "ingredients, allergens_contains, allergens_may_contain, halal_status, best_before, "
    "batch, sku, storage. Copy the text exactly as printed. Use null if a field is missing."
)
DATE_FORMATS = r"(\d{2}/)?\d{2}/\d{4}|\d{1,2} [A-Z][a-z]{2} \d{4}|\d{2}/\d{2}/\d{2}"


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sku_check(sku: object, stem: str) -> str:
    """Compare the SKU read from the label with the file name, as a whole token.

    This is only a first check. A later step matches against the catalogue, which handles
    SM-/SMX- aliases. 'SM-12' does not match inside 'label_SM-123'. Never raises.
    """
    if not isinstance(sku, str) or not sku.strip():
        return "missing"
    pattern = rf"(?<![A-Za-z0-9]){re.escape(sku.strip())}(?![A-Za-z0-9])"
    return "ok" if re.search(pattern, stem) else "not_in_filename"


def checks(row: dict) -> list[str]:
    problems = []
    if row["sku_check"] == "missing":
        problems.append("sku is missing")
    elif row["sku_check"] == "not_in_filename":
        problems.append("sku does not match file name")
    if not re.fullmatch(DATE_FORMATS, str(row.get("best_before"))):
        problems.append("best_before is missing or in an unknown format")
    if not row.get("allergens_contains"):
        problems.append("allergens_contains is empty")
    return problems


def read_label(client, path: Path) -> tuple[dict, int, int]:
    """One paid call. Returns the parsed fields and the token counts."""
    # The API takes images as text inside the request, so encode the file as base64.
    image = base64.b64encode(path.read_bytes()).decode()
    reply = client.chat.completions.create(
        model=MODEL,
        response_format={"type": "json_object"},  # forces valid JSON back
        messages=[{"role": "user", "content": [
            {"type": "text", "text": PROMPT},
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image}"}},
        ]}],
    )
    row = json.loads(reply.choices[0].message.content)
    if not isinstance(row, dict):
        raise ValueError("model did not return a JSON object")
    return row, reply.usage.prompt_tokens, reply.usage.completion_tokens


def run(client, labels_dir: Path, db_path: Path, out_json: Path, limit: int) -> dict:
    """Process pending labels. Each label is handled on its own: one failure never stops the batch."""
    files = sorted(labels_dir.glob("*.jpg"))
    hashes = {p.name: sha256_of(p) for p in files}
    conn = label_store.connect(db_path)
    gone = label_store.mark_missing(conn, set(hashes))
    todo = label_store.pending(conn, hashes)
    if limit > 0:
        todo = todo[:limit]

    results, total_in, total_out, total_cost, paid_calls = [], 0, 0, Decimal(0), 0
    for name in todo:
        try:
            spend_log.check_budget(RESERVE_USD)
        except spend_log.BudgetError as exc:
            print(f"STOP: {exc}")
            break
        paid_calls += 1
        try:
            row, t_in, t_out = read_label(client, labels_dir / name)
        except Exception as exc:  # graceful: record the failure, keep going
            # The failed call may still have been billed, so the reservation is counted.
            total_cost += RESERVE_USD
            label_store.record_vlm(conn, name, hashes[name], model=MODEL, error_type=type(exc).__name__,
                                   est_cost_usd=str(RESERVE_USD))
            results.append({"source_file": name, "file_hash": hashes[name], "status": "failed",
                            "error_type": type(exc).__name__})
            print(f"failed: {name} ({type(exc).__name__})")
            continue

        cost = spend_log.cost_usd(t_in, t_out)
        total_in += t_in
        total_out += t_out
        total_cost += cost
        row["source_file"] = name
        row["file_hash"] = hashes[name]
        row["sku_check"] = sku_check(row.get("sku"), Path(name).stem)
        row["problems"] = checks(row)
        row["status"] = "ok"
        row["verified"] = False  # a human sets this to True after checking the photo
        label_store.record_vlm(conn, name, hashes[name], model=MODEL, row=row, input_tokens=t_in,
                               output_tokens=t_out, est_cost_usd=str(cost.quantize(Decimal("0.0001"))))
        results.append(row)
        print("done:", name, row["problems"] or "")

    conn.close()
    if paid_calls:
        spend_log.record(SCRIPT, labels=paid_calls, input_tokens=total_in, output_tokens=total_out,
                         est_cost=total_cost, note=f"{len(todo)} pending, {len(gone)} missing on disk")
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"tokens: {total_in} in, {total_out} out, about US${total_cost:.4f}")
    if gone:
        print(f"not on disk any more (marked missing, not deleted): {gone}")
    return {"read": len(results), "gone": gone, "cost": total_cost}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read product label photos with gpt-4o-mini.")
    parser.add_argument("--limit", type=int, default=3,
                        help="how many pending labels to read, in SKU order; 0 means all (default: 3)")
    args = parser.parse_args(argv)

    from dotenv import load_dotenv
    from openai import OpenAI

    load_dotenv()  # loads OPENAI_API_KEY from .env
    run(OpenAI(), LABELS, DB_PATH, OUT_JSON, args.limit)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
