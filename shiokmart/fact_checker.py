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
ELIGIBLE_CLAIM_RE = re.compile(r"\b(?:is|are|you(?:'re|\s+are))\s+eligible\b", re.I)
APPROVED_CLAIM_RE = re.compile(r"\brefund\s+(?:is\s+)?approved\b", re.I)
POSITIVE_ELIGIBLE_CORPUS_RE = re.compile(r"\beligibility:\s*eligible\b|\b(?<!not\s)eligible\s+for\b", re.I)
STATUS_RE = re.compile(
    r"\b(DELIVERED|CANCELLED|PROCESSING|SHIPPED|IN TRANSIT|PENDING|REJECTED|APPROVED|RETURNED|REFUNDED)\b",
    re.I,
)
SOURCES_LINE_RE = re.compile(r"\bSources?\s*:\s*([^\n]+)", re.I)


@dataclass
class FactCheckResult:
    passed: bool
    unsupported: list[str] = field(default_factory=list)


def _norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip()


def _check_halal_evidence(draft: str, tool_payloads: list[dict]) -> str | None:
    """Require SKU-specific verified-label evidence for positive halal claims."""
    if not re.search(r"\bhalal\b", draft, re.I):
        return None
    if re.search(r"\bnon[- ]halal\b|\bnot\s+halal\b|\bundetermined\b|\bcannot\s+confirm\b|\bnot\s+verified\b", draft, re.I):
        return None
    draft_skus = {m.upper() for m in SKU_RE.findall(draft)}
    for p in tool_payloads:
        srcs = [str(s).lower() for s in p.get("sources", [])]
        has_label_src = any("product_labels" in s or "verified_facts" in s or "label" in s for s in srcs)
        if not has_label_src:
            continue
        psku = str(p.get("sku", "")).upper()
        if draft_skus and psku and psku not in draft_skus:
            continue
        ans = _norm_ws(str(p.get("answer", "")))
        if re.search(r"\bhalal\b", ans) and not re.search(
            r"\bnon[- ]halal\b|\bnot\s+halal\b|\bundetermined\b", ans
        ):
            return None
    return "ungrounded halal claim (no verified label source)"


def _check_entity_scoping(draft: str, tool_payloads: list[dict]) -> list[str]:
    """Validate that amounts, dates, and statuses on a line match that entity's own tool results."""
    by_sku: dict[str, str] = {}
    by_oid: dict[str, str] = {}
    for p in tool_payloads:
        txt = _norm_ws(str(p.get("answer", "")))
        if p.get("sku"):
            k = str(p["sku"]).upper()
            by_sku[k] = (by_sku.get(k, "") + " " + txt).strip()
        if p.get("order_id") is not None:
            k = str(p["order_id"])
            by_oid[k] = (by_oid.get(k, "") + " " + txt).strip()

    errors: list[str] = []
    for line in re.split(r"[\n!?]+|\.(?=\s|$)", draft):
        skus = [m.upper() for m in SKU_RE.findall(line)]
        oids = ORDER_ID_RE.findall(line)
        entity_corpus = ""
        if len(set(skus)) == 1 and skus[0] in by_sku and not oids:
            entity_corpus = by_sku[skus[0]]
        elif len(set(oids)) == 1 and oids[0] in by_oid and not skus:
            entity_corpus = by_oid[oids[0]]
        if not entity_corpus:
            continue
        for amt in dict.fromkeys(_norm_ws(m) for m in AMOUNT_RE.findall(line)):
            if amt not in entity_corpus:
                errors.append(f"mismatched amount {amt.upper()}")
        for st in dict.fromkeys(m.upper() for m in STATUS_RE.findall(line)):
            if not re.search(rf"\b{re.escape(st.lower())}\b", entity_corpus):
                errors.append(f"mismatched status {st}")
    return errors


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
        if not POSITIVE_ELIGIBLE_CORPUS_RE.search(corpus):
            unsupported.append("ungrounded eligibility claim")
    if APPROVED_CLAIM_RE.search(draft):
        if not re.search(r"\bapproved\b", corpus, re.I):
            unsupported.append("ungrounded refund approval claim")

    # Verify order/refund status words against retrieved tool output.
    for st in dict.fromkeys(m.upper() for m in STATUS_RE.findall(draft)):
        if not re.search(rf"\b{re.escape(st.lower())}\b", corpus):
            unsupported.append(f"status {st}")

    # Verify halal claims do not contradict non-halal or undetermined label results,
    # and require verified label evidence for positive halal claims.
    if re.search(r"\bhalal\b", draft, re.I):
        if re.search(r"\bnon[- ]halal\b|\bnot\s+halal\b", corpus, re.I) and not re.search(
            r"\bnon[- ]halal\b|\bnot\s+halal\b", draft, re.I
        ):
            unsupported.append("contradicted halal status")
        elif re.search(r"\bhalal\b[^.\n]*\bundetermined\b|\bundetermined\b[^.\n]*\bhalal\b", corpus, re.I) and not re.search(
            r"\bundetermined\b|\bcannot\s+confirm\b|\bnot\s+verified\b", draft, re.I
        ):
            unsupported.append("ungrounded halal claim")
        else:
            halal_err = _check_halal_evidence(draft, tool_payloads)
            if halal_err:
                unsupported.append(halal_err)

    # Verify per-entity association when a line references a single SKU or order ID.
    for err in _check_entity_scoping(draft, tool_payloads):
        if err not in unsupported:
            unsupported.append(err)

    # Ensure cited sources are present and every cited source was retrieved this turn.
    if all_sources:
        src_match = SOURCES_LINE_RE.search(draft)
        if not src_match:
            unsupported.append("missing source citation")
        else:
            cited = [s.strip().rstrip(".").lower() for s in src_match.group(1).split(";") if s.strip().rstrip(".")]
            if not cited:
                unsupported.append("missing source citation")
            else:
                for cite in cited:
                    if cite not in all_sources:
                        unsupported.append(f"unsupported source {cite}")

    return FactCheckResult(passed=not unsupported, unsupported=unsupported)
