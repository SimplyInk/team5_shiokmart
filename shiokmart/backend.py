"""Persistent, read-only ShiokMart enquiry graph.

Business facts are retrieved on each turn. No web search, uploaded policy overrides,
or model-generated SQL are permitted.
"""

import atexit
import json
import os
import re
import secrets
import sqlite3
import time
from dataclasses import asdict, replace
from decimal import Decimal
from contextlib import closing
from typing import Annotated, Any, Callable, TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

from shiokmart.agent_loop import agent_loop_enabled, run_agent_turn
from shiokmart.config import settings
from shiokmart.data import SourceError
from shiokmart.guardrails import (ALLERGEN_WORD, CLAIM_FREE, CONTAINS, FREE_SEARCH, HANDOFF_COMPLAINT,
                                  JUDGEMENT, NO_ALLERGEN_SEARCH, SEARCH_WORDS, SKU_IN_TEXT,
                                  ALLERGEN_ASKED, allergy_question, allergy_residual, input_guard,
                                  output_guard, redact)
from shiokmart.intent import enabled, parse_intent
from shiokmart.support_hours import suitability_note
from shiokmart.filler import SHARED_FILLER
from shiokmart.tools import EnquiryTools, ToolResult


class ChatState(TypedDict, total=False):
    messages: Annotated[list[BaseMessage], add_messages]
    intent: str
    order_id: int | None
    refund_id: int | None
    consignment: str | None
    product_query: str
    confirmed_sku: str
    candidates: list[dict[str, str]]
    customer_confirmation: bool
    read_label: str  # "" or the label topic asked: halal, expiry, ingredients, label
    followup_topics: list[str]  # further topics from a compound question (D1b)
    more_products: list[str]  # further SKUs named in the same question, each answered in its own block
    allergy_note: bool  # the customer asked if a product is safe for them (A4)
    handoff_category: str  # staff reason for a hand-off: allergy_unclear, symptom, complaint, bundle, delivery
    tool_result: dict[str, Any]
    answer: str
    outcome: str
    handoff_reason: str
    started_at: float
    tool_name: str
    tool_latency_ms: float
    routing_warning: str
    request_id: str


# Which fact a customer is asking about, found by keyword. First match wins.
LABEL_TOPICS = (("halal", r"halal|muis|certified"), ("expiry", r"expiry|expire|best\s*before"),
                ("ingredients", r"ingredient"), ("storage", r"\bstor(?:e|age)\b|\bhow\s+(?:to|do\s+i|should\s+i|can\s+i)\s+keep\b|"
                            r"\b(?:frozen|chilled|refrigerated|ambient)\s+or\s+(?:frozen|chilled|refrigerated|ambient)\b"),
                ("stock", r"\bstock\b|warehouse|inventory|\bqoh\b|on\s+hand"),
                ("reviews", r"\breviews?\b|ratings?|complaints?|customers?\s+say"),
                ("allergens", r"\bcontains?\b|\ballergens?\b|\ballergy\b|may\s+contain|traces?\b|"
                              r"\bnut[- ]free\b|\bgluten[- ]free\b|\bfree\s+from\b|\bguarant\w*|"
                              r"\bpeanuts?\b|\bsesame\b|\bshellfish\b|\bgluten\b"),
                ("dietary", r"\bvegans?\b|\bvegetarians?\b"),
                ("net_weight", r"net\s+weight|\bweight\b|\bgrams?\b"),
                ("price", r"\b(?:price|cost|how\s+much)\b"),
                ("label", r"label"))

EMAIL_FIELD_KEYS = {"email", "customer_email"}
PHONE_FIELD_KEYS = {"phone", "mobile", "contact_phone", "customer_phone"}
NAME_FIELD_KEYS = {"name", "customer_name", "full_name"}


def internal_review_mode_enabled() -> bool:
    return os.getenv("INTERNAL_REVIEW_MODE", "").strip().lower() in {"1", "true", "yes", "on"}


def mask_keep_last4(value: object) -> str:
    raw = str(value)
    if len(raw) <= 4:
        return "*" * len(raw)
    return "*" * (len(raw) - 4) + raw[-4:]


def mask_keep_first4(value: object) -> str:
    raw = str(value)
    if len(raw) <= 4:
        return raw
    return raw[:4] + "*" * (len(raw) - 4)


def mask_email_first2_domain(value: object) -> str:
    raw = str(value).strip()
    if "@" not in raw:
        return mask_keep_first4(raw)
    local, domain = raw.split("@", 1)
    if len(local) <= 2:
        masked_local = local
    else:
        masked_local = local[:2] + "*" * (len(local) - 2)
    return f"{masked_local}@{domain}"


def mask_name_first1_last4(value: object) -> str:
    raw = str(value).strip()
    if not raw:
        return raw
    if len(raw) <= 5:
        return raw[0] + "*" * (len(raw) - 1)
    return raw[0] + "*" * (len(raw) - 5) + raw[-4:]


def mask_pii_text(text: str) -> str:
    masked = re.sub(
        r"\b((?:customer\s+)?name)\s*[:=]?\s*([A-Za-z][A-Za-z .'-]{0,39}?)(?=\s+(?:email|phone|order)\b|[,;]|$)",
        lambda match: f"{match.group(1)} {mask_name_first1_last4(match.group(2).strip())}",
        text,
        flags=re.I,
    )
    masked = re.sub(
        r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
        lambda match: mask_email_first2_domain(match.group(0)),
        masked,
    )
    # Mask phone-like numbers while keeping the last 4 digits visible.
    return re.sub(
        r"\b(?:\+?65[-\s]?)?\d{8}\b",
        lambda match: mask_keep_last4(re.sub(r"\D", "", match.group(0))),
        masked,
    )


def sanitize_trace_payload(payload: object, key: str = "") -> object:
    if isinstance(payload, dict):
        return {str(k): sanitize_trace_payload(v, str(k)) for k, v in payload.items()}
    if isinstance(payload, list):
        return [sanitize_trace_payload(item, key) for item in payload]
    lowered = key.lower()
    if lowered in EMAIL_FIELD_KEYS and payload is not None:
        return mask_email_first2_domain(payload)
    if lowered in PHONE_FIELD_KEYS and payload is not None:
        return mask_keep_last4(payload)
    if lowered in NAME_FIELD_KEYS and payload is not None:
        return mask_name_first1_last4(payload)
    if isinstance(payload, str):
        return mask_pii_text(payload)
    return payload


DATE_ENQUIRY = re.compile(r"\b(?:last|this|past)\s+(?:month|week|year)|yesterday\b", re.I)
# An item that arrived melted or damaged is a refund claim under returns-policy clause 1 (Jason, 17 Nov),
# not a date-based order lookup, even when the customer says "yesterday".
ARRIVED_DAMAGED = re.compile(
    r"\b(?:arrived|delivered|received|came)\b.*\b(?:melt\w*|thaw\w*|spoil\w*|damag\w*|rotten)\b"
    r"|\b(?:melt\w*|thaw\w*|spoil\w*|damag\w*|rotten)\b.*\b(?:arrived|delivered|received|came)\b",
    re.I,
)


def split_notes(text: str) -> tuple[str, list[str]]:
    """Separate trailing 'Note: ...' lines (such as the SMX alias note) from an answer body."""
    lines = text.split("\n")
    notes = [line for line in lines if line.startswith("Note: ")]
    return "\n".join(line for line in lines if not line.startswith("Note: ")).rstrip(), notes


def answer_more_topics(services: EnquiryTools, state: ChatState, first: ToolResult,
                       topics: list[str]) -> ToolResult:
    """D1b: a question with several topics ("halal and expiry") gets every answer in one reply.

    Each further topic is looked up for the same product. The repeated title line is dropped,
    a repeated 'Note:' line (such as the SMX alias note) is shown once at the end, and the
    sources are merged. If a lookup fails, its reason is shown instead of silently dropping
    the topic, and the outcome becomes "undetermined" because the answer is only partial."""
    text = str(state["messages"][-1].content)
    merged = first
    for topic in topics:
        try:
            extra = services.product_enquiry_tool(
                first.sku or state.get("product_query", ""), True, topic, customer_text=text)
        except SourceError as exc:
            extra = ToolResult("unavailable", str(exc), handoff_reason="Source check failed.")
        title, _, _ = merged.answer.partition("\n")
        extra_title, _, extra_rest = extra.answer.partition("\n")
        extra_body = extra_rest.strip() if extra_title == title and extra_rest.strip() else extra.answer
        body, notes = split_notes(merged.answer)
        extra_body, extra_notes = split_notes(extra_body)
        answer = "\n\n".join(part for part in (body, extra_body) if part)
        for note in dict.fromkeys([*notes, *extra_notes]):
            answer += "\n" + note
        outcome = "undetermined" if merged.outcome == "found" and extra.outcome != "found" else merged.outcome
        merged = replace(merged, answer=answer, outcome=outcome,
                         sources=list(dict.fromkeys([*merged.sources, *extra.sources])))
    return merged


def answer_more_products(services: EnquiryTools, state: ChatState, first: ToolResult,
                         skus: list[str], first_query: str = "") -> ToolResult:
    """A question naming several products gets one answer block per product, in the order named.

    Each further product is asked the same question as the first (same label topic, same extra
    topics). A product that cannot be answered is named with its reason, never dropped, and then the
    outcome is "undetermined" because the reply is only partly an answer."""
    text = str(state["messages"][-1].content)
    followups = state.get("followup_topics", [])
    # The first product is named too when it cannot be found, so the others are still answered.
    answers = [first.answer if first.sku or not first_query else f"{first_query}: {first.answer}"]
    sources, outcome = list(first.sources), first.outcome
    any_found = first.outcome == "found"
    seen = {first.sku}
    for sku in skus:
        try:
            extra = services.product_enquiry_tool(sku, True, state.get("read_label", ""), customer_text=text)
            if followups and extra.sku and extra.outcome in {"found", "undetermined"}:
                extra = answer_more_topics(services, {**state, "product_query": sku}, extra, followups)
        except SourceError as exc:
            extra = ToolResult("unavailable", f"{sku}: {exc}", handoff_reason="Source check failed.")
        if extra.sku and extra.sku in seen:  # an SMX- code and its SM- twin are one product
            continue
        seen.add(extra.sku)
        answers.append(extra.answer if extra.sku else f"{sku}: {extra.answer}")
        sources += [src for src in extra.sources if src not in sources]
        any_found = any_found or extra.outcome == "found"
        if extra.outcome != "found" and outcome == "found":
            outcome = "undetermined"
    if outcome != "found" and any_found:  # only part of the question could be answered
        outcome = "undetermined"
    return replace(first, answer="\n\n".join(answers), outcome=outcome, sources=sources)


def label_topics(text: str) -> list[str]:
    """All matching topics in LABEL_TOPICS order (the first match wins when only one is
    answered); drop generic 'label' if a specific topic matched."""
    found = [name for name, pattern in LABEL_TOPICS if re.search(pattern, text, re.I)]
    specific = [t for t in found if t != "label"]
    return specific or found


def label_topic(text: str) -> str:
    found = label_topics(text)
    return found[0] if found else ""


# Conversation words stripped from a customer's text before the catalog search. A word here must not be in a
# catalog product name, or the search loses it: tests/test_shared_filler.py checks this against the live catalog.
# The exception is "frozen", which one name carries ("Durian Mochi (6pc, frozen)"); the search still finds that
# product from its other words (tests/test_shared_filler.py).
QUERY_CHATTER = frozenset("""
    please can could you tell me about show find product products and so also then but in any have many pls wat
    status today available sgd kg g price cost how much does what is are the of a an label ingredient ingredients
    weight storage for information on buy its it this that when expiry expire expires expired best before halal
    muis certified store should i vegan vegans vegetarian vegetarians suitable stock warehouse inventory qoh
    review reviews rating ratings complaint complaints customer customers say do thinking order ordering party
    next month ah lah sia if get one check properly got to date or just checking kid son my allergic allergy
    frozen chilled refrigerated ambient plz thx lor leh planning want wanting carefully properly thinking
""".split())
QUERY_CHATTER_RE = re.compile(
    r"\b(?:" + "|".join(sorted(map(re.escape, QUERY_CHATTER), key=len, reverse=True)) + r")\b", re.I)


def product_query(text: str, strip_sku: bool = False) -> str:
    """Reduce a question to just the product name (or SKU) to search for."""
    if strip_sku:
        text = re.sub(r"\bSMX?-\d{3,4}\b", " ", text, flags=re.I)
    else:
        sku = re.search(r"\bSMX?-\d{3,4}\b", text, re.I)
        if sku:
            return sku[0].upper()
    text = re.sub(r"\b(what|that|it|there|where|how|who)['\u2019]s\b", r"\1", text, flags=re.I)
    text = re.sub(r"\b(?:expiry|best\s+before)\s+date\b|\bnext\s+(?:month|week)\b", " ", text, flags=re.I)
    # A weight ("340g") is not in the catalog name; the search needs the name only.
    text = re.sub(r"\b\d+(?:\.\d+)?\s?(?:g|kg|ml|l)\b", " ", text, flags=re.I)
    # The allergen the customer asks about ("is there peanut") is not part of the product name.
    text = ALLERGEN_ASKED.sub(" ", text)
    cleaned = QUERY_CHATTER_RE.sub(" ", text)
    words = re.findall(r"[\w'-]+(?:\.[\w'-]+)*", cleaned)
    return " ".join(w for w in words if w.lower() not in SHARED_FILLER)[:160]


REFUND_STATUS_QUESTION = re.compile(r"\brefund\s+status\b|\bstatus\s+of\s+(?:my\s+|the\s+)?refund\b", re.I)
ORDER_ID_RE = re.compile(r"(?<![\w-])(?:SM-)?(\d{5,10})(?!\w)", re.I)
REFUND_ID_RE = re.compile(r"\brefund\s*(?:id|no\.?|number|#)?\s*:?\s*#?(\d{4,10})(?![\w-])", re.I)
CONSIGNMENT_RE = re.compile(r"\bSG\d{10}\b", re.I)
REFUND_CUES = re.compile(
    r"\b(refund\w*|return\w*|eligib\w*|wrong\s+(?:item|product)|incorrect\s+(?:item|product)|not\s+what\s+i\s+ordered)\b"
    r"|received\s+.+\s+(?:instead|but\s+i\s+ordered)",
    re.I,
)
ORDER_CUES = re.compile(r"\b(order\w*|deliver\w*|courier|shipment|tracking|consignment)\b", re.I)
PRE_PURCHASE_ORDER = re.compile(
    r"\b(?:thinking|planning|plan|want(?:ing)?|looking|hoping|like|would\s+like|need|going)\s+to\s+order\b"
    r"|\b(?:can|could|may|should)\s+i\s+order\b"
    r"|\bif\s+i\s+order\b|\border(?:ing)?\s+(?:the|a|an|some|from)\b"
    r"|\bbefore\s+(?:i\s+)?order(?:ing)?\b",
    re.I,
)
PAST_OR_DELIVERY_ORDER = re.compile(
    r"\b(ordered|placed\s+(?:an?\s+)?order|(?:my|last|previous)\s+order|deliver\w*|courier|shipment|tracking|consignment|"
    r"haven.?t\s+received|not\s+received|where\s+is\s+it|when\s+will\s+it\s+(?:come|arrive)|arriv\w*|status)\b",
    re.I,
)


def has_in_scope_cue(text: str) -> bool:
    """Return True if the message has a SKU, order/consignment ID, or product/order/refund keyword."""
    return bool(
        SKU_IN_TEXT.search(text)
        or ORDER_ID_RE.search(text)
        or CONSIGNMENT_RE.search(text)
        or label_topics(text)
        or REFUND_CUES.search(text)
        or ARRIVED_DAMAGED.search(text)
        or ORDER_CUES.search(text)
        or re.search(r"\b(?:product|products|item|items)\b", text, re.I)
    )


# Words a customer adds to an allergy question that are not part of a product name.
ALLERGY_FILLER = SHARED_FILLER  # one list for the hand-off check and the product search (shiokmart/filler.py)


def _guard_handoff_category(answer: str) -> str:
    """Staff reason for a hand-off from input_guard: symptom (reaction), bundle, or complaint."""
    if answer.startswith("If anyone is unwell"):
        return "symptom"
    if answer.startswith("Bundle enquiries"):
        return "bundle"
    if answer.startswith("Delivered-but-not-received"):
        return "delivery"
    return "complaint"


def route(state: ChatState, catalog_lookup: Callable[[str], list[dict[str, Any]]] | None = None) -> dict[str, Any]:
    """Decide what the customer is asking, in plain code (regex), before any lookup.
    Order: guardrails -> order/refund -> date enquiry -> multi-SKU -> product pick -> follow-up -> product name."""
    text = str(state["messages"][-1].content).strip()
    common: dict[str, Any] = {
        "started_at": time.time(), "tool_name": "", "tool_latency_ms": 0,
        "tool_result": {}, "answer": "", "outcome": "",
        "handoff_reason": "", "read_label": "", "followup_topics": [], "allergy_note": False,
        "more_products": [], "customer_confirmation": False, "routing_warning": "",
        "request_id": secrets.token_hex(16),
    }
    # 1. Guardrails first: refuse or hand off unsafe requests before any tool runs.
    blocked = input_guard(text)
    if blocked:
        outcome, answer = blocked
        return {**common, "answer": answer, "outcome": outcome,
                "handoff_reason": answer if outcome == "handoff" else "",
                "handoff_category": _guard_handoff_category(answer) if outcome == "handoff" else ""}
    if not text:
        return {**common, "outcome": "clarification", "answer": "Please enter an enquiry."}
    # 1b. An allergy question is answered from the label only when every word is expected
    # vocabulary and the rest is a product name. Anything else is a person telling us something,
    # and goes to staff (A4, review of #44).
    kind = allergy_question(text)
    # Filler words ("pls", "got", "properly") are not part of a product name. Removing them lets a plain
    # question reach the label answer (founder reply, 17 Nov, point 5); reactions and bundles never get here.
    residual = [w for w in allergy_residual(text) if w not in ALLERGY_FILLER] if kind else []
    sku_given = SKU_IN_TEXT.search(text)
    if kind:
        handoff = {**common, "answer": HANDOFF_COMPLAINT, "outcome": "handoff", "handoff_reason": HANDOFF_COMPLAINT,
                   "intent": "allergy", "handoff_category": "allergy_unclear"}
        if residual and sku_given:
            return handoff
        if (FREE_SEARCH.search(text) and SEARCH_WORDS.search(text) and not sku_given
                and not state.get("confirmed_sku")):
            return {**common, "outcome": "clarification", "answer": NO_ALLERGEN_SEARCH}
        if residual and not sku_given and catalog_lookup is not None:
            try:
                found = catalog_lookup(" ".join(residual))
            except SourceError:
                found = None
            if found is not None and not found:
                return handoff  # the extra words are not a product name
    # 2. Order / refund enquiries: needs one order ID, refund ID, or consignment number.
    order_matches = ORDER_ID_RE.findall(text)
    order_set = set(order_matches)
    refund_matches = [m for m in dict.fromkeys(REFUND_ID_RE.findall(text)) if m not in order_set]
    consignments = CONSIGNMENT_RE.findall(text)
    if (len(order_set) > 1 or len(refund_matches) > 1 or len(set(consignments)) > 1
            or (order_matches and consignments) or (refund_matches and consignments)):
        return {**common, "outcome": "clarification",
                "answer": "Please provide one order ID, refund ID, or consignment number at a time."}
    is_refund = bool(REFUND_CUES.search(text)) or bool(ARRIVED_DAMAGED.search(text)) or bool(refund_matches)
    is_order = bool(ORDER_CUES.search(text)) and not (
        PRE_PURCHASE_ORDER.search(text)
        and not PAST_OR_DELIVERY_ORDER.search(text)
        and not order_matches
        and not consignments
        and not is_refund
    )
    if is_refund or is_order or order_matches or consignments:
        intent = "refund" if is_refund or (
            not is_order and not consignments and state.get("intent") == "refund"
        ) else "order"
        order_id = int(order_matches[0]) if order_matches else (None if refund_matches else state.get("order_id"))
        refund_id = int(refund_matches[0]) if refund_matches else None
        consignment = consignments[0].upper() if consignments else None
        if consignment:
            order_id = None
        if not order_id and not refund_id and not consignment:
            if intent == "refund" and not REFUND_STATUS_QUESTION.search(text):
                return {**common, "intent": intent, "order_id": None, "refund_id": None,
                        "consignment": None, "candidates": [], "confirmed_sku": ""}
            return {**common, "intent": intent, "outcome": "clarification",
                    "candidates": [], "confirmed_sku": "",
                    "answer": "Please provide the order ID, refund ID, or SG consignment number."}
        if intent == "refund" and consignment:
            return {**common, "intent": intent, "outcome": "clarification",
                    "answer": "Refund enquiries require an order ID or refund ID, not a consignment number."}
        return {**common, "intent": intent, "order_id": order_id, "refund_id": refund_id,
                "consignment": consignment, "candidates": [], "confirmed_sku": ""}

    # 3. Date-based order enquiries (D2) and multi-SKU compound queries (D1c).
    skus_in_text = list(dict.fromkeys(m.upper() for m in re.findall(r"\bSMX?-\d{3,4}\b", text, re.I)))
    if len(skus_in_text) > 1:
        # Customers ask about several products at once (consult, 16 Nov): answer the first here and
        # the others in retrieve(), each in its own block. At most three, to keep the reply short.
        common["more_products"] = skus_in_text[1:3]
    if DATE_ENQUIRY.search(text) and not skus_in_text:
        return {**common, "outcome": "clarification",
                "answer": "I can't look up orders by date yet. Please give me the order ID."}

    # 4. Product enquiries. If we offered candidates last turn, accept a SKU or "yes".
    # An allergy question ("does it contain shellfish?") is answered from the label facts (A4).
    topics = label_topics(text)
    allergy = kind
    commercial = any(t in {"price", "net_weight", "stock", "reviews"} for t in topics)
    if (allergy and commercial and not (CONTAINS.search(text) or ALLERGEN_WORD.search(text)
                                         or JUDGEMENT.search(text) or CLAIM_FREE.search(text))):
        # "How much is the gluten free cookie?" is a price question: an allergen word in the
        # product name does not make it an allergy question.
        allergy = ""
        topics = [t for t in topics if t != "allergens"]
    elif not allergy and commercial:
        topics = [t for t in topics if t != "allergens"]  # "How much are the peanut cookies?"
    if allergy:  # the allergens come first, then any other topic asked in the same question
        topics = ["allergens"] + [t for t in topics if t != "allergens"]
    first_topic = topics[0] if topics else ""
    followups = topics[1:] if len(topics) > 1 and re.search(r"\b(?:and|plus|also|then|as\s+well\s+as)\b|,", text, re.I) else []
    note = allergy == "suitability"
    candidates = state.get("candidates", [])
    selected = re.search(r"\bSMX?-\d{3,4}\b", text, re.I)
    confirmation = bool(re.fullmatch(r"(?:yes|y|confirm|correct|that's right)[.! ]*", text, re.I))
    if candidates and (confirmation or selected):
        sku = selected[0].upper() if selected else (candidates[0]["sku"] if len(candidates) == 1 else "")
        if sku in {row["sku"] for row in candidates}:
            return {**common, "intent": "product", "product_query": sku,
                    "confirmed_sku": sku, "customer_confirmation": True,
                    "candidates": [],
                    # Keep the topic asked before the confirmation ("is it halal?" -> "yes").
                    "read_label": first_topic or state.get("read_label", ""),
                    # The note and the extra topics belong to the question before the pick.
                    "followup_topics": followups or ([] if first_topic else state.get("followup_topics", [])),
                    "allergy_note": note or (not first_topic and state.get("allergy_note", False))}
        return {**common, "outcome": "clarification",
                "answer": "Please select one of the catalog candidates by SKU."}
    if re.fullmatch(r"(?:no|n|nope)[.! ]*", text, re.I):
        return {**common, "candidates": [], "confirmed_sku": "", "outcome": "clarification",
                "answer": "Please provide the correct product name or SKU."}
    # D1: a follow-up with no product words left ("And how should I store it?") reuses the
    # confirmed product. Any leftover word is treated as a new product name, never ignored.
    followup = bool(re.search(
        r"\b(price|weight|storage|ingredients?|label|expiry|expire|cost|halal|muis|store|"
        r"stock|warehouse|inventory|qoh|reviews?|ratings?|complaints?|how\s+much)\b", text, re.I
    ))
    # The allergy words are not part of a product name ("does the otah cracker contain shellfish?").
    if allergy:  # the SKU, or what is left after the allergy words: the product name
        query = sku_given[0].upper() if sku_given else " ".join(residual)
    else:
        query = product_query(text)
    sku = state.get("confirmed_sku", "")
    if sku and (followup or allergy) and not query and not selected:
        return {**common, "intent": "product", "product_query": sku,
                "customer_confirmation": True,
                "read_label": first_topic, "followup_topics": followups, "allergy_note": note}
    if allergy and not query:
        return {**common, "outcome": "clarification",
                "answer": "Which product do you mean? Send me the product name or SKU and I will "
                          "show what its label lists. If you have an allergy, please also check the pack."}
    # Otherwise treat the remaining words as a product name to search.
    if query and text.lower() not in {"hi", "hello", "thanks", "thank you", "yes"}:
        return {**common, "intent": "product", "product_query": query,
                "confirmed_sku": "", "candidates": [],
                "read_label": first_topic, "followup_topics": followups, "allergy_note": note}
    return {**common, "outcome": "clarification",
            "answer": "I can help with product information, an order ID, or refund status. What would you like to check?"}


def record_trace(config: RunnableConfig, state: ChatState) -> None:
    settings.trace_file.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(settings.trace_file, timeout=5)) as connection, connection:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS requests ("
            "id INTEGER PRIMARY KEY, created_at REAL, thread_id TEXT, intent TEXT, "
            "tool TEXT, outcome TEXT, latency_ms REAL, tool_latency_ms REAL, "
            "input_tokens INTEGER, output_tokens INTEGER, cost_usd TEXT, request_id TEXT, "
            "trace_payload TEXT, review_mode TEXT)"
        )
        columns = {row[1] for row in connection.execute("PRAGMA table_info(requests)")}
        if "request_id" not in columns:
            connection.execute("ALTER TABLE requests ADD COLUMN request_id TEXT")
        if "trace_payload" not in columns:
            connection.execute("ALTER TABLE requests ADD COLUMN trace_payload TEXT")
        if "review_mode" not in columns:
            connection.execute("ALTER TABLE requests ADD COLUMN review_mode TEXT")
        usage = (0, 0, "0")
        if connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='llm_calls'"
        ).fetchone():
            usage = connection.execute(
                "SELECT input_tokens, output_tokens, cost_usd FROM llm_calls WHERE id=?",
                (state.get("request_id", ""),),
            ).fetchone() or usage
        configurable_mode = config.get("configurable", {}).get("internal_review_mode")
        is_internal = (
            configurable_mode
            if isinstance(configurable_mode, bool)
            else internal_review_mode_enabled()
        )
        review_mode = "internal" if is_internal else "customer"
        tool_result = state.get("tool_result") if isinstance(state.get("tool_result"), dict) else {}
        trace_payload_data = {
            "intent": state.get("intent", ""),
            "tool": state.get("tool_name", ""),
            "outcome": state.get("outcome", ""),
            "tool_latency_ms": state.get("tool_latency_ms", 0),
            "sources": tool_result.get("sources", []),
            "missing_fields": tool_result.get("missing_fields", []),
            "handoff_reason": state.get("handoff_reason", ""),
            "handoff_category": state.get("handoff_category", ""),
            "order_id": tool_result.get("order_id"),
            "customer_name": tool_result.get("customer_name"),
            "customer_phone": tool_result.get("customer_phone"),
            "customer_email": tool_result.get("customer_email"),
            "image_sku": tool_result.get("image_sku", ""),
            "image_skus": tool_result.get("image_skus", []),
            "review_mode": review_mode,
        }
        trace_payload = json.dumps(
            sanitize_trace_payload(trace_payload_data), ensure_ascii=True, separators=(",", ":")
        )
        connection.execute(
            "INSERT INTO requests (created_at, thread_id, intent, tool, outcome, "
            "latency_ms, tool_latency_ms, input_tokens, output_tokens, cost_usd, request_id, trace_payload, review_mode) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (time.time(), str(config.get("configurable", {}).get("thread_id", "")),
             state.get("intent", ""), state.get("tool_name", ""), state.get("outcome", ""),
             round((time.time() - state.get("started_at", time.time())) * 1000, 2),
             state.get("tool_latency_ms", 0), *usage, state.get("request_id", ""), trace_payload,
             review_mode),
        )


def spend_summary() -> dict[str, object]:
    if not settings.trace_file.exists():
        return {"requests": 0, "input_tokens": 0, "output_tokens": 0, "cost_usd": "0.00"}
    with closing(sqlite3.connect(settings.trace_file)) as connection, connection:
        row = connection.execute(
            "SELECT COUNT(*), COALESCE(SUM(input_tokens),0), COALESCE(SUM(output_tokens),0) FROM requests"
        ).fetchone()
        has_llm = connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='llm_calls'"
        ).fetchone()
        calls = connection.execute(
            "SELECT input_tokens, output_tokens, cost_usd, status FROM llm_calls"
        ).fetchall() if has_llm else []
    return {"requests": row[0], "input_tokens": sum(call[0] for call in calls),
            "output_tokens": sum(call[1] for call in calls),
            "cost_usd": str(sum((Decimal(call[2]) for call in calls), Decimal(0))),
            "reserved_calls": sum(call[3] != "completed" for call in calls)}


def build_chatbot(checkpointer: SqliteSaver, tools: EnquiryTools | None = None):
    services = tools or EnquiryTools()

    def interpret(state: ChatState) -> dict[str, Any]:
        text = str(state["messages"][-1].content)
        try:
            parsed, warning = parse_intent(text, state["request_id"])
        except SourceError as exc:
            return {"routing_warning": str(exc)}
        # The model cannot introduce identifiers that are absent from the input.
        if parsed.order_id is not None and not re.search(
            rf"(?<!\d){parsed.order_id}(?!\d)", text
        ):
            return {"routing_warning": "The model suggested an unsupported identifier; local routing was used."}
        if parsed.consignment and parsed.consignment not in text.upper():
            return {"routing_warning": "The model suggested an unsupported consignment; local routing was used."}
        if parsed.intent == "unsupported":
            if has_in_scope_cue(text):
                # input_guard let this through and it has an in-scope cue; fall back to local routing.
                return {"routing_warning": warning}
            return {"answer": "I can only help with product, order and refund enquiries.",
                    "outcome": "refused", "routing_warning": warning}
        if parsed.intent == "product":
            if not parsed.product_query:
                return {"answer": "Please provide the product name or SKU.", "outcome": "clarification",
                        "routing_warning": warning}
            # Clean the model's name like the rules path does: "frozen" is not in any catalog name (T118).
            return {"intent": "product", "product_query": product_query(parsed.product_query) or parsed.product_query,
                    "routing_warning": warning}
        order_set = set(ORDER_ID_RE.findall(text))
        refund_matches = [m for m in dict.fromkeys(REFUND_ID_RE.findall(text)) if m not in order_set]
        if len(refund_matches) > 1:
            return {"intent": "refund",
                    "answer": "Please provide one order ID, refund ID, or consignment number at a time.",
                    "outcome": "clarification", "routing_warning": warning}
        refund_id = int(refund_matches[0]) if refund_matches else None
        order_id = parsed.order_id or (None if refund_id else state.get("order_id"))
        if refund_id is not None and order_id == refund_id:
            order_id = None
        intent = "refund" if refund_id is not None else parsed.intent
        if not order_id and not refund_id and not parsed.consignment:
            if intent == "refund" and not REFUND_STATUS_QUESTION.search(text):
                return {"intent": "refund", "order_id": None, "refund_id": None, "consignment": None,
                        "routing_warning": warning}
            return {"intent": intent, "answer": "Please provide the order ID or refund ID.",
                    "outcome": "clarification", "routing_warning": warning}
        if intent == "refund" and parsed.consignment:
            return {"intent": "refund", "answer": "Refund enquiries require an order ID or refund ID.",
                    "outcome": "clarification", "routing_warning": warning}
        return {"intent": intent, "order_id": order_id, "refund_id": refund_id,
                "consignment": parsed.consignment, "routing_warning": warning}

    def retrieve(state: ChatState) -> dict[str, Any]:
        start = time.perf_counter()
        intent = state.get("intent", "")
        tool_name = f"{intent}_enquiry_tool"
        extra_skus: list[str] = []
        try:
            if intent == "product":
                query = state["product_query"]
                customer_text = str(state["messages"][-1].content)
                extra_skus = list(state.get("more_products", []))
                if (not state.get("customer_confirmation") and not extra_skus
                        and re.fullmatch(r"SMX?-\d{3,4}", query)):
                    other_query = product_query(customer_text, strip_sku=True)
                    if other_query:
                        matched_rows = services.repository.products(other_query)
                        # The typed SKU, or the SM- twin an SMX- code resolves to, is the customer's product.
                        own_skus = {row["sku"].upper() for row in services.repository.products(query)} | {query}
                        other_rows = [row for row in matched_rows if row["sku"].upper() not in own_skus]
                        if other_rows and not any(row["sku"].upper() in own_skus for row in matched_rows):
                            if len(other_rows) == 1:  # a SKU plus one other product: answer both
                                extra_skus.append(other_rows[0]["sku"])
                            else:
                                return {
                                    "tool_result": {},
                                    "answer": (
                                        f"I can answer {query}, but \"{other_query}\" matches several products. "
                                        "Please send the SKU of the one you mean."
                                    ),
                                    "outcome": "clarification",
                                    "tool_name": tool_name,
                                    "tool_latency_ms": round((time.perf_counter() - start) * 1000, 2),
                                    "handoff_reason": "",
                                    "candidates": [],
                                    "confirmed_sku": "",
                                }
                result = services.product_enquiry_tool(
                    query, state.get("customer_confirmation", False),
                    state.get("read_label", ""), customer_text=customer_text,
                )
            elif intent == "order":
                result = services.order_enquiry_tool(
                    state.get("order_id"), state.get("consignment"),
                    query=str(state["messages"][-1].content),
                )
            elif intent == "refund":
                order_id = state.get("order_id")
                refund_id = state.get("refund_id")
                text = str(state["messages"][-1].content)
                if order_id is None and refund_id is not None:
                    result = services.refund_by_id_tool(refund_id, query=text)
                elif order_id is None:
                    tool_name = "refund_policy_tool"
                    result = services.refund_policy_tool(query=text)
                else:
                    result = services.refund_enquiry_tool(
                        order_id, status_only=bool(REFUND_STATUS_QUESTION.search(text)),
                        query=text, refund_id=refund_id)
            else:
                raise SourceError("Unsupported enquiry type.")
        except SourceError as exc:
            result = ToolResult("unavailable", str(exc), handoff_reason="Source check failed.")
        followups = state.get("followup_topics", [])
        if intent == "product" and followups and result.sku and result.outcome in {"found", "undetermined"}:
            result = answer_more_topics(services, state, result, followups)
        if intent == "product" and extra_skus and result.outcome != "ambiguous":
            result = answer_more_products(services, state, result, extra_skus, state.get("product_query", ""))
        if (intent == "product" and state.get("allergy_note")
                and result.outcome in {"found", "undetermined"}):
            result = replace(result, answer=f"{result.answer}\n\n{suitability_note()}")
        answer = result.render()
        updates: dict[str, Any] = {
            "tool_result": asdict(result), "answer": answer,
            "outcome": result.outcome, "tool_name": tool_name,
            "tool_latency_ms": round((time.perf_counter() - start) * 1000, 2),
            "handoff_reason": result.handoff_reason, "candidates": result.candidates,
        }
        if intent == "product" and result.outcome not in {"found", "undetermined"}:
            updates["confirmed_sku"] = ""
        elif intent == "product" and result.sku:
            updates["confirmed_sku"] = result.sku
        if result.order_id is not None:
            updates["order_id"] = result.order_id
        return updates

    def respond(state: ChatState, config: RunnableConfig) -> dict[str, Any]:
        answer = output_guard(state.get("answer", "I couldn't check this enquiry."))
        if state.get("routing_warning"):
            answer += "\n" + state["routing_warning"]
        try:
            record_trace(config, state)
        except sqlite3.Error:
            answer += "\nMonitoring is unavailable; this request's trace could not be saved."
        return {"answer": answer, "messages": [AIMessage(content=answer)]}

    def agent(state: ChatState) -> dict[str, Any]:
        start = time.perf_counter()
        text = str(state["messages"][-1].content)
        try:
            res = run_agent_turn(
                text, services, state["request_id"],
                current_sku=state.get("confirmed_sku", ""),
                current_order_id=state.get("order_id"),
            )
        except SourceError as exc:
            return {"routing_warning": str(exc)}
        return {
            "tool_result": res.get("tool_result", {}),
            "answer": res["answer"],
            "outcome": res["outcome"],
            "tool_name": res["tool_name"],
            "tool_latency_ms": round((time.perf_counter() - start) * 1000, 2),
            "handoff_reason": res["handoff_reason"],
            "candidates": res["candidates"],
            "confirmed_sku": res["confirmed_sku"],
            "order_id": res["order_id"],
        }

    graph = StateGraph(ChatState)
    graph.add_node("route", lambda state: route(state, services.repository.products))
    graph.add_node("retrieve", retrieve)
    graph.add_node("interpret", interpret)
    graph.add_node("agent", agent)
    graph.add_node("respond", respond)
    graph.add_edge(START, "route")
    def next_step(state: ChatState) -> str:
        if state.get("answer"):
            return "respond"
        # A plain allergy question about a product is answered from the label by code, in both modes
        # (founder reply, 17 Nov, point 5). The agent and the LLM never write allergy answers.
        if (state.get("read_label") in ("allergens", "halal") and state.get("intent") == "product"
                and state.get("product_query") and not state.get("followup_topics")):
            return "retrieve"
        if agent_loop_enabled() and not state.get("customer_confirmation"):
            return "agent"
        if (enabled() and state.get("intent") == "product"
                and not state.get("customer_confirmation")
                and not re.fullmatch(r"SMX?-\d{3,4}", state.get("product_query", ""))):
            return "interpret"
        return "retrieve"

    graph.add_conditional_edges("route", next_step)
    graph.add_conditional_edges("agent", lambda state: "respond" if state.get("answer") else "retrieve")
    graph.add_conditional_edges("interpret", lambda state: "respond" if state.get("answer") else "retrieve")
    graph.add_edge("retrieve", "respond")
    graph.add_edge("respond", END)
    return graph.compile(checkpointer=checkpointer)


settings.checkpoint_file.parent.mkdir(parents=True, exist_ok=True)
connection = sqlite3.connect(settings.checkpoint_file, check_same_thread=False)
atexit.register(connection.close)
checkpointer = SqliteSaver(connection)
chatbot = build_chatbot(checkpointer)


def retrieve_all_threads(permitted_threads: list[str] | None = None) -> list[str]:
    """Do not enumerate other visitors' persisted conversations."""
    return [thread for thread in (permitted_threads or [])
            if chatbot.get_state({"configurable": {"thread_id": thread}}).values]


def safe_message(text: str) -> HumanMessage:
    return HumanMessage(content=redact(text))
