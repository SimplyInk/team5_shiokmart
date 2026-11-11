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
# Pre-fill is best effort for every field (11 Nov 2026). Halal and best before get the same tick as the rest.
# Label words that may start a value on the label. Stripped before comparing or pre-filling.
LABEL_PREFIXES = {
    "best_before": ("best before", "use by", "bbd", "bb"),
    "allergens_contains": ("contains",),
    "allergens_may_contain": ("may contain",),
    "ingredients": ("ingredients", "ingredient"),
    "net_weight": ("net wt", "net weight", "net content"),
    "batch": ("batch no", "batch number", "batch no.", "batch", "lot no", "lot"),
    "sku": ("sku",),
    "storage": ("storage",),
}
CONFIRM_SOURCE = "human_confirmed_suggestion"
NO_HALAL_TEXT = "No halal certification on label"
LABEL_NAMES = {"halal": "Halal", "allergens_contains": "Allergens: contains",
               "allergens_may_contain": "Allergens: may contain", "ingredients": "Ingredients",
               "best_before": "Best before", "storage": "Storage", "product_name": "Product name",
               "net_weight": "Net weight", "batch": "Batch", "sku": "SKU"}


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
        # Each word of the label may be separated by any run of spaces, line breaks, hyphens, dots or
        # underscores ('NET-WEIGHT', 'net  weight', 'NET\nWEIGHT'), and may end with a dot ('no.').
        words = [re.escape(w) for w in prefix.split()]
        pattern = r"[\s\-._]*".join(words) + r"\.?\s*[:\-]?\s*"
        m = re.match(pattern, v, re.I)
        if m and v[m.end():].strip():
            return v[m.end():].strip()
    return v


# Words that name a field on the label. They are removed from both readings before comparing.
LABEL_WORDS = {"storage", "net", "weight", "wt", "batch", "sku", "ingredients", "ingredient", "contains",
               "may", "best", "before", "use", "by", "halal", "certified", "content", "keep", "store"}
# List fields: an item the OCR line has and the VLM lacks is kept in the pre-fill (greedy), and flagged.
LIST_FIELDS = ("ingredients", "allergens_contains", "allergens_may_contain")


def _items(text: str) -> list[str]:
    return [p.strip() for p in re.split(r",|;|\.|\band\b", text, flags=re.I) if p.strip()]


def _words(text: str) -> set[str]:
    return {t for t in R.norm(text).split() if t and t not in LABEL_WORDS}


def suggestion_info(ai: dict) -> dict | None:
    """Best-effort pre-fill for one field, with what the two readings disagree on.

    Label words are removed from both readings first, so 'Storage:', 'NET WEIGHT:', 'BATCH:' and 'SKU'
    never count as differences. For list fields the pre-fill keeps the bigger set: an item only the
    OCR line has (for example 'egg') is added to the pre-fill and listed in differs. For single
    values the VLM wording is kept, and only a VLM word missing from the OCR line is a difference
    (extra words on the OCR line, such as an SKU beside a batch, are ignored).

    exact is True only when stage 2 found the readings in agreement, nothing differs, and the lowest
    word confidence is at least SUGGEST_MIN_CONF (or unknown)."""
    field = ai.get("field")
    vlm_text = strip_label(field, ai.get("vlm_value") or "")
    if not vlm_text and field == "halal":
        # No mark read by OCR or the model: suggest the spec's wording for that case. Never exact, since
        # OCR can miss a mark (SM-1004), so the reviewer checks the photo (added 11 Nov 2026).
        return {"value": NO_HALAL_TEXT, "missing": [], "exact": False, "conf": None,
                "note": "no halal mark read by OCR or the model. Check the photo for a MUIS mark"}
    if not vlm_text:
        return None
    ocr_text = strip_label(field, ai.get("ocr_value") or "")
    vlm_words, ocr_words = _words(vlm_text), _words(ocr_text)
    missing = sorted(vlm_words - ocr_words) if ocr_words else []
    if field not in LIST_FIELDS and ocr_text:
        # Spacing differs between the readings ('350 g' vs '350g'): the same value, not a difference.
        if R.norm(vlm_text).replace(" ", "") in R.norm(ocr_text).replace(" ", ""):
            missing = []
    extra: list[str] = []
    value = vlm_text
    if field in LIST_FIELDS and ocr_words:
        vlm_keys = {" ".join(R.norm(i).split()) for i in _items(vlm_text)}
        extra_items = [i for i in _items(ocr_text) if " ".join(R.norm(i).split()) not in vlm_keys]
        extra = sorted(ocr_words - vlm_words)
        if extra_items:
            value = ", ".join(_items(vlm_text) + extra_items)
    conf = ai.get("lowest_conf")
    confident = conf is None or conf >= SUGGEST_MIN_CONF
    differs = missing + [w for w in extra if w not in missing]
    exact = bool(ai.get("clean")) and not differs and confident
    return {"value": value, "missing": differs, "exact": exact, "conf": conf}


def suggestion(ai: dict) -> str | None:
    info = suggestion_info(ai)
    return info["value"] if info else None


def decide_field(ai: dict, typed: str | None) -> dict:
    """The check to write for one field from what the Human cell holds (11 Nov 2026).

    An empty cell is unclear. A value equal to the pre-filled suggestion is recorded as a confirmed
    suggestion; any other value is recorded as typed (confirmed when it matches the AI value,
    corrected when it differs). Passed fields are decided by save_photo, not here.
    """
    value = (typed or "").strip()
    if not value:
        return {"verdict": "unclear", "corrected_value": None, "source": "human_typed"}
    info = suggestion_info(ai)
    sugg = info["value"] if info else None
    if sugg and R.norm(value) == R.norm(sugg):
        return {"verdict": "confirmed", "corrected_value": value, "source": CONFIRM_SOURCE}
    aiv = ai_value(ai)
    if aiv and R.norm(value) == R.norm(aiv):
        return {"verdict": "confirmed", "corrected_value": value, "source": "human_typed"}
    return {"verdict": "corrected", "corrected_value": value, "source": "human_typed"}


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
    if decided.get("verdict") == "unclear":
        return "open"  # unclear stays in the queue until someone records a value (added 11 Nov 2026)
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


def _history(conn, digest: str) -> dict[str, list[dict]]:
    """Every manual check for this photo, newest first, per rule field. Append-only, so nothing is lost."""
    out: dict[str, list[dict]] = {}
    rows = conn.execute(
        "SELECT id, field, verdict, corrected_value, reviewer, decided_at, source FROM manual_checks "
        "WHERE file_hash=? ORDER BY id DESC", (digest,)).fetchall()
    for cid, field, verdict, corrected, reviewer, decided, source in rows:
        for rule_field, names in V.CHECK_FIELD.items():
            if field in names:
                out.setdefault(rule_field, []).append({"id": cid, "verdict": verdict,
                                                       "corrected_value": corrected, "reviewer": reviewer,
                                                       "decided_at": decided, "source": source})
                break
    return out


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
                         "suggestion": suggestion(full), "suggestion_info": suggestion_info(full)}
        view = {"filename": name, "digest": digest, "sku": _sku_from_name(name),
                "ocr_lines": _ocr_text(conn, name, digest), "vlm": _vlm_row(conn, name, digest),
                "line_rows": _ocr_line_rows(conn, name, digest), "history": _history(conn, digest),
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

def _typed(given) -> str:
    """The Human cell's text. Accepts the plain string or the older {'typed': ...} form."""
    if isinstance(given, dict):
        given = given.get("typed")
    return (given or "").strip()


def save_photo(conn, view: dict, reviewer: str, inputs: dict, folder: Path) -> list[int]:
    """Write the decisions for one photo, all at once (Save is the decision). inputs: {field: text}.

    Per field: a value is recorded; an empty cell is recorded as unclear, so a field nobody read
    stays in the queue. A passed field is recorded only when it is edited. A field whose cell still
    shows its latest decision records nothing. Nothing is written if the photo changed on disk."""
    if not reviewer.strip():
        raise ValueError("a reviewer name is required")
    on_disk = folder / view["filename"]
    if not on_disk.exists() or flatfiles.sha256_of(on_disk) != view["digest"]:
        raise ValueError(f"{view['filename']} changed or is missing since the page was loaded; reload")
    ids = []
    for f in FIELDS:
        field = view["fields"][f]
        typed = _typed(inputs.get(f))
        info = field.get("suggestion_info")
        same_as_suggestion = bool(typed and info and R.norm(typed) == R.norm(info["value"]))
        decided = field.get("decided")
        if field["state"] == "pass" and not (typed and not same_as_suggestion):
            continue  # a passed field needs nothing unless it is edited
        if decided and decided["verdict"] != "unclear" and decided["corrected_value"] is not None \
                and typed and R.norm(typed) == R.norm(decided["corrected_value"]):
            continue  # same value as the latest decision: nothing new to record
        if decided and decided["verdict"] == "unclear" and not typed:
            continue  # still unclear: nothing new to record
        decision = decide_field(field, typed)
        ids.append(label_store.record_manual_check(
            conn, sku=view["sku"], filename=view["filename"], file_hash=view["digest"], field=f,
            verdict=decision["verdict"], reviewer=reviewer, corrected_value=decision["corrected_value"],
            source=decision["source"], ai_status=field["status"]))
    return ids
