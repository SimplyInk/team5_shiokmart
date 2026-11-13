"""Stage 2 rules: decide what each label reading is worth. Pure functions. No database, no API.

Spec: docs/data/etl/stage2-spec.md (sections 3 and 4). Every rule returns a Result with a status,
a reason, and the OCR line it relied on, so a citation can point at the words.

Rules that never change: a safety field is never 'pass' from this module. The best a clean
reading can get is 'unchecked', or 'ai_read' for a halal mark. A person clears it elsewhere.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date

import ocr_meta as OM  # noqa: E402  (same folder: SKU and batch patterns)
import vocab as VC  # noqa: E402  (same folder: word checks for allergen and ingredient text)

RULE_VERSION = "2026-11-11.8"  # bump on every rule change: old rows would otherwise be kept
DEFAULT_THRESHOLD = 60  # Tesseract word confidence, 0-100. Provisional (spec S6).

SAFETY_FIELDS = ("halal", "allergens_contains", "allergens_may_contain", "ingredients", "best_before", "storage")
HARD_STATUSES = ("conflict", "expired", "ambiguous", "missing", "low_conf")


@dataclass(frozen=True)
class Line:
    id: int
    text: str
    min_conf: float | None
    words: tuple = ()  # ((word, confidence), ...) from OCR, when available


@dataclass(frozen=True)
class Result:
    field: str
    cls: str  # 'safety' | 'standard'
    status: str
    reason: str
    ocr_value: str | None = None
    vlm_value: str | None = None
    lowest_conf: float | None = None
    evidence_line_id: int | None = None
    clean: bool = False  # the rule found the readings agreeing (a safety field then stays 'unchecked')


def norm(s: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def _low(line: Line | None, threshold: int, carrier=None) -> bool:
    """True if the word(s) that carry the value are below the threshold. carrier(word) says which
    words carry the value. Without word data, or without a carrier rule, the line minimum is used."""
    if line is None:
        return False
    if carrier is not None and line.words:
        return any(conf is not None and conf < threshold and carrier(w)
                   for w, conf in line.words)
    return line.min_conf is not None and line.min_conf < threshold


def _carries_halal(word: str) -> bool:
    return norm(word) in ("muis", "mu1s", "muls", "mui", "non", "not", "halal", "certified")


def _carries_date(word: str) -> bool:
    return bool(re.search(r"\d", word)) or norm(word)[:3] in MONTHS


def _cls(field: str) -> str:
    return "safety" if field in SAFETY_FIELDS else "standard"


def _result(field, status, reason, *, ocr=None, vlm=None, line: Line | None = None, threshold=DEFAULT_THRESHOLD):
    clean = status == "clean"  # a clean reading, from a rule
    if clean:
        status = "unchecked" if _cls(field) == "safety" else "pass"
    return Result(field, _cls(field), status, reason, ocr, vlm,
                  line.min_conf if line is not None else None, line.id if line is not None else None, clean)


# ---------------------------------------------------------------- halal (spec 4.1)

# 'Certified — MUIS', with OCR misreads such as 'murs' and 'MuUIS' still matched. Still an ai_read.
MUI_RE = re.compile(r"certified\W{0,4}m[uv]\w{1,2}s", re.I)
NOTCERT_RE = re.compile(r"not\s+certified\s+halal", re.I)
NON_RE = re.compile(r"non\s*-?\s*halal", re.I)


def _halal_kind(text: str | None) -> str | None:
    if not text:
        return None
    if NOTCERT_RE.search(text):
        return "notcert"
    if NON_RE.search(text):
        return "non"
    if MUI_RE.search(text):
        return "mui"
    return "other"


def halal(lines: list[Line], vlm_value: str | None, threshold=DEFAULT_THRESHOLD) -> Result:
    found = []  # (kind, line)
    for ln in lines:
        k = _halal_kind(ln.text)
        if k in ("mui", "non", "notcert"):
            found.append((k, ln))
    model = _halal_kind(vlm_value)  # None when the model gave no value
    if not found:
        if model in ("mui", "non", "notcert"):
            return _result("halal", "conflict", f"model read {vlm_value!r} but no halal wording found on the label",
                           vlm=vlm_value, threshold=threshold)
        return _result("halal", "missing", "no halal mark or statement on the label", vlm=vlm_value,
                       threshold=threshold)
    positives = [(k, ln) for k, ln in found if k == "mui"]
    negatives = [(k, ln) for k, ln in found if k in ("non", "notcert")]
    if positives and negatives:
        return _result("halal", "conflict", "label has a certification mark and a not-halal statement",
                       ocr=", ".join(sorted({k for k, _ in found})), vlm=vlm_value, line=found[0][1],
                       threshold=threshold)
    if positives:
        kind, line = positives[0]
    else:  # both negative statements, or one: the label is not halal, and that is what it says
        kind, line = next(((k, ln) for k, ln in negatives if k == "non"), negatives[0])
    group = lambda k: "pos" if k == "mui" else "neg"  # noqa: E731
    if model in ("mui", "non", "notcert") and group(model) != group(kind):
        return _result("halal", "conflict", f"model says {model}, label text says {kind}",
                       ocr=line.text, vlm=vlm_value, line=line, threshold=threshold)
    if model == "other":
        return _result("halal", "conflict", f"model value {vlm_value!r} is not a halal reading",
                       ocr=line.text, vlm=vlm_value, line=line, threshold=threshold)
    if _low(line, threshold, _carries_halal):
        return _result("halal", "low_conf", "the halal word has a confidence below the threshold",
                       ocr=line.text, vlm=vlm_value, line=line, threshold=threshold)
    reasons = {
        "mui": "MUIS certification mark on label (ai_read: needs staff confirmation)",
        "non": "label says non-halal",
        "notcert": "label says not certified",
    }
    return _result("halal", "ai_read", reasons[kind], ocr=line.text, vlm=vlm_value, line=line, threshold=threshold)


# ---------------------------------------------------------------- allergens (spec 4.2)

def _split_items(text: str) -> list[str]:
    """Allergen items from a list. 'contains' and 'may contain' are labels, not items; 'non halal'
    is a halal statement that sits in the allergen line on some labels."""
    text = re.sub(r"\bmay\s+contain\b|\bcontains?\b", " ", text, flags=re.I)
    text = re.sub(r"\bnon\s*-?\s*halal\b", " ", text, flags=re.I)
    text = re.sub(r"\btraces? of\b", " ", text, flags=re.I)
    parts = re.split(r",|;|\.|\band\b", text, flags=re.I)
    return [i for i in (norm(p) for p in parts) if i]


def _same_items(a: list[str], b: list[str]) -> bool:
    """Exact match of the item lists, order ignored. No fuzzy matching: an OCR misread such as
    'sesarne' for 'sesame' is a conflict for a person to check, because fuzzy matching could also
    hide a real difference (milk and silk)."""
    return sorted(a) == sorted(b)


def _after(text: str, pattern: str) -> str | None:
    m = re.search(pattern, text, re.I)
    return m.group(1).strip().rstrip(".") if m else None


def _vocab_result(field, flags, *, ocr, vlm, line, threshold):
    """A flagged word: a probable misread is a conflict; an unrecognised word needs a person to look."""
    if any(f.startswith("probable misread") for f in flags):
        return _result(field, "conflict", "; ".join(flags), ocr=ocr, vlm=vlm, line=line, threshold=threshold)
    return _result(field, "low_conf", "; ".join(flags), ocr=ocr, vlm=vlm, line=line, threshold=threshold)


def allergens(lines: list[Line], vlm_value: str | None, kind: str, threshold=DEFAULT_THRESHOLD,
              vocab=None) -> Result:
    """kind: 'contains' or 'may_contain'."""
    field = "allergens_contains" if kind == "contains" else "allergens_may_contain"
    if kind == "contains":
        hit = None
        for ln in lines:
            if re.search(r"\bcontains?\b", ln.text, re.I) and not re.search(r"may\s+contain", ln.text, re.I):
                hit = ln
                break
        value_pat = r"contains?\s*[:\-]?\s*(.*)"
    else:
        hit = next((ln for ln in lines if re.search(r"may\s+contain", ln.text, re.I)), None)
        value_pat = r"may\s+contain\s*[:\-]?\s*(.*)"
    if hit is None:
        if kind == "may_contain":
            return _result(field, "missing", "no 'May contain' line on the label (absence is not 'no risk')",
                           vlm=vlm_value, threshold=threshold)
        return _result(field, "missing", "no 'Contains' line on the label", vlm=vlm_value, threshold=threshold)
    raw = _after(hit.text, value_pat) or ""
    ocr_items = _split_items(raw)
    vlm_items = _split_items(vlm_value) if vlm_value else None
    if vlm_items is None:
        return _result(field, "conflict", "model gave no value but the label has an allergen line",
                       ocr=raw, vlm=None, line=hit, threshold=threshold)
    if not _same_items(ocr_items, vlm_items):
        return _result(field, "conflict", f"readings differ: label {ocr_items} vs model {vlm_items}",
                       ocr=raw, vlm=vlm_value, line=hit, threshold=threshold)
    if _low(hit, threshold):
        return _result(field, "low_conf", "the allergen line has a word below the confidence threshold",
                       ocr=raw, vlm=vlm_value, line=hit, threshold=threshold)
    flags = VC.check_words(raw, VC.ALLERGEN_TERMS, ignore=VC.HALAL_WORDS)  # a closed list: every allergen word must be one we know
    if flags and ocr_items != ["none"]:
        return _vocab_result(field, flags, ocr=raw, vlm=vlm_value, line=hit, threshold=threshold)
    reason = "label says none" if ocr_items == ["none"] else "readings agree"
    return _result(field, "clean", reason, ocr=raw, vlm=vlm_value, line=hit, threshold=threshold)


# ---------------------------------------------------------------- best before (spec 4.3)

MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_abbr) if m}


def _last_day(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def parse_best_before(text: str | None) -> tuple[str, date | None]:
    """Returns ('date', date), ('ambiguous', None) or ('none', None)."""
    if not text:
        return "none", None
    m = re.search(r"(?<![\w/])(\d{1,2})\s+([A-Za-z]{3})\s+(\d{4})(?![\w/])", text)
    if m and m.group(2).lower() in MONTHS:
        return "date", date(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1)))
    m = re.search(r"(?<![\d/])(\d{2})/(\d{4})(?![\d/])", text)
    if m and 1 <= int(m.group(1)) <= 12:
        return "date", _last_day(int(m.group(2)), int(m.group(1)))
    m = re.search(r"(?<![\d/])(\d{2})/(\d{2})/(\d{2})(?![\d/])", text)
    if m:
        a, b, yy = int(m.group(1)), int(m.group(2)), 2000 + int(m.group(3))
        if a > 12 and 1 <= b <= 12:
            return "date", date(yy, b, a)  # first part cannot be a month, so it is the day
        if b > 12 and 1 <= a <= 12:
            return "date", date(yy, a, b)  # second part cannot be a month, so it is the day
        return "ambiguous", None  # both could be a day or a month: never guess
    return "none", None


def best_before(lines: list[Line], vlm_value: str | None, check_date: date, threshold=DEFAULT_THRESHOLD) -> Result:
    hits = [ln for ln in lines if re.search(r"best\s+before|use\s+by|\bbb\b", ln.text, re.I)]
    if not hits:
        return _result("best_before", "missing", "no 'best before' or 'use by' line on the label",
                       vlm=vlm_value, threshold=threshold)
    line = hits[0]
    kind, d = parse_best_before(line.text)
    if kind == "none":
        return _result("best_before", "missing", "best-before line has no readable date", ocr=line.text,
                       vlm=vlm_value, line=line, threshold=threshold)
    if kind == "ambiguous":
        return _result("best_before", "ambiguous", "date could be read two ways (day and month both 12 or less)",
                       ocr=line.text, vlm=vlm_value, line=line, threshold=threshold)
    if vlm_value:
        vkind, vd = parse_best_before(vlm_value)
        if vkind != "date" or vd != d:
            return _result("best_before", "conflict", f"label reads {d.isoformat()}, model reads {vlm_value!r}",
                           ocr=line.text, vlm=vlm_value, line=line, threshold=threshold)
    if d < check_date:
        return _result("best_before", "expired", f"best before {d.isoformat()} is before check date {check_date.isoformat()}",
                       ocr=line.text, vlm=vlm_value, line=line, threshold=threshold)
    if _low(line, threshold, _carries_date):
        return _result("best_before", "low_conf", "the date has a word below the confidence threshold",
                       ocr=line.text, vlm=vlm_value, line=line, threshold=threshold)
    return _result("best_before", "clean", f"best before {d.isoformat()}, after check date", ocr=line.text,
                   vlm=vlm_value, line=line, threshold=threshold)


# ---------------------------------------------------------------- storage (spec 4.4)

STORAGE_PATTERNS = (
    ("ambient", re.compile(r"cool,?\s*dry", re.I)),
    ("frozen", re.compile(r"keep\s+frozen|-\s?18", re.I)),
    ("chilled", re.compile(r"refrigerat|0\s*-\s*4\s*°?\s*c?", re.I)),
)
STATEMENT_RE = re.compile(r"\b(keep|store|storage)\b|cool,?\s*dry|refrigerat|-\s?18|0\s*-\s*4", re.I)


def storage_category(text: str | None) -> str | None:
    if not text:
        return None
    for cat, pat in STORAGE_PATTERNS:
        if pat.search(text):
            return cat
    return None


def _name_category(name: str | None) -> str | None:
    if not name:
        return None
    if re.search(r"frozen", name, re.I):
        return "frozen"
    if re.search(r"chilled|refrigerated", name, re.I):
        return "chilled"
    return None


def storage(lines: list[Line], vlm_value: str | None, product_name: str | None, threshold=DEFAULT_THRESHOLD) -> Result:
    """The storage statement decides the category. The product name never does, but a name that
    contradicts the statement is a conflict (spec 4.4, SM-1014)."""
    statements = []
    for ln in lines:
        if STATEMENT_RE.search(ln.text):
            cat = storage_category(ln.text)
            if cat:
                statements.append((cat, ln))
    if not statements:
        return _result("storage", "missing", "no storage statement on the label", vlm=vlm_value, threshold=threshold)
    cats = {c for c, _ in statements}
    if len(cats) > 1:
        return _result("storage", "conflict", f"label has two storage statements: {sorted(cats)}",
                       ocr=", ".join(sorted(cats)), vlm=vlm_value, line=statements[0][1], threshold=threshold)
    cat, line = statements[0]
    name_cat = _name_category(product_name)
    if name_cat and name_cat != cat:
        return _result("storage", "conflict", f"product name says {name_cat}, storage statement says {cat}",
                       ocr=cat, vlm=vlm_value, line=line, threshold=threshold)
    vcat = storage_category(vlm_value) if vlm_value else None
    if vlm_value and vcat != cat:
        return _result("storage", "conflict", f"label says {cat}, model says {vlm_value!r}",
                       ocr=line.text, vlm=vlm_value, line=line, threshold=threshold)
    if _low(line, threshold):
        return _result("storage", "low_conf", "the storage line has a word below the confidence threshold",
                       ocr=line.text, vlm=vlm_value, line=line, threshold=threshold)
    return _result("storage", "clean", f"storage statement says {cat}", ocr=line.text, vlm=vlm_value,
                   line=line, threshold=threshold)


# ---------------------------------------------------------------- ingredients (spec 4.5)

INGREDIENTS_RE = re.compile(r"ingredients?\s*[:\-]\s*(.*)", re.I)
# A line that starts another section of the label ends the ingredients list.
SECTION_RE = re.compile(r"allergen|contains|may\s+contain|best\s+before|use\s+by|batch|storage|store|keep|"
                        r"manufactured|net\s+(wt|weight)|halal|certified|sku", re.I)


def _ingredients_block(lines: list[Line]) -> tuple[Line | None, str | None, list[Line]]:
    """The ingredients list, which may run over several OCR lines (the header 'INGREDIENTS:' on its own
    line, the list on the next). Returns the first line (for the citation), the joined text, and every
    line of the block."""
    for i, ln in enumerate(lines):
        m = INGREDIENTS_RE.search(ln.text)
        if not m:
            continue
        block = [ln]
        parts = [m.group(1)]
        for nxt in lines[i + 1:]:
            if SECTION_RE.search(nxt.text):
                break
            block.append(nxt)
            parts.append(nxt.text)
        return ln, " ".join(p for p in parts if p.strip()), block
    return None, None, []


INGREDIENTS_HEADER = {"ingredient", "ingredients"}


def _value_line(block: list[Line]) -> Line | None:
    """A line standing for the list's own words: the lowest confidence among the words that are not
    the 'INGREDIENTS' header. Added 11 Nov 2026: a low header word no longer flags the whole list."""
    confs = []
    for ln in block:
        if ln.words:
            confs += [c for w, c in ln.words if c is not None and norm(w) not in INGREDIENTS_HEADER]
        elif ln.min_conf is not None and norm(ln.text) not in INGREDIENTS_HEADER:
            confs.append(ln.min_conf)
    if not confs:
        return None
    return Line(block[0].id, block[0].text, min(confs), ())


def ingredients(lines: list[Line], vlm_value: str | None, threshold=DEFAULT_THRESHOLD, vocab=None) -> Result:
    hit, raw, block = _ingredients_block(lines)
    if hit is None:
        return _result("ingredients", "missing", "no 'Ingredients' line on the label", vlm=vlm_value, threshold=threshold)
    value_line = _value_line(block) or hit
    ocr_tokens = {t for t in norm(raw).split() if t}
    if not vlm_value:
        return _result("ingredients", "conflict", "model gave no value but the label has an ingredients line",
                       ocr=raw, vlm=None, line=hit, threshold=threshold)
    vlm_tokens = {t for t in norm(vlm_value).split() if t}
    # Every word must match, not most of them: one wrong word in a long list ('egg' read as '99') is a
    # disagreement (added 11 Nov 2026; the old 80% overlap passed it as 'readings agree').
    if ocr_tokens != vlm_tokens:
        only_ocr = sorted(ocr_tokens - vlm_tokens)
        only_vlm = sorted(vlm_tokens - ocr_tokens)
        return _result("ingredients", "conflict",
                       f"readings differ: OCR only {only_ocr or '—'}, model only {only_vlm or '—'}",
                       ocr=raw, vlm=vlm_value, line=hit, threshold=threshold)
    if _low(value_line, threshold):
        return _result("ingredients", "low_conf", "the ingredients list has a word below the confidence threshold",
                       ocr=raw, vlm=vlm_value, line=value_line, threshold=threshold)
    flags = VC.check_words(raw, vocab if vocab is not None else VC.BASE_VOCAB)
    if flags:
        return _vocab_result("ingredients", flags, ocr=raw, vlm=vlm_value, line=value_line, threshold=threshold)
    return _result("ingredients", "clean", "readings agree", ocr=raw, vlm=vlm_value, line=value_line,
                   threshold=threshold)


# ---------------------------------------------------------------- standard fields (spec 4.6)

def _value_in_text(field: str, value: str | None, lines: list[Line], threshold: int, cls_reason: str) -> Result:
    if not value or not str(value).strip():
        return _result(field, "missing", f"no {field.replace('_', ' ')} from the model", threshold=threshold)
    needle = norm(str(value)).replace(" ", "")  # spacing differs between OCR and the model: '100 g' vs '100g'
    hit = next((ln for ln in lines if needle and needle in norm(ln.text).replace(" ", "")), None)
    if hit is None:
        return _result(field, "conflict", f"{cls_reason}: {value!r} not found in the label text", vlm=str(value),
                       threshold=threshold)
    if _low(hit, threshold):
        return _result(field, "low_conf", "the line holding this value has a word below the threshold",
                       ocr=hit.text, vlm=str(value), line=hit, threshold=threshold)
    return _result(field, "clean", f"{value!r} found in the label text", ocr=hit.text, vlm=str(value), line=hit,
                   threshold=threshold)


def product_name(lines: list[Line], vlm_value: str | None, threshold=DEFAULT_THRESHOLD) -> Result:
    return _value_in_text("product_name", vlm_value, lines, threshold, "product name")


def net_weight(lines: list[Line], vlm_value: str | None, threshold=DEFAULT_THRESHOLD) -> Result:
    return _value_in_text("net_weight", vlm_value, lines, threshold, "net weight")


def _batch_word(value: str):
    """Which OCR words carry the batch code: those that are the code or a part of it. Label words
    ('BATCH', 'SKU') and the other code on the line do not count (added 11 Nov 2026)."""
    target = value.lower()

    def carries(word: str) -> bool:
        w = norm(word).replace(" ", "")
        return bool(w) and (w == target or (len(w) >= 2 and w in target))
    return carries


def _code_line(line: Line | None, value: str) -> Line | None:
    """A stand-in line whose confidence is that of the batch code's own words (the lowest of them).
    Keeps the line's id, so the citation still points at the label line."""
    if line is None:
        return None
    carries = _batch_word(value)
    confs = [c for w, c in line.words if c is not None and carries(w)] if line.words else []
    if not confs:
        return line
    return Line(line.id, line.text, min(confs), ())


def batch(lines: list[Line], vlm_value: str | None, threshold=DEFAULT_THRESHOLD) -> Result:
    """The batch printed after the BATCH label is the OCR reading. It is compared with the VLM value.
    Falls back to a presence check only when the label gives no batch."""
    hit, ambiguous = OM.one(OM.batch_hits(lines))
    if ambiguous:
        return _result("batch", "conflict", "the label prints more than one batch code",
                       vlm=vlm_value, threshold=threshold)
    if hit is None:
        return _value_in_text("batch", vlm_value, lines, threshold, "batch")
    line = next((ln for ln in lines if ln.id == hit.line_id), None)
    if not vlm_value or not str(vlm_value).strip():
        return _result("batch", "conflict", "the model gave no batch but the label prints one",
                       ocr=hit.raw, vlm=None, line=line, threshold=threshold)
    if norm(vlm_value).replace(" ", "") != hit.value.lower():
        return _result("batch", "conflict", f"readings differ: OCR {hit.value!r}, model {str(vlm_value)!r}",
                       ocr=hit.raw, vlm=str(vlm_value), line=line, threshold=threshold)
    code_line = _code_line(line, hit.value)
    if _low(code_line, threshold):
        return _result("batch", "low_conf", "the batch code has a word below the threshold",
                       ocr=hit.raw, vlm=str(vlm_value), line=code_line, threshold=threshold)
    return _result("batch", "clean", "readings agree", ocr=hit.raw, vlm=str(vlm_value), line=code_line,
                   threshold=threshold)


def sku(vlm_sku_check: str | None, vlm_value: str | None, lines: list[Line] | None = None,
        file_sku: str | None = None) -> Result:
    """The VLM's SKU check against the file name, plus the SKU printed in the OCR text (even when
    the label puts it after an 'SKU' word that the VLM missed). A different OCR SKU is a conflict."""
    hit, ambiguous = OM.one(OM.sku_hits(lines or []))
    bad = OM.malformed_sku_hits(lines or [])
    if bad:  # OCR read something SKU-shaped that is not a valid code: a misread, so a person decides
        return Result("sku", "standard", "conflict", f"OCR reads {bad[0].value!r}, which is not a valid SKU",
                      bad[0].raw, vlm_value)
    if ambiguous:
        return Result("sku", "standard", "conflict", "the label prints more than one SKU", None, vlm_value)
    if hit is not None and file_sku and hit.value.upper() != file_sku.upper():
        return Result("sku", "standard", "conflict", f"OCR reads SKU {hit.value}, the file name says {file_sku}",
                      hit.raw, vlm_value)
    if hit is not None and file_sku and hit.value.upper() == file_sku.upper():
        return Result("sku", "standard", "pass", "OCR reads the file name's SKU", hit.raw, vlm_value)
    if vlm_sku_check == "ok":
        return Result("sku", "standard", "pass", "label SKU matches the file name", None, vlm_value)
    if vlm_sku_check == "not_in_filename":
        return Result("sku", "standard", "conflict", "label SKU does not match the file name", None, vlm_value)
    return Result("sku", "standard", "missing", "no SKU read from the label", None, vlm_value)


# ---------------------------------------------------------------- the queue rule (spec 3, 7.2)

def needs_attention(result: Result, cleared: bool) -> bool:
    """A photo field is in the review queue unless it passes or is a safety field a person has cleared.
    Hard problems always stay in the queue, even when a person has looked at them."""
    if result.status in HARD_STATUSES:
        return True
    if result.cls == "safety":
        return not cleared
    return result.status != "pass"
