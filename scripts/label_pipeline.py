"""Decide and run stage 1 (OCR and VLM) for label photos, using the manifest in the label store.

The rule, per photo in data/images/product_labels/:
- New file, or the hash differs from the manifest: run OCR and VLM. Old results stay in the history.
- Same hash and a stage is 'ok': skip that stage.
- Same hash and a stage is 'failed': do not retry automatically. Flag it for a person.
  A deliberate retry (retry_failed=True) runs it again.
- Pending: run it.
- A file no longer on disk: marked not present. Nothing is deleted, and no call is made.

The OCR and VLM steps are passed in as functions, so the rule can be tested without any API call.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import label_store


@dataclass
class Plan:
    ocr: list[str] = field(default_factory=list)
    vlm: list[str] = field(default_factory=list)
    flagged: list[tuple[str, str]] = field(default_factory=list)   # (filename, stage) that failed before
    missing: list[str] = field(default_factory=list)


def plan(files: dict[str, str], manifest: dict[str, dict], retry_failed: bool = False) -> Plan:
    out = Plan()
    for name, digest in sorted(files.items()):
        m = manifest.get(name)
        if m is None or m["file_hash"] != digest:
            out.ocr.append(name)
            out.vlm.append(name)
            continue
        for stage, todo, state in (("ocr", out.ocr, m["ocr_state"]), ("vlm", out.vlm, m["vlm_state"])):
            if state == "ok":
                continue
            if state == "failed" and not retry_failed:
                out.flagged.append((name, stage))
                continue
            todo.append(name)
    out.missing = sorted(n for n, m in manifest.items() if m["present"] and n not in files)
    return out


def hash_files(folder) -> dict[str, str]:
    from photo_dirs import photo_files
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in photo_files(folder)}


@dataclass
class Result:
    ocr_ok: int = 0
    ocr_failed: int = 0
    vlm_ok: int = 0
    vlm_failed: int = 0
    flagged: list[tuple[str, str]] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)


def run(conn, folder: Path, *,
        ocr_fn: Callable[[Path], dict],
        vlm_fn: Callable[[Path], dict],
        budget_check: Callable[[], None] = lambda: None,
        retry_failed: bool = False, do_ocr: bool = True, do_vlm: bool = True) -> Result:
    """ocr_fn and vlm_fn return {'ok': bool, ...}. For OCR: 'summary' and 'text'. For VLM: 'row',
    'error_type', 'model', 'input_tokens', 'output_tokens', 'est_cost_usd'.
    budget_check() runs before each VLM call and may raise to refuse it."""
    files = hash_files(folder)
    manifest = label_store.load_manifest(conn)
    p = plan(files, manifest, retry_failed)
    res = Result(flagged=p.flagged, missing=p.missing)

    for name in p.missing:
        m = manifest[name]
        label_store.save_manifest(conn, name, file_hash=m["file_hash"], present=0,
                                  ocr_state=m["ocr_state"], vlm_state=m["vlm_state"], flag=m["flag"])

    for name, digest in files.items():
        if name not in p.ocr and name not in p.vlm:
            continue
        m = manifest.get(name)
        if m is None or m["file_hash"] != digest:
            # new or changed photo: no earlier state applies to this content
            m = {"ocr_state": "pending", "vlm_state": "pending"}
        ocr_state, vlm_state = m["ocr_state"], m["vlm_state"]
        flag_parts = []
        if name in p.ocr and do_ocr:
            r = ocr_fn(folder / name)
            if r.get("ok"):
                label_store.record_ocr(conn, name, digest, status="ok", summary=r.get("summary"),
                                       text=r.get("text"), lines=r.get("lines"), threshold=r.get("threshold"))
                ocr_state = "ok"; res.ocr_ok += 1
            else:
                label_store.record_ocr(conn, name, digest, status="failed")
                ocr_state = "failed"; res.ocr_failed += 1; flag_parts.append("ocr failed")
        if name in p.vlm and do_vlm:
            budget_check()
            r = vlm_fn(folder / name)
            if r.get("ok"):
                label_store.record_vlm(conn, name, digest, model=r["model"], row=r.get("row"),
                                       input_tokens=r.get("input_tokens"), output_tokens=r.get("output_tokens"),
                                       est_cost_usd=r.get("est_cost_usd"))
                vlm_state = "ok"; res.vlm_ok += 1
            else:
                label_store.record_vlm(conn, name, digest, model=r.get("model", ""),
                                       error_type=r.get("error_type", "unknown"))
                vlm_state = "failed"; res.vlm_failed += 1; flag_parts.append("vlm failed")
        flag = "; ".join(flag_parts) or None
        if not flag and (ocr_state == "failed" or vlm_state == "failed"):
            flag = "stage failed earlier"
        label_store.save_manifest(conn, name, file_hash=digest, present=1,
                                  ocr_state=ocr_state, vlm_state=vlm_state, flag=flag)
    return res
