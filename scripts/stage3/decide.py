"""Stage 3 decisions: what a person decided for each field of each photo.

Spec: .ai/ETL/stage3-spec.md. The AI analysis (stage 2, verification table) is read here, never
recomputed. A human cell has the veto: a typed value wins; an empty cell accepts the AI value only
when the AI status is 'pass' or 'ai_read'; anything else stays unresolved; 'unclear' is recorded.

Pure rules (decide_field, field_state, queue_sort_key) take plain dicts and need no database.
Store functions (photo_views, save_photo) read and write the label store through label_store.py.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))  # scripts/: label_store, flatfiles (via stage1)
sys.path.insert(0, str(HERE.parent / "stage1"))
sys.path.insert(0, str(HERE.parent / "stage2"))  # rules.py, verify.py
import flatfiles  # noqa: E402
import label_store  # noqa: E402
import rules as R  # noqa: E402
import verify as V  # noqa: E402

# Display order of the ten fields (spec section 3).
FIELDS = ("halal", "allergens_contains", "allergens_may_contain", "ingredients", "best_before",
          "storage", "product_name", "net_weight", "batch", "sku")
# Statuses where an empty human cell may accept the AI value (spec section 5).
ACCEPTABLE = ("pass", "ai_read")
# Severity for queue order: lower sorts first (spec section 4).
SEVERITY = {"conflict": 0, "expired": 0, "ambiguous": 1, "missing": 2, "low_conf": 2,
            "ai_read": 3, "unchecked": 3, "pass": 9}
SKU_RE = re.compile(r"(SMX?-\d+)")

# Pre-fill: only clean readings at or above this OCR word confidence (provisional, team decision 11 Nov).
SUGGEST_MIN_CONF = 80
# Never pre-filled and never confirmed by tick. Halal is a typed human decision; expiry depends on the batch.
TYPED_ONLY = ("halal", "best_before")
# Label words that may start a value on the label. Stripped before comparing or pre-filling.
LABEL_PREFIXES = {
    "best_before": ("best before", "use by", "bbd", "bb"),
    "allergens_contains": ("contains",),
    "allergens_may_contain": ("may contain",),
    "ingredients": ("ingredients", "ingredient"),
    "net_weight": ("net wt", "net weight", "net content"),
    "batch": ("batch",),
    "sku": ("sku",),
    "storage": ("storage",),
}
CONFIRM_SOURCE = "human_confirmed_suggestion"


# ---------------------------------------------------------------- pure rules

def ai_value(ai: dict) -> str | None:
    """The value the AI analysis chose: the VLM value when there is one, else the OCR evidence text."""
    for key in ("vlm_value", "ocr_value"):
        v = ai.get(key)
        if v is not None and str(v).strip():
            return str(v).strip()
    return None


def strip_label(field: str, value: str) -> str:
    """Remove a leading label word ('BEST BEFORE:', 'Contains:') so the value compares with the
    other reading. Matches only at the start of the value, longest label first, so 'May contain:'
    never loses its 'may' to the 'contains' rule. Leaves the value alone if nothing follows the label."""
    v = (value or "").strip()
    for prefix in sorted(LABEL_PREFIXES.get(field, ()), key=len, reverse=True):
        m = re.match(rf"{re.escape(prefix)}\s*[:\-]?\s*", v, re.I)
        if m and v[m.end():].strip():
            return v[m.end():].strip()
    return v


def suggestion(ai: dict) -> str | None:
    """The value to pre-fill in the Human cell, or None. Only for clean readings (stage 2 found them
    in agreement) at confidence SUGGEST_MIN_CONF or more, and never for TYPED_ONLY fields. The VLM
    wording is used, with the label word removed."""
    field = ai.get("field")
    if field in TYPED_ONLY or not ai.get("clean"):
        return None
    conf = ai.get("lowest_conf")
    if conf is None or conf < SUGGEST_MIN_CONF:
        return None
    value = strip_label(field, ai.get("vlm_value") or "")
    return value or None


def decide_field(ai: dict, typed: str | None, unclear: bool, confirm: bool = False) -> dict | None:
    """Return the check to write for one field, or None when the field stays unresolved.

    ai: {"status", "cls", "clean", "lowest_conf", "field", "vlm_value", "ocr_value"} from the verification table.
    typed: what the person typed in the human cell (the pre-filled suggestion counts as typed).
    unclear: the person marked the field unclear.
    confirm: the person ticked 'Confirm' on this field.

    Safety fields: an untouched suggestion is not recorded; it needs the tick. An empty cell is never
    accepted. Standard fields: an empty cell accepts the AI value for pass, ai_read or agreeing unchecked.
    """
    if unclear:
        return {"verdict": "unclear", "corrected_value": None, "source": "human_typed"}
    safety = ai.get("cls", "standard") == "safety"
    value = typed.strip() if typed is not None and typed.strip() else None
    sugg = suggestion(ai)
    if value and sugg and R.norm(value) == R.norm(sugg):
        if safety and not confirm:
            return None
        return {"verdict": "confirmed", "corrected_value": value, "source": CONFIRM_SOURCE}
    if value:
        aiv = ai_value(ai)
        if aiv and R.norm(value) == R.norm(aiv):
            return {"verdict": "confirmed", "corrected_value": value, "source": "human_typed"}
        return {"verdict": "corrected", "corrected_value": value, "source": "human_typed"}
    if confirm and sugg:
        return {"verdict": "confirmed", "corrected_value": sugg, "source": CONFIRM_SOURCE}
    if not safety and (ai.get("status") in ACCEPTABLE or (ai.get("status") == "unchecked" and ai.get("clean"))):
        accepted = ai_value(ai)
        if accepted:
            return {"verdict": "confirmed", "corrected_value": accepted, "source": "ai_accepted"}
    return None


def field_state(ai: dict, decided: dict | None) -> str:
    """'pass' (nothing to do), 'decided' (a current human decision stands), or 'open'.

    decided: the latest manual check for this photo and field, or None. A decision stops
    counting when the AI status has changed since it was made (spec section 8). Legacy checks
    have no recorded status and are kept."""
    status = ai.get("status")
    if status == "pass":
        return "pass"
    if decided is None:
        return "open"
    recorded = decided.get("ai_status")
    if recorded is not None and recorded != status:
        return "open"
    return "decided"


def queue_sort_key(photo: dict) -> tuple:
    """Safety fields first, then the most severe open status, then filename (spec section 4)."""
    open_fields = [f for f in photo["fields"].values() if f["state"] == "open"]
    if not open_fields:  # nothing left to decide: sorts after every photo that still has open fields
        return ((2, 9), photo["filename"])
    rank = min((0 if f["cls"] == "safety" else 1, SEVERITY.get(f["status"], 9)) for f in open_fields)
    return (rank, photo["filename"])


# ---------------------------------------------------------------- store reads

def _latest_checks(conn, digest: str) -> dict[str, dict]:
    """The latest manual check per rule field for this photo (any verdict)."""
    rows = conn.execute(
        "SELECT id, field, verdict, corrected_value, reviewer, decided_at, source, ai_status "
        "FROM manual_checks WHERE file_hash=? ORDER BY id DESC", (digest,)).fetchall()
    out: dict[str, dict] = {}
    for cid, field, verdict, corrected, reviewer, decided, source, ai_status in rows:
        for rule_field, names in V.CHECK_FIELD.items():
            if field in names and rule_field not in out:
                out[rule_field] = {"id": cid, "field": field, "verdict": verdict, "corrected_value": corrected,
                                   "reviewer": reviewer, "decided_at": decided, "source": source,
                                   "ai_status": ai_status}
    return out


def _latest_verification(conn, digest: str) -> dict[str, dict]:
    rows = conn.execute(
        "SELECT field, class, status, reason, ocr_value, vlm_value, lowest_conf, evidence_line_id, clean "
        "FROM verification WHERE file_hash=? AND rule_version=? ORDER BY id DESC",
        (digest, R.RULE_VERSION)).fetchall()
    out: dict[str, dict] = {}
    for field, cls, status, reason, ocr_v, vlm_v, lowest, line_id, clean in rows:
        if field not in out:
            out[field] = {"cls": cls, "status": status, "reason": reason, "ocr_value": ocr_v,
                          "vlm_value": vlm_v, "lowest_conf": lowest, "evidence_line_id": line_id,
                          "clean": bool(clean)}
    return out


def _ocr_text(conn, name: str, digest: str) -> list[str]:
    scan = conn.execute("SELECT id FROM ocr_scans WHERE filename=? AND file_hash=? AND status='ok' "
                        "ORDER BY id DESC LIMIT 1", (name, digest)).fetchone()
    if not scan:
        return []
    return [r[0] for r in conn.execute("SELECT text FROM ocr_lines WHERE scan_id=? ORDER BY line_no",
                                       (scan[0],)).fetchall()]


def _ocr_line_rows(conn, name: str, digest: str) -> dict[int, dict]:
    """Per-line confidence for the current OCR scan: line text, lowest and mean, and each word's confidence."""
    scan = conn.execute("SELECT id FROM ocr_scans WHERE filename=? AND file_hash=? AND status='ok' "
                        "ORDER BY id DESC LIMIT 1", (name, digest)).fetchone()
    if not scan:
        return {}
    out = {}
    for lid, text, min_c, mean_c, words_json in conn.execute(
            "SELECT id, text, min_conf, mean_conf, words_json FROM ocr_lines WHERE scan_id=? ORDER BY line_no",
            (scan[0],)).fetchall():
        words = [(w.get("text", ""), w.get("conf")) for w in json.loads(words_json or "[]")]
        out[lid] = {"text": text or "", "min": min_c, "mean": mean_c, "words": words}
    return out


def _vlm_row(conn, name: str, digest: str) -> dict | None:
    cols = list(V.VLM_COLUMNS)
    row = conn.execute(f"SELECT {', '.join(cols)} FROM vlm_scans WHERE filename=? AND file_hash=? "
                       "AND status='ok' AND config_hash=? ORDER BY id DESC LIMIT 1",
                       (name, digest, V.vlm_one.CONFIG_HASH)).fetchone()
    return dict(zip(cols, row)) if row else None


def _ocr_meta(conn, name: str, digest: str) -> dict | None:
    """Scan details for the metadata panel: engine, settings and confidence. No text."""
    row = conn.execute(
        "SELECT scanned_at, engine, psm, lang, mean_conf, min_word_conf, words_below_threshold, "
        "word_count, low_conf_threshold FROM ocr_scans WHERE filename=? AND file_hash=? AND status='ok' "
        "ORDER BY id DESC LIMIT 1", (name, digest)).fetchone()
    if not row:
        return None
    keys = ("scanned_at", "engine", "psm", "lang", "mean_conf", "min_word_conf",
            "words_below_threshold", "word_count", "low_conf_threshold")
    return dict(zip(keys, row))


def _vlm_meta(conn, name: str, digest: str) -> dict | None:
    """Scan details for the metadata panel: model, token use, verified flag and the scan's problems."""
    row = conn.execute(
        "SELECT id, scanned_at, model, sku_vision, sku_check, batch, verified, input_tokens, output_tokens, "
        "est_cost_usd FROM vlm_scans WHERE filename=? AND file_hash=? AND status='ok' AND config_hash=? "
        "ORDER BY id DESC LIMIT 1", (name, digest, V.vlm_one.CONFIG_HASH)).fetchone()
    if not row:
        return None
    scan_id = row[0]
    keys = ("scanned_at", "model", "sku_vision", "sku_check", "batch", "verified",
            "input_tokens", "output_tokens", "est_cost_usd")
    meta = dict(zip(keys, row[1:]))
    meta["problems"] = [r[0] for r in conn.execute(
        "SELECT problem FROM vlm_problems WHERE scan_id=?", (scan_id,)).fetchall()]
    return meta


def photo_views(conn, folder: Path, only_open: bool = True) -> list[dict]:
    """One dict per photo on disk: OCR lines, VLM values, AI analysis and the human state per field.

    Only photos whose current file hash has AI analysis for the current rule version are listed.
    only_open: return only photos with at least one open field, sorted for review."""
    views = []
    for path in sorted(folder.glob("*.jpg")):
        name, digest = path.name, flatfiles.sha256_of(path)
        ai = _latest_verification(conn, digest)
        if not ai:
            continue
        checks = _latest_checks(conn, digest)
        fields = {}
        for f in FIELDS:
            a = ai.get(f, {"cls": "standard", "status": "missing", "reason": "no analysis for this field",
                           "ocr_value": None, "vlm_value": None, "lowest_conf": None, "evidence_line_id": None})
            decided = checks.get(f)
            full = {**a, "field": f}
            state = field_state(a, decided)
            # A passed field needs nothing, so it is never pre-filled.
            fields[f] = {**full, "state": state, "decided": decided,
                         "suggestion": None if state == "pass" else suggestion(full)}
        view = {"filename": name, "digest": digest, "sku": _sku_from_name(name),
                "ocr_lines": _ocr_text(conn, name, digest), "vlm": _vlm_row(conn, name, digest),
                "line_rows": _ocr_line_rows(conn, name, digest),
                "ocr_meta": _ocr_meta(conn, name, digest), "vlm_meta": _vlm_meta(conn, name, digest),
                "fields": fields}
        view["open_count"] = sum(1 for f in fields.values() if f["state"] == "open")
        views.append(view)
    if only_open:
        views = [v for v in views if v["open_count"] > 0]
    return sorted(views, key=lambda v: v["filename"])  # filename order, so a photo is easy to find


def _sku_from_name(name: str) -> str:
    m = SKU_RE.search(name)
    return m.group(1) if m else ""


# ---------------------------------------------------------------- store writes

def save_photo(conn, view: dict, reviewer: str, inputs: dict[str, dict], folder: Path) -> list[int]:
    """Write the decisions for one photo. inputs: {field: {"typed": str|None, "unclear": bool}}.

    A field is written when the person typed or marked it, or when it is open and its cell is empty
    and the AI status allows acceptance. Nothing else is written. Refuses a stale photo: the file on
    disk must still have the hash the view was built from."""
    if not reviewer.strip():
        raise ValueError("a reviewer name is required")
    on_disk = folder / view["filename"]
    if not on_disk.exists() or flatfiles.sha256_of(on_disk) != view["digest"]:
        raise ValueError(f"{view['filename']} changed or is missing since the page was loaded; reload")
    ids = []
    for f in FIELDS:
        field = view["fields"][f]
        given = inputs.get(f, {})
        typed, unclear = given.get("typed"), bool(given.get("unclear"))
        confirm = bool(given.get("confirm")) and f not in TYPED_ONLY
        has_typed = bool(typed and typed.strip())
        if field["state"] == "pass" and not (has_typed or unclear):
            continue  # nothing to decide for a passed field
        if field["state"] == "decided" and not (has_typed or unclear or confirm):
            continue  # an empty cell on a decided field keeps the earlier decision
        if field["state"] == "decided" and not unclear and field["decided"]["verdict"] != "unclear" \
                and has_typed and field["decided"]["corrected_value"] is not None \
                and R.norm(typed) == R.norm(field["decided"]["corrected_value"]):
            continue  # same value as the latest decision: nothing new to record
        if field["state"] == "open" and not (has_typed or unclear or confirm) and field.get("cls") == "safety":
            continue  # safety fields are never decided by an empty cell
        decision = decide_field(field, typed, unclear, confirm)
        if decision is None:
            continue
        ids.append(label_store.record_manual_check(
            conn, sku=view["sku"], filename=view["filename"], file_hash=view["digest"], field=f,
            verdict=decision["verdict"], reviewer=reviewer, corrected_value=decision["corrected_value"],
            source=decision["source"], ai_status=field["status"]))
    return ids
