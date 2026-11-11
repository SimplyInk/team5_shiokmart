"""Stage 1 orchestrator: make the missing OCR and VLM flat files, load them into the store, export.

    python scripts/stage1/run.py                       # no calls: load finished results into the store, export to outputs/
    python scripts/stage1/run.py --dry-run             # show what would run; no calls, no writes
    python scripts/stage1/run.py --ocr                 # make missing OCR results (local, free), then load and export
    python scripts/stage1/run.py --vlm --confirm-spend # make missing VLM results (paid, budget checked per call), then load and export
    add --retry-failed to run again the photos whose earlier attempt failed

The pieces, each with one job:
  scripts/ocr/ocr_labels.py + scripts/stage1/ocr_one.py   one photo -> outputs/stage1/ocr/<sha256>.json
  scripts/stage1/vlm_one.py                               one photo -> outputs/stage1/vlm/<sha256>.json
  scripts/stage1/ingest.py                                flat files -> store (the only writer of stage 1 results)
  scripts/stage1/export.py                                 store -> outputs/ in the older formats

A photo that already has a finished result for its exact content is never called again.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent  # scripts/stage1
REPO = HERE.parent.parent  # repository root
sys.path.insert(0, str(HERE))  # flatfiles, ingest, export
sys.path.insert(0, str(HERE.parent))  # scripts/: label_store, spend_log, label_pipeline
sys.path.insert(0, str(HERE.parent / "ocr"))  # extract_labels, ocr_labels
import flatfiles  # noqa: E402
import ingest  # noqa: E402
import label_store  # noqa: E402
import spend_log  # noqa: E402
import export as stage1_export  # noqa: E402
import label_pipeline as lp  # noqa: E402  (hash_files)

from photo_dirs import photo_dirs, photo_files  # noqa: E402
LABELS = photo_dirs()


def needed(kind: str, folder: Path, retry_failed: bool) -> list[Path]:
    out = []
    for p in photo_files(folder):
        result = flatfiles.read_result(kind, flatfiles.sha256_of(p))
        if result is None or (result["status"] != "ok" and retry_failed):
            out.append(p)
    return out


def make_ocr(retry_failed: bool) -> tuple[int, int]:
    import ocr_one  # noqa: E402  (imports pytesseract; only loaded when OCR runs)
    ok = failed = 0
    for path in needed("ocr", LABELS, retry_failed):
        ocr_one.produce(path)
        result = flatfiles.read_result("ocr", flatfiles.sha256_of(path))
        succeeded = result is not None and result["status"] == "ok"
        ok, failed = ok + succeeded, failed + (not succeeded)
        print(f"OCR {path.name}: {'ok' if succeeded else 'failed'}")
    return ok, failed


def make_vlm(retry_failed: bool) -> dict[str, int]:
    from openai import OpenAI  # noqa: E402
    from dotenv import load_dotenv  # noqa: E402
    import extract_labels as ex  # noqa: E402
    load_dotenv()
    client = OpenAI()
    counts = {"ok": 0, "failed": 0, "skipped": 0}
    for path in needed("vlm", LABELS, retry_failed):
        try:
            counts[ex.produce(client, path, retry_failed=retry_failed)] += 1
        except spend_log.BudgetError as exc:
            print(f"STOP: {exc}")
            break
    return counts


def dry_run(retry_failed: bool) -> int:
    ocr_todo = needed("ocr", LABELS, retry_failed)
    vlm_todo = needed("vlm", LABELS, retry_failed)
    print(f"OCR would run on {len(ocr_todo)}: {', '.join(p.name for p in ocr_todo) or '-'}")
    print(f"VLM would run on {len(vlm_todo)}: {', '.join(p.name for p in vlm_todo) or '-'}")
    print("Dry run: nothing was called or written.")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ocr", action="store_true", help="make missing OCR results (free)")
    ap.add_argument("--vlm", action="store_true", help="make missing VLM results (paid)")
    ap.add_argument("--confirm-spend", action="store_true", help="required with --vlm")
    ap.add_argument("--retry-failed", action="store_true", help="run again the photos whose earlier attempt failed")
    ap.add_argument("--dry-run", action="store_true", help="show what would run, then stop")
    args = ap.parse_args(argv)

    if not photo_files(LABELS):
        print(f"No label photos in {LABELS}", file=sys.stderr)
        return 2
    if args.dry_run:
        return dry_run(args.retry_failed)
    if args.vlm and not args.confirm_spend:
        print("VLM makes paid calls. Re-run with --confirm-spend to proceed.", file=sys.stderr)
        return 2

    if args.ocr:
        ok, failed = make_ocr(args.retry_failed)
        print(f"OCR made: {ok} ok, {failed} failed")
    if args.vlm:
        counts = make_vlm(args.retry_failed)
        print(f"VLM made: {counts['ok']} ok, {counts['failed']} failed, {counts['skipped']} already done")

    conn = label_store.connect(label_store.default_db_path())
    try:
        loaded = ingest.ingest(conn, LABELS)
        print("loaded into store:", loaded)
        counts = stage1_export.export(conn, REPO / "outputs", lp.hash_files(LABELS))
    finally:
        conn.close()
    print(f"Exported to outputs/: {counts['ocr']} OCR labels, {counts['vlm']} VLM rows")
    if counts.get("vlm_kept"):
        print("WARNING: the store has no VLM rows, so outputs/label_extract.json was left unchanged.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
