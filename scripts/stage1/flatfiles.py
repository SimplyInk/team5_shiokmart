"""Flat result files for stage 1, keyed by the photo's content hash.

Each OCR or VLM result is written once, to a file named after the SHA-256 of the photo it
was made from:
    outputs/stage1/ocr/<sha256>.json
    outputs/stage1/vlm/<sha256>.json

A result is therefore only ever found for the exact bytes it was made from. A replaced
photo has a new hash, so it has no file yet and gets a fresh run. Each file also carries
the photo's file name, so the SKU link is checked against the name as well as the content.

Writes go to a temporary name first and are then renamed, so a crash cannot leave a
half-written file that looks finished.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
STAGE1_OUT = REPO / "outputs" / "stage1"
SCHEMA = 1
KINDS = ("ocr", "vlm")


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def flat_path(kind: str, digest: str, root: Path = STAGE1_OUT) -> Path:
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise ValueError("digest must be a 64-character lowercase SHA-256")
    return root / kind / f"{digest}.json"


def write_atomic(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def write_result(kind: str, digest: str, payload: dict, root: Path = STAGE1_OUT) -> Path:
    body = {"schema": SCHEMA, "file_hash": digest, **payload}
    path = flat_path(kind, digest, root)
    write_atomic(path, body)
    return path


def read_result(kind: str, digest: str, root: Path = STAGE1_OUT) -> dict | None:
    path = flat_path(kind, digest, root)
    if not path.exists():
        return None
    body = json.loads(path.read_text(encoding="utf-8"))
    if body.get("schema") != SCHEMA or body.get("file_hash") != digest:
        raise ValueError(f"{path} does not match its schema or hash; delete it and rerun")
    return body
