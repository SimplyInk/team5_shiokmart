"""Track B constrained LangGraph-style tool-calling agent loop (behind ENABLE_AGENT_LOOP).

Disabled by default (ENABLE_AGENT_LOOP=false). When enabled, the model plans tool calls
against the 8 read-only tools, and every draft answer is checked by ``fact_checker.check_facts``
with at most 1 retry before falling back to deterministic ``ToolResult.render()``.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from contextlib import closing
from decimal import Decimal
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langchain_openai import ChatOpenAI
from openai import OpenAIError

from shiokmart.agent_tools import build_agent_tools
from shiokmart.config import settings
from shiokmart.data import SourceError
from shiokmart.fact_checker import check_facts
from shiokmart.guardrails import redact
from shiokmart.intent import prices
from shiokmart.tools import EnquiryTools, hide_staff_notes

MAX_TOOL_CALLS = 6

AGENT_SYSTEM_PROMPT = """You are ShiokMart CS Assist (read-only product, order and refund enquiries).

CONSTRAINTS:
- Answer ONLY using facts returned by your tool calls in this turn.
- For any refund or return enquiry without an order ID or refund ID, call get_refund_policy with the customer's question.
- Never guess or extrapolate; if tools return undetermined, not_found, or conflict, state it plainly.
- Always cite the sources returned by the tools (e.g., "Sources: ...").
- Never expose customer names, phone numbers, emails, or internal staff notes.
- Never approve refunds or promise allergen safety.
- Keep replies concise and factual.
- Reply in plain text only. Do not use markdown: no bold (**), no italics, no # headings, no backticks.
  Use plain lines; a line starting with "- " is fine for a list."""


def agent_loop_enabled() -> bool:
    return os.getenv("ENABLE_AGENT_LOOP", "false").lower() == "true"


def _estimate_input_tokens(messages: list[Any], tools: list[Any]) -> int:
    """Conservative upper-bound input token estimate for messages + bound tool schemas."""
    msg_chars = sum(len(str(getattr(m, "content", m))) + len(str(getattr(m, "tool_calls", ""))) for m in messages)
    schema_tokens = len(tools) * 180
    return max(1024, msg_chars // 3 + len(messages) * 16 + schema_tokens)


def _reserve_call(
    call_id: str,
    input_price: Decimal,
    output_price: Decimal,
    budget: Decimal,
    est_input_tokens: int = 8192,
) -> Decimal:
    """Atomically reserve budget for a single agent LLM invocation."""
    ceiling = (Decimal(est_input_tokens) * input_price + Decimal(512) * output_price) / Decimal(1_000_000)
    settings.trace_file.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(settings.trace_file, timeout=5)) as conn, conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS llm_calls (id TEXT PRIMARY KEY, model TEXT, "
            "status TEXT, input_tokens INTEGER, output_tokens INTEGER, cost_usd TEXT)"
        )
        conn.execute("BEGIN IMMEDIATE")
        spent = sum((Decimal(row[0]) for row in conn.execute("SELECT cost_usd FROM llm_calls")), Decimal(0))
        if spent + ceiling > budget:
            raise SourceError("The configured API budget is exhausted; agent loop was not called.")
        existing = conn.execute("SELECT cost_usd FROM llm_calls WHERE id=?", (call_id,)).fetchone()
        if existing:
            conn.execute(
                "UPDATE llm_calls SET cost_usd=? WHERE id=?",
                (str(Decimal(existing[0]) + ceiling), call_id),
            )
        else:
            conn.execute(
                "INSERT INTO llm_calls VALUES (?, ?, 'reserved', 0, 0, ?)",
                (call_id, os.getenv("OPENAI_MODEL", "gpt-4o-mini"), str(ceiling)),
            )
    return ceiling


def _record_usage(call_id: str, input_tokens: int, output_tokens: int,
                  input_price: Decimal, output_price: Decimal) -> str:
    cost = (input_tokens * input_price + output_tokens * output_price) / Decimal(1_000_000)
    try:
        with closing(sqlite3.connect(settings.trace_file, timeout=5)) as conn, conn:
            conn.execute(
                "UPDATE llm_calls SET status='completed', input_tokens=?, output_tokens=?, "
                "cost_usd=? WHERE id=?",
                (input_tokens, output_tokens, str(cost), call_id),
            )
        return ""
    except sqlite3.Error:
        return "Actual usage could not be saved; the conservative API cost reservation remains."


def _aggregate_metadata(call_log: list[dict]) -> dict[str, Any]:
    """Aggregate outcomes, disclosures, sources, and metadata across all tool results."""
    if not call_log:
        return {
            "outcome": "unavailable",
            "handoff_reason": "",
            "candidates": [],
            "sources": [],
            "missing_fields": [],
            "image_sku": "",
            "order_id": None,
        }
    outcomes = [c["result"].outcome for c in call_log]
    if "handoff" in outcomes:
        outcome = "handoff"
    elif "conflict" in outcomes:
        outcome = "conflict"
    elif "ineligible" in outcomes:
        outcome = "ineligible"
    elif "undetermined" in outcomes:
        outcome = "undetermined"
    elif "error" in outcomes or "unavailable" in outcomes:
        if all(o == "error" for o in outcomes):
            outcome = "error"
        elif all(o in {"unavailable", "error"} for o in outcomes):
            outcome = "unavailable"
        else:
            outcome = "undetermined"
    elif "ambiguous" in outcomes:
        outcome = "ambiguous"
    elif "found" not in outcomes and "not_found" in outcomes:
        outcome = "not_found"
    else:
        outcome = "found"

    handoff_reasons = list(dict.fromkeys(c["result"].handoff_reason for c in call_log if c["result"].handoff_reason))
    # Candidates are offered only when the customer must choose (ambiguous). A found single match has none.
    candidates = next((c["result"].candidates for c in reversed(call_log) if c["result"].candidates), []) \
        if outcome == "ambiguous" else []
    sources = list(dict.fromkeys(s for c in call_log for s in c["result"].sources))
    missing_fields = list(dict.fromkeys(m for c in call_log for m in c["result"].missing_fields))
    image_sku = next((c["result"].image_sku for c in reversed(call_log) if c["result"].image_sku), "")
    # Every product whose label was read in this turn, so staff see each photo (not only the last one).
    image_skus = _photo_skus(call_log)
    order_id = next((c["result"].order_id for c in reversed(call_log) if c["result"].order_id is not None), None)
    return {
        "outcome": outcome,
        "handoff_reason": "; ".join(handoff_reasons),
        "candidates": candidates,
        "sources": sources,
        "missing_fields": missing_fields,
        "image_sku": image_sku,
        "image_skus": image_skus,
        "order_id": order_id,
    }


def _plain_text(text: str) -> str:
    """Remove markdown the system prompt forbids, keeping the words and line breaks.

    Bold (**x**, __x__), italics (*x*), backticks and heading marks go. "- " list lines stay,
    since the prompt allows them. Applied before the fact check, so the checked text is the text shown.
    """
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"__(.+?)__", r"\1", text)
    text = re.sub(r"(?<![\w*])\*(?!\s)([^*\n]+?)(?<!\s)\*(?![\w*])", r"\1", text)
    text = text.replace("`", "")
    text = re.sub(r"(?m)^[ \t]*#{1,6}[ \t]+", "", text)
    return text.strip()


def _strip_sources_footer(text: str) -> str:
    marker = "\n\nSources: "
    idx = text.find(marker)
    return text[:idx].rstrip() if idx >= 0 else text.rstrip()


def _photo_skus(call_log: list[dict]) -> list[str]:
    """Every label photo read in this turn, in order, each once (staff preview)."""
    return list(dict.fromkeys(
        sku for c in call_log
        for sku in ([c["result"].image_sku] if c["result"].image_sku else []) + list(c["result"].image_skus)
    ))


def _fallback_answer(call_log: list[dict]) -> tuple[str, dict[str, Any]]:
    """Render deterministic ToolResult(s) with one consolidated Sources footer."""
    meta = _aggregate_metadata(call_log)
    if not call_log:
        return "I couldn't check that enquiry right now. Please try again.", meta
    bodies = list(dict.fromkeys(_strip_sources_footer(hide_staff_notes(c["result"].render())) for c in call_log))
    body = "\n\n".join(b for b in bodies if b)
    if meta["sources"]:
        body = f"{body}\n\nSources: {'; '.join(meta['sources'])}"
    return body, meta


def _preserve_qualifications(draft: str, call_log: list[dict]) -> str | None:
    """Ensure tool notes and critical disagreement/stock-hold warnings are not dropped."""
    low_draft = draft.lower()
    for c in call_log:
        rendered = hide_staff_notes(c["result"].render())
        low_res = rendered.lower()
        for kw in ("disagree", "qc hold", "damaged"):
            if kw in low_res and kw not in low_draft:
                return None
    notes = [
        line
        for c in call_log
        for line in hide_staff_notes(c["result"].render()).splitlines()
        if line.startswith("Note: ") and line not in draft
    ]
    if notes:
        marker = "\n\nSources: "
        unique_notes = "\n".join(dict.fromkeys(notes))
        if marker in draft:
            head, tail = draft.split(marker, 1)
            return f"{head.rstrip()}\n{unique_notes}{marker}{tail}"
        return f"{draft.rstrip()}\n{unique_notes}"
    return draft


def _check_identifier_provenance(
    tool_name: str,
    args: dict[str, Any],
    trusted_orders: set[int],
    trusted_consignments: set[str],
    trusted_refunds: set[int] | None = None,
) -> str | None:
    """Reject model-invented order IDs, refund IDs, or consignments not grounded in user text or prior results."""
    if tool_name not in {"get_order", "get_refund_records"}:
        return None
    raw_oid = args.get("order_id")
    if raw_oid is not None:
        try:
            oid = int(raw_oid)
        except (TypeError, ValueError):
            return "Invalid order ID."
        if oid not in trusted_orders:
            return f"Order ID {oid} was not provided by the customer."
    raw_rid = args.get("refund_id")
    if raw_rid is not None:
        try:
            rid = int(raw_rid)
        except (TypeError, ValueError):
            return "Invalid refund ID."
        if trusted_refunds is not None and rid not in trusted_refunds:
            return f"Refund ID {rid} was not provided by the customer."
    raw_cons = args.get("consignment")
    if raw_cons:
        cons = str(raw_cons).strip().upper()
        if cons not in trusted_consignments:
            return f"Consignment {cons} was not provided by the customer."
    return None


def run_agent_turn(
    user_text: str,
    services: EnquiryTools,
    call_id: str,
    current_sku: str = "",
    current_order_id: int | None = None,
) -> dict[str, Any]:
    """Execute one constrained agent turn with fact-checking and deterministic fallback."""
    if not os.getenv("OPENAI_API_KEY"):
        raise SourceError("Agent loop is enabled but OPENAI_API_KEY is missing.")
    input_price, output_price, budget = prices()

    tools, call_log = build_agent_tools(services)
    tool_map = {t.name: t for t in tools}
    llm = ChatOpenAI(
        model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        base_url=os.getenv("OPENAI_BASE_URL") or None,
        temperature=0, max_tokens=512, timeout=15, max_retries=0,
    ).bind_tools(tools)

    ctx_lines = []
    if current_sku:
        ctx_lines.append(f"Active product SKU from earlier turn: {current_sku}")
    if current_order_id is not None:
        ctx_lines.append(f"Active order ID from earlier turn: {current_order_id}")
    sys_content = AGENT_SYSTEM_PROMPT + ("\n\nCONTEXT:\n" + "\n".join(ctx_lines) if ctx_lines else "")

    trusted_orders: set[int] = {
        int(m) for m in re.findall(r"(?<![A-Za-z0-9-])\d{5,10}(?!\d)", user_text)
    }
    if current_order_id is not None:
        trusted_orders.add(current_order_id)
    trusted_consignments: set[str] = {
        m.upper() for m in re.findall(r"\bSG\d{10}\b", user_text, re.I)
    }
    trusted_refunds: set[int] = {
        int(m)
        for m in re.findall(r"\brefund\s*(?:id|no\.?|number|#)?\s*:?\s*#?(\d{4,10})(?![\w-])", user_text, re.I)
        if int(m) not in trusted_orders
    }

    messages: list[Any] = [SystemMessage(content=sys_content), HumanMessage(content=redact(user_text))]
    total_in, total_out = 0, 0
    all_usage_known = True
    requested_calls = 0
    draft = ""

    try:
        for _ in range(MAX_TOOL_CALLS + 1):
            try:
                _reserve_call(call_id, input_price, output_price, budget, _estimate_input_tokens(messages, tools))
            except sqlite3.Error as exc:
                raise SourceError("API budget monitoring is unavailable; no LLM call was made.") from exc
            ai_msg = llm.invoke(messages)
            usage = getattr(ai_msg, "usage_metadata", None) or {}
            if isinstance(usage.get("input_tokens"), int) and isinstance(usage.get("output_tokens"), int):
                total_in += usage["input_tokens"]
                total_out += usage["output_tokens"]
            else:
                all_usage_known = False
            messages.append(ai_msg)

            tool_calls = getattr(ai_msg, "tool_calls", None) or []
            if not tool_calls:
                draft = _plain_text(str(ai_msg.content or ""))
                break
            if requested_calls + len(tool_calls) > MAX_TOOL_CALLS:
                break
            requested_calls += len(tool_calls)
            for tc in tool_calls:
                args = tc.get("args") if isinstance(tc.get("args"), dict) else {}
                prov_err = _check_identifier_provenance(
                    tc["name"], args, trusted_orders, trusted_consignments, trusted_refunds
                )
                if prov_err:
                    output = json.dumps({"outcome": "unavailable", "answer": prov_err, "sources": [], "candidates": []})
                else:
                    fn = tool_map.get(tc["name"])
                    prev_len = len(call_log)
                    output = fn.invoke(args) if fn else '{"outcome":"unavailable","answer":"Unknown tool.","sources":[]}'
                    if len(call_log) > prev_len:
                        p = call_log[-1]["payload"]
                        if p.get("order_id") is not None:
                            trusted_orders.add(int(p["order_id"]))
                        for cons in re.findall(r"\bSG\d{10}\b", str(p.get("answer", "")), re.I):
                            trusted_consignments.add(cons.upper())
                messages.append(ToolMessage(content=str(output), tool_call_id=tc["id"]))

        payloads = [c["payload"] for c in call_log]
        if not call_log:
            if all_usage_known and (total_in or total_out):
                _record_usage(call_id, total_in, total_out, input_price, output_price)
            return {
                "answer": (
                    "I couldn't check that enquiry right now. Please try again."
                    if requested_calls > 0
                    else "I can help with product information, an order ID, or refund status. What would you like to check?"
                ),
                "outcome": "unavailable" if requested_calls > 0 else "clarification",
                "tool_name": "agent_loop",
                "handoff_reason": "",
                "candidates": [],
                "confirmed_sku": current_sku,
                "order_id": current_order_id,
                "fact_check_passed": False,
                "tool_result": {
                    "sources": [],
                    "missing_fields": [],
                    "handoff_reason": "",
                    "order_id": current_order_id,
                    "image_sku": "",
                },
            }

        fc = check_facts(draft, payloads) if draft else None
        if draft and fc and not fc.passed:
            try:
                _reserve_call(call_id, input_price, output_price, budget, _estimate_input_tokens(messages, tools))
            except sqlite3.Error as exc:
                raise SourceError("API budget monitoring is unavailable; no LLM call was made.") from exc
            messages.append(HumanMessage(
                content=f"Your draft failed fact-checking on: {', '.join(fc.unsupported)}. "
                        "Rewrite using ONLY exact values and sources from the tool outputs above."
            ))
            retry_msg = llm.invoke(messages)
            usage = getattr(retry_msg, "usage_metadata", None) or {}
            if isinstance(usage.get("input_tokens"), int) and isinstance(usage.get("output_tokens"), int):
                total_in += usage["input_tokens"]
                total_out += usage["output_tokens"]
            else:
                all_usage_known = False
            draft = _plain_text(str(retry_msg.content or ""))
            fc = check_facts(draft, payloads) if draft else None

        if all_usage_known and (total_in or total_out):
            _record_usage(call_id, total_in, total_out, input_price, output_price)

        meta = _aggregate_metadata(call_log)
        preserved = _preserve_qualifications(draft, call_log) if (draft and fc and fc.passed) else None
        if not preserved:
            answer, meta = _fallback_answer(call_log)
            fact_ok = False
        else:
            answer = preserved
            fact_ok = True

        new_sku = next((p["sku"] for p in reversed(payloads) if p.get("sku")), current_sku)
        new_oid = meta["order_id"] if meta["order_id"] is not None else current_order_id
        return {
            "answer": answer,
            "outcome": meta["outcome"],
            "tool_name": ",".join(c["tool"] for c in call_log),
            "handoff_reason": meta["handoff_reason"],
            "candidates": meta["candidates"],
            "confirmed_sku": new_sku,
            "order_id": new_oid,
            "fact_check_passed": fact_ok,
            "tool_result": {
                "sources": meta["sources"],
                "missing_fields": meta["missing_fields"],
                "handoff_reason": meta["handoff_reason"],
                "order_id": new_oid,
                "image_sku": meta["image_sku"],
                "image_skus": meta["image_skus"],
            },
        }
    except OpenAIError as exc:
        raise SourceError("Agent loop failed; local routing was used.") from exc
