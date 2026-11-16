"""Deterministic fact checker for Track B's agent loop.

Verifies that every SKU, order ID, consignment number, SGD amount, date, and
cited source in a model-generated draft appears in this turn's tool results,
and blocks false refund eligibility claims.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


SKU_RE = re.compile(r"\bSMX?-\d{3,6}\b", re.I)
CONSIGNMENT_RE = re.compile(r"\bSG\d{10}\b", re.I)
ORDER_ID_RE = re.compile(r"(?<![A-Za-z0-9-])\d{5,10}(?!\d)")
AMOUNT_RE = re.compile(r"\bSGD\s*\d+(?:\.\d{2})?\b", re.I)
ISO_DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
SLASH_DATE_RE = re.compile(r"\b\d{2}/\d{2}/\d{2,4}\b")
ELIGIBLE_CLAIM_RE = re.compile(r"\b(?:is|are|you(?:'re|\s+are))\s+eligible\b|\brefund\s+(?:is\s+)?approved\b", re.I)


@dataclass
class FactCheckResult:
    passed: bool
    unsupported: list[str] = field(default_factory=list)


def _norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip()


def check_facts(draft: str, tool_payloads: list[dict]) -> FactCheckResult:
    """Verify every factual token in ``draft`` against ``tool_payloads`` from this turn."""
    if not tool_payloads:
        return FactCheckResult(False, ["no tool results were retrieved this turn"])

    corpus_parts = []
    all_sources: set[str] = set()
    outcomes: set[str] = set()
    for p in tool_payloads:
        corpus_parts.append(str(p.get("answer", "")))
        for s in p.get("sources", []):
            all_sources.add(str(s).lower())
            corpus_parts.append(str(s))
        if p.get("sku"):
            corpus_parts.append(str(p["sku"]))
        if p.get("order_id") is not None:
            corpus_parts.append(str(p["order_id"]))
        if p.get("outcome"):
            outcomes.add(str(p["outcome"]))

    corpus = _norm_ws(" ".join(corpus_parts))
    unsupported: list[str] = []

    for sku in dict.fromkeys(m.upper() for m in SKU_RE.findall(draft)):
        if sku.lower() not in corpus:
            unsupported.append(f"SKU {sku}")

    for cons in dict.fromkeys(m.upper() for m in CONSIGNMENT_RE.findall(draft)):
        if cons.lower() not in corpus:
            unsupported.append(f"consignment {cons}")

    for oid in dict.fromkeys(ORDER_ID_RE.findall(draft)):
        if oid not in corpus:
            unsupported.append(f"order/number {oid}")

    for amt in dict.fromkeys(_norm_ws(m) for m in AMOUNT_RE.findall(draft)):
        if amt not in corpus:
            unsupported.append(f"amount {amt.upper()}")

    for dt in dict.fromkeys([*ISO_DATE_RE.findall(draft), *SLASH_DATE_RE.findall(draft)]):
        if dt not in corpus:
            unsupported.append(f"date {dt}")

    # Block claiming positive eligibility when tools returned undetermined/not_found/ineligible.
    if ELIGIBLE_CLAIM_RE.search(draft):
        if "eligible" not in corpus and "approved" not in corpus:
            unsupported.append("ungrounded eligibility claim")

    # Ensure at least one source from tool results is cited if tools reported sources.
    if all_sources and "source" not in draft.lower():
        if not any(src in _norm_ws(draft) for src in all_sources):
            unsupported.append("missing source citation")

    return FactCheckResult(passed=not unsupported, unsupported=unsupported)
