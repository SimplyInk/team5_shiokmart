"""Pick SKU and batch out of the OCR text, as values in their own right (not presence checks).

Pure functions over stage 2 Line objects; no database, no model call. A hit is
(value, line_id, raw_text). Values are normalised: SKUs become 'SM-NNNN' or 'SMX-NNN'.

Why patterns and not a search for the VLM's value: a presence check passes whenever the
string appears anywhere, even in the wrong place. Here each value must sit where the label
puts it (after 'SKU' or 'BATCH').
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

# Quotes OCR turns the apostrophe-like marks into; treated as spaces.
_QUOTES = "‘’'`´"
_TRANS = str.maketrans({q: " " for q in _QUOTES})

# SKU: optional 'SKU' label, then SM- or SMX- and digits. The label is optional because some
# labels print the code bare. Digits: 3 or 4 (SMX- codes are three digits in the data).
def _sku_settings() -> tuple[tuple[str, ...], int, int]:
    """SKU prefixes and digit lengths, from .env (SKU_PREFIXES, SKU_DIGITS) with the team defaults.
    Read at import. A change alters what the stage 2 SKU rules find, so re-run stage 2 after a change."""
    try:
        from dotenv import load_dotenv
        load_dotenv(Path(__file__).resolve().parent.parent.parent / ".env")
    except ImportError:
        pass
    prefixes = tuple(p.strip().upper() for p in os.getenv("SKU_PREFIXES", "SM,SMX").split(",") if p.strip())
    lo, _, hi = os.getenv("SKU_DIGITS", "3,4").partition(",")
    return prefixes or ("SM", "SMX"), int(lo or 3), int(hi or lo or 4)


SKU_PREFIXES, SKU_DIGITS_MIN, SKU_DIGITS_MAX = _sku_settings()
# Longest prefix first, so 'SMX' is not read as 'SM' followed by 'X'.
_PREFIX_ALT = "|".join(re.escape(p) for p in sorted(SKU_PREFIXES, key=len, reverse=True))
SKU_RE = re.compile(rf"\b({_PREFIX_ALT})\s*[-–]?\s*(\d{{{SKU_DIGITS_MIN},{SKU_DIGITS_MAX}}})\b", re.I)
# Batch: anchored on the word BATCH, optional NO./NUMBER/#, then a code that contains a digit.
# The code must have a digit so the word 'BATCH' itself is never taken as a value.
BATCH_RE = re.compile(r"\bBATCH\b(?:\s*(?:NO\.?|NUMBER|#))?\s*[:#]?\s*([A-Z]{0,2}\d[A-Z0-9]{2,7})\b", re.I)


@dataclass(frozen=True)
class Hit:
    value: str
    line_id: int
    raw: str


def _clean(text: str) -> str:
    return (text or "").translate(_TRANS)


def sku_hits(lines) -> list[Hit]:
    """Every SKU printed on the label, normalised, in reading order."""
    out = []
    for ln in lines:
        for m in SKU_RE.finditer(_clean(ln.text)):
            out.append(Hit(f"{m.group(1).upper()}-{m.group(2)}", ln.id, ln.text))
    return out


# A token that starts like a SKU (SM- or SMX-) but whose number is not all digits: an OCR misread such
# as 'SM-190B' for 'SM-1008'. Reported, never corrected.
MALFORMED_SKU_RE = re.compile(rf"\b({_PREFIX_ALT})\s*[-–]?\s*(\d*[A-Za-z][A-Za-z0-9]*)\b", re.I)


def malformed_sku_hits(lines) -> list[Hit]:
    """Tokens that look like a SKU but are not one (added 11 Nov 2026)."""
    out = []
    for ln in lines:
        for m in MALFORMED_SKU_RE.finditer(_clean(ln.text)):
            out.append(Hit(f"{m.group(1).upper()}-{m.group(2).upper()}", ln.id, ln.text))
    return out


def batch_hits(lines) -> list[Hit]:
    """Every value that follows the BATCH label on the label, in reading order."""
    out = []
    for ln in lines:
        for m in BATCH_RE.finditer(_clean(ln.text)):
            out.append(Hit(m.group(1).upper(), ln.id, ln.text))
    return out


def one(hits: list[Hit]) -> tuple[Hit | None, bool]:
    """(the single value, ambiguous). ambiguous is True when the label prints more than one
    different value; the caller must then not pick one."""
    values = {h.value for h in hits}
    if not hits:
        return None, False
    if len(values) > 1:
        return None, True
    return hits[0], False
