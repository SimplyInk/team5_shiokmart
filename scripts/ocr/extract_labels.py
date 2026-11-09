"""Batch runner for the VLM step: reads pending label photos one at a time with vlm_one.py.

The one-photo logic lives in scripts/stage1/vlm_one.py. This file only chooses which photos
to run, in SKU order, and calls produce() for each. The names below are re-exported so that
existing imports (ingest, stage1/run.py, tests) keep working.

Reads   data/images/product_labels/label_<SKU>.jpg
Writes  outputs/stage1/vlm/<sha256 of the photo>.json   (via vlm_one.produce)

Usage (from the repository root, shiokmart environment active):
    python scripts/ocr/extract_labels.py --limit 1    # first pending label (a cheap test)
    python scripts/ocr/extract_labels.py --limit 0    # all pending labels
    python scripts/ocr/extract_labels.py --file data/images/product_labels/label_SM-1001.jpg
    (--file reads one photo; prefer scripts/stage1/vlm_one.py for that)

"Pending" means no finished result exists yet for that exact photo content, so a rerun
skips photos that are already done and costs nothing for them.

Default --limit is 3. Use --limit 0 for all pending labels.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))  # scripts/: spend_log.py
sys.path.insert(0, str(HERE.parent / "stage1"))  # flatfiles.py, vlm_one.py
import flatfiles  # noqa: E402
import spend_log  # noqa: E402
import vlm_one  # noqa: E402
from vlm_one import (  # noqa: E402,F401  (re-exported; see module docstring)
    DATE_FORMATS, MODEL, PROMPT, RESERVE_USD, checks, produce, read_label, sku_check,
)

REPO = HERE.parent.parent
LABELS = REPO / "data" / "images" / "product_labels"


def pending(labels_dir: Path, root: Path = flatfiles.STAGE1_OUT) -> list[Path]:
    """Photos with no finished VLM result for their current content, in SKU order."""
    out = []
    for p in sorted(labels_dir.glob("*.jpg")):
        existing = flatfiles.read_result("vlm", flatfiles.sha256_of(p), vlm_one.config_root(root))
        done = existing is not None and existing.get("status") == "ok" and existing.get("config_hash") == vlm_one.CONFIG_HASH
        if not done:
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
    parser = argparse.ArgumentParser(description="Read product label photos with gpt-4o-mini, in batch.")
    parser.add_argument("--limit", type=int, default=3,
                        help="how many pending labels to read, in SKU order; 0 means all (default: 3)")
    parser.add_argument("--file", type=Path, help="read one photo instead of a batch")
    args = parser.parse_args(argv)

    from dotenv import load_dotenv  # noqa: E402
    from openai import OpenAI  # noqa: E402

    load_dotenv()  # loads OPENAI_API_KEY from .env
    client = OpenAI()
    if args.file:
        print(produce(client, args.file))
        return 0
    run(client, LABELS, args.limit)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
