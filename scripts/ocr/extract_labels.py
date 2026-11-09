"""Read label photos with gpt-4o-mini (course endpoint) and write each result to a flat file.

The output is a DRAFT. Check each row against its photo before using it,
especially allergens.

Reads   data/images/product_labels/label_<SKU>.jpg
Writes  outputs/stage1/vlm/<sha256 of the photo>.json   (one file per photo content; never overwritten)
        docs/spend/<member>.jsonl                        (each paid call, via scripts/spend_log.py)

It does not write to the database. scripts/stage1/ingest.py loads these files into the store.

Usage (from the repository root, shiokmart environment active):
    python scripts/ocr/extract_labels.py --limit 1    # first pending label (a cheap test)
    python scripts/ocr/extract_labels.py --limit 0    # all pending labels
    python scripts/ocr/extract_labels.py --file data/images/product_labels/label_SM-1001.jpg

"Pending" means no finished result exists yet for that exact photo content, so a rerun
skips photos that are already done and costs nothing for them.

Configuration (.env, never committed):
    OPENAI_API_KEY   the team's course key (required)
    OPENAI_BASE_URL  leave unset for the default endpoint. If set, it must be a full
                     URL starting with https://; an empty value stops the run.

Cost: each paid call is checked against the budget first (budget.yaml) and recorded in the
member's spend log afterwards. The printed estimate uses the list price ($0.15 per 1M input
tokens, $0.60 per 1M output tokens). Check current pricing before a full run.

Label text and model output are client data. Do not commit or paste it into shared logs.
"""
from __future__ import annotations

import argparse
import base64
import json
import re
import sys
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))  # scripts/: spend_log.py
sys.path.insert(0, str(HERE.parent / "stage1"))  # flatfiles.py
import flatfiles  # noqa: E402
import spend_log  # noqa: E402

REPO = HERE.parent.parent
LABELS = REPO / "data" / "images" / "product_labels"
MODEL = "gpt-4o-mini"
SCRIPT = "scripts/ocr/extract_labels.py"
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


def produce(client, path: Path, root: Path = flatfiles.STAGE1_OUT, retry_failed: bool = False) -> str:
    """Make one photo's VLM result, unless a result for this exact content already exists.

    Returns 'skipped' (no call), 'ok', or 'failed'. A failed call is written as a failed result,
    so it is visible to the ingester. A failed result is retried only with retry_failed=True.
    Raises spend_log.BudgetError before any call if the budget would be exceeded.
    """
    digest = flatfiles.sha256_of(path)
    existing = flatfiles.read_result("vlm", digest, root)
    if existing is not None and (existing["status"] == "ok" or not retry_failed):
        return "skipped"
    spend_log.check_budget(RESERVE_USD)
    try:
        row, t_in, t_out = read_label(client, path)
    except Exception as exc:  # graceful: record the failure, keep going
        # The failed call may still have been billed, so the reservation is counted.
        spend_log.record(SCRIPT, labels=1, input_tokens=0, output_tokens=0, est_cost=RESERVE_USD,
                         note=f"failed: {path.name}")
        flatfiles.write_result("vlm", digest, {
            "filename": path.name, "status": "failed", "model": MODEL,
            "error_type": type(exc).__name__, "est_cost_usd": str(RESERVE_USD)}, root)
        return "failed"

    cost = spend_log.cost_usd(t_in, t_out)
    spend_log.record(SCRIPT, labels=1, input_tokens=t_in, output_tokens=t_out, est_cost=cost,
                     note=f"stage 1: {path.name}")
    row["sku_check"] = sku_check(row.get("sku"), Path(path.name).stem)
    row["problems"] = checks(row)
    row["verified"] = False  # a human sets this to True after checking the photo
    flatfiles.write_result("vlm", digest, {
        "filename": path.name, "status": "ok", "model": MODEL, "row": row,
        "input_tokens": t_in, "output_tokens": t_out,
        "est_cost_usd": str(cost.quantize(Decimal("0.0001")))}, root)
    print("done:", path.name, row["problems"] or "")
    return "ok"


def pending(labels_dir: Path, root: Path = flatfiles.STAGE1_OUT) -> list[Path]:
    """Photos with no finished VLM result for their current content, in SKU order."""
    out = []
    for p in sorted(labels_dir.glob("*.jpg")):
        existing = flatfiles.read_result("vlm", flatfiles.sha256_of(p), root)
        if existing is None or existing.get("status") != "ok":
            out.append(p)
    return out


def run(client, labels_dir: Path, limit: int, root: Path = flatfiles.STAGE1_OUT) -> dict:
    """Batch mode. Each photo is handled on its own: one failure never stops the batch."""
    todo = pending(labels_dir, root)
    if limit > 0:
        todo = todo[:limit]
    counts = {"ok": 0, "failed": 0, "skipped": 0}
    for path in todo:
        try:
            counts[produce(client, path, root)] += 1
        except spend_log.BudgetError as exc:
            print(f"STOP: {exc}")
            break
    print(f"VLM: {counts['ok']} ok, {counts['failed']} failed, {counts['skipped']} already done")
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read product label photos with gpt-4o-mini.")
    parser.add_argument("--limit", type=int, default=3,
                        help="how many pending labels to read, in SKU order; 0 means all (default: 3)")
    parser.add_argument("--file", type=Path, help="read one photo instead of a batch")
    args = parser.parse_args(argv)

    from dotenv import load_dotenv
    from openai import OpenAI

    load_dotenv()  # loads OPENAI_API_KEY from .env
    client = OpenAI()
    if args.file:
        print(produce(client, args.file))
        return 0
    run(client, LABELS, args.limit)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
