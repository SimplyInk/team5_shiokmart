"""Track B constrained LangGraph-style tool-calling agent loop (behind ENABLE_AGENT_LOOP).

Disabled by default (ENABLE_AGENT_LOOP=false). When enabled, the model plans tool calls
against the 8 read-only tools, and every draft answer is checked by ``fact_checker.check_facts``
with at most 1 retry before falling back to deterministic ``ToolResult.render()``.
"""

from __future__ import annotations

import os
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
from shiokmart.intent import prices, reserve
from shiokmart.tools import EnquiryTools, hide_staff_notes

MAX_TOOL_CALLS = 6

AGENT_SYSTEM_PROMPT = """You are ShiokMart CS Assist (read-only product, order and refund enquiries).

CONSTRAINTS:
- Answer ONLY using facts returned by your tool calls in this turn.
- Never guess or extrapolate; if tools return undetermined, not_found, or conflict, state it plainly.
- Always cite the sources returned by the tools (e.g., "Sources: ...").
- Never expose customer names, phone numbers, emails, or internal staff notes.
- Never approve refunds or promise allergen safety.
- Keep replies concise and factual."""


def agent_loop_enabled() -> bool:
    return os.getenv("ENABLE_AGENT_LOOP", "false").lower() == "true"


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


def _fallback_answer(call_log: list[dict]) -> tuple[str, str, str, list[dict]]:
    """Render deterministic ToolResult(s) if the model draft fails fact-checking twice."""
    if not call_log:
        return ("I couldn't check that enquiry right now. Please try again.", "unavailable", "", [])
    last = call_log[-1]["result"]
    rendered = hide_staff_notes(last.render())
    return rendered, last.outcome, last.handoff_reason, last.candidates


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
    try:
        reserve(input_price, output_price, budget, call_id)
    except sqlite3.Error as exc:
        raise SourceError("API budget monitoring is unavailable; no LLM call was made.") from exc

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

    messages: list[Any] = [SystemMessage(content=sys_content), HumanMessage(content=redact(user_text))]
    total_in, total_out = 0, 0
    draft = ""

    try:
        for _ in range(MAX_TOOL_CALLS + 1):
            ai_msg = llm.invoke(messages)
            usage = getattr(ai_msg, "usage_metadata", None) or {}
            if isinstance(usage.get("input_tokens"), int) and isinstance(usage.get("output_tokens"), int):
                total_in += usage["input_tokens"]
                total_out += usage["output_tokens"]
            messages.append(ai_msg)

            tool_calls = getattr(ai_msg, "tool_calls", None) or []
            if not tool_calls:
                draft = str(ai_msg.content or "").strip()
                break
            if len(call_log) + len(tool_calls) > MAX_TOOL_CALLS:
                break
            for tc in tool_calls:
                fn = tool_map.get(tc["name"])
                output = fn.invoke(tc["args"]) if fn else '{"outcome":"unavailable","answer":"Unknown tool.","sources":[]}'
                messages.append(ToolMessage(content=str(output), tool_call_id=tc["id"]))

        payloads = [c["payload"] for c in call_log]
        if not call_log:
            # Off-topic / no tool needed
            if total_in or total_out:
                _record_usage(call_id, total_in, total_out, input_price, output_price)
            return {
                "answer": draft or "I can help with product information, an order ID, or refund status. What would you like to check?",
                "outcome": "clarification",
                "tool_name": "agent_loop",
                "handoff_reason": "",
                "candidates": [],
                "confirmed_sku": current_sku,
                "order_id": current_order_id,
                "fact_check_passed": True,
            }

        fc = check_facts(draft, payloads)
        if not fc.passed:
            messages.append(HumanMessage(
                content=f"Your draft failed fact-checking on: {', '.join(fc.unsupported)}. "
                        "Rewrite using ONLY exact values and sources from the tool outputs above."
            ))
            retry_msg = llm.invoke(messages)
            usage = getattr(retry_msg, "usage_metadata", None) or {}
            if isinstance(usage.get("input_tokens"), int) and isinstance(usage.get("output_tokens"), int):
                total_in += usage["input_tokens"]
                total_out += usage["output_tokens"]
            draft = str(retry_msg.content or "").strip()
            fc = check_facts(draft, payloads)

        if total_in or total_out:
            _record_usage(call_id, total_in, total_out, input_price, output_price)

        if not fc.passed or not draft:
            answer, outcome, handoff_reason, candidates = _fallback_answer(call_log)
            fact_ok = False
        else:
            last_res = call_log[-1]["result"]
            answer = draft
            outcome = last_res.outcome
            handoff_reason = last_res.handoff_reason
            candidates = last_res.candidates
            fact_ok = True

        new_sku = next((p["sku"] for p in reversed(payloads) if p.get("sku")), current_sku)
        new_oid = next((p["order_id"] for p in reversed(payloads) if p.get("order_id") is not None), current_order_id)
        return {
            "answer": answer,
            "outcome": outcome,
            "tool_name": ",".join(c["tool"] for c in call_log),
            "handoff_reason": handoff_reason,
            "candidates": candidates,
            "confirmed_sku": new_sku,
            "order_id": new_oid,
            "fact_check_passed": fact_ok,
        }
    except OpenAIError as exc:
        raise SourceError("Agent loop failed; local routing was used.") from exc
