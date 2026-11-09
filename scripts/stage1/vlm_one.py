"""Read ONE label photo with gpt-4o-mini (course endpoint) and write the result to a flat file.

The one-photo counterpart of scripts/stage1/ocr_one.py. No batch loop, no default limit.
The batch runner is scripts/ocr/extract_labels.py (and scripts/stage1/run.py later).

Usage (from the repository root, shiokmart environment active):
    python scripts/stage1/vlm_one.py data/images/product_labels/label_SM-1001.jpg

Reads   the photo (bytes only; never written)
Writes  outputs/stage1/vlm/<sha256 of the photo>.json   (one file per photo content; never overwritten)
        docs/spend/<member>.jsonl                        (the paid call, via scripts/spend_log.py)

It does not write to the database. scripts/stage1/ingest.py loads these files into the store.

Configuration (.env, never committed):
    OPENAI_API_KEY   the team's course key (required)
    OPENAI_BASE_URL  leave unset for the default endpoint. If set, it must be a full
                     URL starting with https://; an empty value stops the run.

Cost: the call is checked against the budget first (budget.yaml) and recorded in the member's
spend log afterwards. The estimate uses the list price ($0.15 per 1M input tokens, $0.60 per 1M
output tokens). Check current pricing before a full run.

The output is a DRAFT. Check each row against its photo before using it, especially allergens.
Label text and model output are client data. Do not commit or paste it into shared logs.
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

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # flatfiles.py
sys.path.insert(0, str(HERE.parent))  # scripts/: spend_log.py
import flatfiles  # noqa: E402
import spend_log  # noqa: E402

MODEL = "gpt-4o-mini"
SCRIPT = "scripts/stage1/vlm_one.py"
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

# Temperature 0 asks the model for its most repeatable reading. The API does not promise
# identical output, so results are still stored with their settings.
TEMPERATURE = 0
RESPONSE_FORMAT = "json_object"  # forces valid JSON back
# Everything that changes the reading. Its hash is the config hash: a change to any of these
# (model, temperature, response format or prompt wording) gives a new hash, so every photo is read again.
CONFIG = {"model": MODEL, "temperature": TEMPERATURE, "response_format": RESPONSE_FORMAT, "prompt": PROMPT}
CONFIG_HASH = hashlib.sha256(json.dumps(CONFIG, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def config_root(root: Path) -> Path:
    """Folder for results made with the current config. Each config has its own folder, so
    old readings are kept and never overwritten by a new config."""
    return Path(root) / f"cfg-{CONFIG_HASH[:12]}"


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
        temperature=TEMPERATURE,
        response_format={"type": RESPONSE_FORMAT},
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
    A result made with a different config (prompt, model, temperature) is not skipped: the photo is read again.
    Raises spend_log.BudgetError before any call if the budget would be exceeded.
    """
    root = config_root(root)  # results for the current config only
    digest = flatfiles.sha256_of(path)
    existing = flatfiles.read_result("vlm", digest, root)
    current = existing is not None and existing.get("config_hash") == CONFIG_HASH
    if current and (existing["status"] == "ok" or not retry_failed):
        return "skipped"
    spend_log.check_budget(RESERVE_USD)
    try:
        row, t_in, t_out = read_label(client, path)
    except Exception as exc:  # graceful: record the failure, keep going
        # The failed call may still have been billed, so the reservation is counted.
        spend_log.record(SCRIPT, labels=1, input_tokens=0, output_tokens=0, est_cost=RESERVE_USD,
                         note=f"failed: {path.name}")
        flatfiles.write_result("vlm", digest, {
            "filename": path.name, "status": "failed", "model": MODEL, "config_hash": CONFIG_HASH,
            "temperature": TEMPERATURE, "error_type": type(exc).__name__,
            "est_cost_usd": str(RESERVE_USD)}, root)
        return "failed"

    cost = spend_log.cost_usd(t_in, t_out)
    spend_log.record(SCRIPT, labels=1, input_tokens=t_in, output_tokens=t_out, est_cost=cost,
                     note=f"stage 1: {path.name}")
    row["sku_check"] = sku_check(row.get("sku"), Path(path.name).stem)
    row["problems"] = checks(row)
    row["verified"] = False  # a human sets this to True after checking the photo
    flatfiles.write_result("vlm", digest, {
        "filename": path.name, "status": "ok", "model": MODEL, "row": row,
        "config_hash": CONFIG_HASH, "temperature": TEMPERATURE,
        "input_tokens": t_in, "output_tokens": t_out,
        "est_cost_usd": str(cost.quantize(Decimal("0.0001")))}, root)
    print("done:", path.name, row["problems"] or "")
    return "ok"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("photo", type=Path, help="one label photo")
    args = ap.parse_args(argv)

    from dotenv import load_dotenv  # noqa: E402
    from openai import OpenAI  # noqa: E402

    load_dotenv()  # loads OPENAI_API_KEY from .env
    client = OpenAI()
    print(produce(client, args.photo))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
