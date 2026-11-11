"""Pick SKU and batch out of the OCR text, as values in their own right (not presence checks).

Pure functions over stage 2 Line objects; no database, no model call. A hit is
(value, line_id, raw_text). Values are normalised: SKUs become 'SM-NNNN' or 'SMX-NNN'.

Why patterns and not a search for the VLM's value: a presence check passes whenever the
string appears anywhere, even in the wrong place. Here each value must sit where the label
puts it (after 'SKU' or 'BATCH').
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Quotes OCR turns the apostrophe-like marks into; treated as spaces.
_QUOTES = "‘’'`´"
_TRANS = str.maketrans({q: " " for q in _QUOTES})

# SKU: optional 'SKU' label, then SM- or SMX- and digits. The label is optional because some
# labels print the code bare. Digits: 3 or 4 (SMX- codes are three digits in the data).
SKU_RE = re.compile(r"\b(SMX?)\s*[-–]?\s*(\d{3,4})\b", re.I)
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
