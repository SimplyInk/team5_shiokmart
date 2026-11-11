"""Load stage 1 flat files into the label store. The only stage 1 code that writes the store.

    python scripts/stage1/ingest.py                    # load finished results for the photos on disk
    python scripts/stage1/ingest.py --legacy outputs/label_extract.json
                                                       # also import VLM rows made before hashing

For each photo in data/images/product_labels/ it looks for outputs/stage1/{ocr,vlm}/<sha256>.json
for the photo's current content. A result is loaded only if its file name and hash match the
photo on disk now. Each result already in the store is skipped, so reruns add nothing twice.
A photo's OCR and VLM results are written one after the other, and the manifest is updated
at the end of each photo, so a crash leaves the store consistent up to the last completed photo.

Legacy import: rows from the earlier extraction (no hash in the file) are accepted only for a
photo whose modification time is before the legacy file's. This is weaker than a hash check,
since a photo changed before the run would also pass. Those rows are marked as legacy.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent / "ocr"))
import flatfiles  # noqa: E402
import label_store  # noqa: E402
import vlm_one  # noqa: E402  (config_root: one VLM folder per config)

REPO = HERE.parent.parent
from photo_dirs import photo_dirs, photo_files  # noqa: E402
LABELS = photo_dirs()


def _has_scan(conn, table: str, name: str, digest: str, status: str) -> bool:
    return conn.execute(f"SELECT 1 FROM {table} WHERE filename=? AND file_hash=? AND status=? LIMIT 1",
                        (name, digest, status)).fetchone() is not None


def _load_ocr(conn, name: str, digest: str, root: Path) -> str:
    result = flatfiles.read_result("ocr", digest, root)
    if result is None:
        return "pending"
    if result["status"] == "ok":
        if not label_store.ocr_done(conn, name, digest):
            label_store.record_ocr(conn, name, digest, status="ok", summary=result["summary"],
                                   text=result["text"], psm=result["psm"], lang=result["lang"],
                                   engine=result["engine"], lines=result["lines"],
                                   threshold=result["threshold"],
                                   tool_version=result.get("tool_version"))
        return "ok"
    if not _has_scan(conn, "ocr_scans", name, digest, "failed"):
        label_store.record_ocr(conn, name, digest, status="failed", psm=result.get("psm"),
                               lang=result.get("lang"), tool_version=result.get("tool_version"))
    return "failed"


def _has_vlm_scan(conn, name: str, digest: str, status: str, config_hash: str | None) -> bool:
    """A scan counts as stored only for the same photo, status and config. A new config is a new reading."""
    return conn.execute(
        "SELECT 1 FROM vlm_scans WHERE filename=? AND file_hash=? AND status=? "
        "AND config_hash IS ? LIMIT 1", (name, digest, status, config_hash)).fetchone() is not None


def _load_vlm(conn, name: str, digest: str, root: Path) -> str:
    """root is the VLM config folder (vlm_one.config_root). Each result carries its own config hash."""
    result = flatfiles.read_result("vlm", digest, root)
    if result is None:
        return "pending"
    config_hash = result.get("config_hash")  # None for legacy imports
    if result["status"] == "ok":
        if not _has_vlm_scan(conn, name, digest, "ok", config_hash):
            label_store.record_vlm(conn, name, digest, model=result["model"], row=result["row"],
                                   input_tokens=result.get("input_tokens"),
                                   output_tokens=result.get("output_tokens"),
                                   est_cost_usd=result.get("est_cost_usd"),
                                   config_hash=config_hash, temperature=result.get("temperature"))
        return "ok"
    if not _has_vlm_scan(conn, name, digest, "failed", config_hash):
        label_store.record_vlm(conn, name, digest, model=result.get("model", ""),
                               error_type=result.get("error_type", "unknown"),
                               config_hash=config_hash, temperature=result.get("temperature"))
    return "failed"


def _relative_to_repo(path: Path) -> str:
    """Path from the repository root, with forward slashes, so a citation opens on any machine.
    A photo outside the repository (for example in a test) is recorded by file name only."""
    try:
        return path.resolve().relative_to(REPO.resolve()).as_posix()
    except ValueError:
        return path.name


def ingest(conn, folder: Path = LABELS, root: Path = flatfiles.STAGE1_OUT) -> dict[str, int]:
    """Load every current photo's finished results. Returns counts of what the store now holds."""
    counts = {"ocr_ok": 0, "ocr_failed": 0, "ocr_pending": 0, "vlm_ok": 0, "vlm_failed": 0, "vlm_pending": 0}
    present = set()
    for path in photo_files(folder):
        name, digest = path.name, flatfiles.sha256_of(path)
        present.add(name)
        label_store.set_image_location(conn, name, digest, _relative_to_repo(path))
        ocr = _load_ocr(conn, name, digest, root)
        vlm = _load_vlm(conn, name, digest, vlm_one.config_root(root))
        counts[f"ocr_{ocr}"] += 1
        counts[f"vlm_{vlm}"] += 1
        flags = [f"{stage} failed" for stage, state in (("ocr", ocr), ("vlm", vlm)) if state == "failed"]
        label_store.save_manifest(conn, name, file_hash=digest, present=1, ocr_state=ocr, vlm_state=vlm,
                                  flag="; ".join(flags) or None)
    label_store.mark_missing(conn, present)
    return counts


def import_legacy(conn, legacy_json: Path, folder: Path = LABELS, root: Path = flatfiles.STAGE1_OUT) -> dict[str, int]:
    """Turn rows from the earlier extraction (no hash) into flat VLM files, for photos that
    were not modified after that file was written. Rows for a photo already in the flat files
    are left alone."""
    import extract_labels as ex  # noqa: E402  (imports nothing that calls the API)
    rows = json.loads(legacy_json.read_text(encoding="utf-8"))
    legacy_time = legacy_json.stat().st_mtime
    counts = {"imported": 0, "already": 0, "modified_after": 0, "no_photo": 0}
    for row in rows:
        name = row.get("source_file")
        photo = folder / name if name else None
        if photo is None or not photo.is_file():
            counts["no_photo"] += 1
            continue
        digest = flatfiles.sha256_of(photo)
        if flatfiles.read_result("vlm", digest, vlm_one.config_root(root)) is not None:
            counts["already"] += 1
            continue
        if photo.stat().st_mtime > legacy_time:
            counts["modified_after"] += 1
            continue
        body = {k: v for k, v in row.items() if k not in ("source_file", "file_hash", "status")}
        body["sku_check"] = ex.sku_check(body.get("sku"), Path(name).stem)
        # Legacy rows have no config hash: they were not made with the current config, so they are
        # stored as legacy and the current config reads the photo again.
        flatfiles.write_result("vlm", digest, {
            "filename": name, "status": "ok", "model": ex.MODEL, "row": body,
            "config_hash": None, "temperature": None,
            "legacy": True, "input_tokens": None, "output_tokens": None, "est_cost_usd": None,
            "note": f"imported from {legacy_json.name}; photo not modified after it was written"},
            vlm_one.config_root(root))
        counts["imported"] += 1
    return counts


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--legacy", type=Path, help="import VLM rows from an earlier label_extract.json first")
    args = ap.parse_args(argv)
    conn = label_store.connect(label_store.default_db_path())
    try:
        if args.legacy:
            print("legacy import:", import_legacy(conn, args.legacy))
        print("ingest:", ingest(conn))
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
