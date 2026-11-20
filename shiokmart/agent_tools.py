"""Typed, read-only LangChain tool wrappers for Track B's agent loop.

Every tool wraps the existing deterministic EnquiryTools / CommerceRepository methods
with Pydantic argument validation. Customer-facing text is passed through
``hide_staff_notes`` so internal notes and draft policy clauses never reach the model.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict
from typing import Literal

from langchain_core.tools import BaseTool, tool
from pydantic import BaseModel, Field

from shiokmart.data import SourceError
from shiokmart.tools import EnquiryTools, ToolResult, alias_note, hide_staff_notes

SKU_PATTERN = r"^SMX?-\d{3,6}$"
LabelCategory = Literal[
    "halal",
    "expiry",
    "ingredients",
    "storage",
    "allergens",
    "net_weight",
    "label",
]


class SearchProductsArgs(BaseModel):
    query: str = Field(..., min_length=1, max_length=160, description="Product name or keywords to search.")


class GetProductArgs(BaseModel):
    sku: str = Field(..., pattern=SKU_PATTERN, description="Exact product SKU, e.g. SM-1001 or SMX-612.")


class GetLabelFactArgs(BaseModel):
    sku: str = Field(..., pattern=SKU_PATTERN, description="Exact product SKU, e.g. SM-1001.")
    category: LabelCategory = Field(..., description="Label fact category to look up.")
    batch: str = Field(default="", max_length=16, description="Optional batch code, e.g. D8902.")


class GetReviewsArgs(BaseModel):
    sku: str = Field(..., pattern=SKU_PATTERN, description="Exact product SKU, e.g. SM-1034.")
    topic: str = Field(default="", max_length=80, description="Optional review topic filter.")


class GetOrderArgs(BaseModel):
    order_id: int | None = Field(default=None, ge=1, le=2147483647, description="Numeric order ID.")
    consignment: str | None = Field(default=None, pattern=r"^SG\d{10}$", description="Courier consignment ID.")


class GetRefundRecordsArgs(BaseModel):
    order_id: int | None = Field(default=None, ge=1, le=2147483647, description="Numeric order ID.")
    refund_id: int | None = Field(default=None, ge=1, le=2147483647, description="Numeric refund ID.")
    query: str = Field(default="", max_length=300, description="Customer complaint or refund question text.")


class GetRefundPolicyArgs(BaseModel):
    query: str = Field(default="", max_length=300, description="Customer refund or return question or scenario.")


def _serialize_result(result: ToolResult) -> str:
    payload = asdict(result)
    payload.pop("handoff_reason", None)
    payload["answer"] = hide_staff_notes(result.render())
    return json.dumps(payload, ensure_ascii=False)


def _validation_error(err: Exception) -> str:
    return json.dumps({
        "outcome": "unavailable",
        "answer": f"Invalid tool arguments: {err}",
        "sources": [],
        "candidates": [],
    })


def build_agent_tools(services: EnquiryTools) -> tuple[list[BaseTool], list[dict]]:
    """Build the 8 read-only tools bound to ``services`` and a per-turn call log."""
    call_log: list[dict] = []

    def _record(name: str, result: ToolResult) -> str:
        payload_str = _serialize_result(result)
        call_log.append({"tool": name, "result": result, "payload": json.loads(payload_str)})
        return payload_str

    def _record_error(name: str, message: str) -> str:
        res = ToolResult("unavailable", message, handoff_reason="Source check failed.")
        return _record(name, res)

    @tool(args_schema=SearchProductsArgs)
    def search_products(query: str) -> str:
        """Search the product catalog by name/keywords. Returns candidate SKUs only, never guesses."""
        try:
            rows = services.repository.products(query)
        except SourceError as exc:
            return _record_error("search_products", str(exc))
        if not rows:
            res = ToolResult("not_found", "I couldn't find that product in our catalogue. Could you try the full product name, or its SKU code (it starts with SM-)?",
                             ["shiokmart.catalog"])
            return _record("search_products", res)
        candidates = [{"sku": r["sku"], "name": r["product_name"]} for r in rows]
        lines = "\n".join(f"- {c['name']} ({c['sku']})" for c in candidates)
        res = ToolResult(
            "found" if len(candidates) == 1 else "ambiguous",
            (f"Matched product:\n{lines}" if len(candidates) == 1 else f"Catalog candidates:\n{lines}"),
            ["shiokmart.catalog"],
            sku=candidates[0]["sku"] if len(candidates) == 1 else "",
            # Candidates only when the customer must choose. A single match is found, so the app shows no Confirm button.
            candidates=candidates if len(candidates) > 1 else [],
        )
        return _record("search_products", res)

    @tool(args_schema=GetProductArgs)
    def get_product(sku: str) -> str:
        """Get catalog details (price, weight, storage, status, SMX alias note) for one exact SKU."""
        try:
            res = services.product_enquiry_tool(sku.upper(), confirmed=True, read_label="")
            return _record("get_product", res)
        except SourceError as exc:
            return _record_error("get_product", str(exc))

    @tool(args_schema=GetLabelFactArgs)
    def get_label_fact(sku: str, category: LabelCategory, batch: str = "") -> str:
        """Get Stage 4 human-verified label facts (halal, expiry, ingredients, storage, allergens, net_weight)."""
        try:
            rows = services.repository.products(sku.upper())
        except SourceError as exc:
            return _record_error("get_label_fact", str(exc))
        if not rows:
            return _record("get_label_fact", ToolResult("not_found", f"No product found for {sku.upper()}.",
                                                        ["shiokmart.catalog"]))
        row = rows[0]
        clean_batch = batch.strip().upper()
        if clean_batch and not re.fullmatch(r"[A-Z]\d{4}", clean_batch):
            clean_batch = ""
        try:
            if category == "allergens":
                res = services.label_allergens(row, clean_batch)
            elif category == "label":
                res = services.label_summary(row, clean_batch)
            else:
                res = services.label_fact(row, category, clean_batch)
            note = alias_note(row)  # these calls skip _product_enquiry, so add the SMX alias note here
            if note and note not in res.answer:
                res.answer += f"\n{note}"
            if res.outcome == "found" and not res.image_sku:
                res.image_sku = row["sku"]  # the label photo this answer was read from (staff preview)
            return _record("get_label_fact", res)
        except SourceError as exc:
            return _record_error("get_label_fact", str(exc))

    @tool(args_schema=GetProductArgs)
    def get_stock(sku: str) -> str:
        """Get 3PL warehouse stock snapshot (QOH, QC hold, damaged flags, nearest expiry) for one SKU."""
        try:
            res = services.product_enquiry_tool(sku.upper(), confirmed=True, read_label="stock")
            return _record("get_stock", res)
        except SourceError as exc:
            return _record_error("get_stock", str(exc))

    @tool(args_schema=GetReviewsArgs)
    def get_reviews(sku: str, topic: str = "") -> str:
        """Get customer reviews for one SKU, framed as customer opinion (never a safety source)."""
        try:
            res = services.product_enquiry_tool(
                sku.upper(), confirmed=True, read_label="reviews", customer_text=topic
            )
            return _record("get_reviews", res)
        except SourceError as exc:
            return _record_error("get_reviews", str(exc))

    @tool(args_schema=GetOrderArgs)
    def get_order(order_id: int | None = None, consignment: str | None = None) -> str:
        """Get read-only order status, items, and courier delivery status by order_id or consignment."""
        if order_id is None and not consignment:
            return _record_error("get_order", "Provide either order_id or consignment.")
        try:
            res = services.order_enquiry_tool(order_id, consignment)
            return _record("get_order", res)
        except SourceError as exc:
            return _record_error("get_order", str(exc))

    @tool(args_schema=GetRefundRecordsArgs)
    def get_refund_records(order_id: int | None = None, refund_id: int | None = None, query: str = "") -> str:
        """Get refund records and deterministic 3-layer eligibility status by order_id or refund_id."""
        if order_id is None and refund_id is None:
            return _record_error("get_refund_records", "Provide either order_id or refund_id.")
        try:
            if order_id is None and refund_id is not None:
                res = services.refund_by_id_tool(refund_id, query=query)
            else:
                res = services.refund_enquiry_tool(order_id, status_only=False, query=query, refund_id=refund_id)
            return _record("get_refund_records", res)
        except SourceError as exc:
            return _record_error("get_refund_records", str(exc))

    @tool(args_schema=GetRefundPolicyArgs)
    def get_refund_policy(query: str = "") -> str:
        """Check the returns policy or evaluate a refund/return scenario (e.g. melted, damaged, unopened, expiry, timing) when no order ID is given."""
        try:
            res = services.refund_policy_tool(query=query)
            return _record("get_refund_policy", res)
        except SourceError as exc:
            return _record_error("get_refund_policy", str(exc))

    tools: list[BaseTool] = [
        search_products,
        get_product,
        get_label_fact,
        get_stock,
        get_reviews,
        get_order,
        get_refund_records,
        get_refund_policy,
    ]
    for t in tools:
        t.handle_validation_error = _validation_error
    return tools, call_log
