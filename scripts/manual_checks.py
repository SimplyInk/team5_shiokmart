"""Record a human check of one label field against the photo it was made on.

Usage (from the repo root, shiokmart environment active):
    python scripts/manual_checks.py SM-1001 halal confirmed --reviewer "Name"
    python scripts/manual_checks.py SM-1006 halal corrected --value "not stated on the label" --reviewer "Name"
    python scripts/manual_checks.py SM-1046 halal unclear --reviewer "Name" --note "glare on the batch line"

The photo's SHA-256 is recorded with the check, so a replaced photo loses its check.
Checks are append-only: a later check is added, and the earlier one stays in the history.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import label_store  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sku")
    ap.add_argument("field", choices=label_store.CHECK_FIELDS)
    ap.add_argument("verdict", choices=["confirmed", "corrected", "unclear"])
    ap.add_argument("--reviewer", required=True)
    ap.add_argument("--value", help="the corrected value (required for 'corrected')")
    ap.add_argument("--note", default="")
    args = ap.parse_args(argv)

    photo = REPO / "data" / "images" / "product_labels" / f"label_{args.sku}.jpg"
    if not photo.is_file():
        print(f"No photo for {args.sku} at {photo}", file=sys.stderr)
        return 2
    digest = hashlib.sha256(photo.read_bytes()).hexdigest()
    conn = label_store.connect(label_store.default_db_path())
    try:
        label_store._touch_image(conn, photo.name, digest)
        conn.commit()
        check_id = label_store.record_manual_check(
            conn, sku=args.sku, filename=photo.name, file_hash=digest, field=args.field,
            verdict=args.verdict, reviewer=args.reviewer, corrected_value=args.value, note=args.note)
    except ValueError as exc:
        print(f"Not recorded: {exc}", file=sys.stderr)
        return 2
    finally:
        conn.close()
    print(f"Recorded check {check_id}: {args.sku} {args.field} {args.verdict} (photo {digest[:12]}...)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
