"""Single-operator demo UI. Do not expose this app publicly without authorization."""

import logging
import os
import json
import sqlite3
import uuid
from decimal import Decimal
from contextlib import closing
from datetime import datetime

import streamlit as st
from langchain_core.messages import AIMessage, HumanMessage

from shiokmart.backend import chatbot, safe_message, spend_summary
from shiokmart.config import settings
from shiokmart.data import LocalSources, SourceError
from shiokmart.intent import enabled
from shiokmart.monitoring import cost_by_thread, cost_trend, get_budget_status, export_usage_report


EXPLICIT_INTERNAL_REVIEW_MODE = os.getenv("INTERNAL_REVIEW_MODE", "").strip().lower() in {
    "1", "true", "yes", "on"
}
INTERNAL_REVIEW_MODE = EXPLICIT_INTERNAL_REVIEW_MODE


def customer_visible_answer(text: str) -> str:
    """Hide internal citations in customer-facing mode while keeping them in logs."""
    if INTERNAL_REVIEW_MODE:
        return text
    marker = "\n\nSources: "
    index = text.find(marker)
    return text if index < 0 else text[:index]


def trace_history(thread_id: str, limit: int = 20) -> list[dict[str, object]]:
    """Return persisted trace history for one thread (latest first)."""
    if not settings.trace_file.exists() or not thread_id:
        return []
    try:
        with closing(sqlite3.connect(settings.trace_file)) as connection, connection:
            rows = connection.execute(
                "SELECT created_at, tool, outcome, trace_payload "
                "FROM requests WHERE thread_id = ? ORDER BY id DESC LIMIT ?",
                (thread_id, limit),
            ).fetchall()
    except sqlite3.Error:
        return []
    history: list[dict[str, object]] = []
    for created_at, tool, outcome, payload in rows:
        details: dict[str, object] = {}
        if isinstance(payload, str) and payload:
            try:
                decoded = json.loads(payload)
                if isinstance(decoded, dict):
                    details = decoded
            except ValueError:
                details = {}
        timestamp = datetime.utcfromtimestamp(created_at).strftime("%Y-%m-%d %H:%M:%S UTC")
        history.append({"timestamp": timestamp, "tool": tool or "", "outcome": outcome or "", "details": details})
    return history

st.set_page_config(page_title="ShiokMart CS Assist", page_icon="🛒")
st.title("ShiokMart CS Assist")
st.caption("Read-only product, order and refund enquiries, grounded in approved sources.")
st.warning(
    "Private, single-operator demo only. Customer verification is not implemented. "
    "Do not expose this app publicly or enter customer names, phone numbers or credentials."
)

if "thread_id" not in st.session_state:
    supplied = st.query_params.get("chat", "")
    try:
        tid = str(uuid.UUID(supplied)) if supplied else str(uuid.uuid4())
    except ValueError:
        tid = str(uuid.uuid4())
        st.sidebar.warning("Invalid conversation link; a new private conversation was created.")
    st.session_state.thread_id = tid
    st.session_state.chat_threads = [tid]


def select_thread(tid: str) -> None:
    st.session_state.thread_id = tid
    st.query_params["chat"] = tid


st.sidebar.title("CS Assist")
if st.sidebar.button("New chat"):
    new_id = str(uuid.uuid4())
    st.session_state.chat_threads.append(new_id)
    select_thread(new_id)
    st.rerun()

st.sidebar.caption("Keep this private URL to resume the current chat after a restart.")
for index, tid in enumerate(st.session_state.chat_threads):
    if st.sidebar.button(f"Conversation {index + 1}", key=tid):
        select_thread(tid)
        st.rerun()
select_thread(st.session_state.thread_id)
config = {"configurable": {"thread_id": st.session_state.thread_id}}

try:
    state = chatbot.get_state(config).values
except Exception as exc:
    logging.getLogger(__name__).error("Checkpoint read failed (%s)", type(exc).__name__)
    st.error("I couldn't restore the conversation. Check the local checkpoint database.")
    st.stop()

for message in state.get("messages", []):
    if isinstance(message, (HumanMessage, AIMessage)) and message.content:
        with st.chat_message("user" if isinstance(message, HumanMessage) else "assistant"):
            text = str(message.content)
            st.text(customer_visible_answer(text) if isinstance(message, AIMessage) else text)

user_input = st.chat_input("Ask about a product, order ID, or refund status")
for candidate in state.get("candidates", []):
    if st.button(f"Confirm {candidate['name']} ({candidate['sku']})", key=candidate["sku"]):
        user_input = f"Confirm {candidate['sku']}"

if user_input:
    if len(user_input) > 2000:
        st.error("Please keep your enquiry under 2,000 characters.")
        st.stop()
    message = safe_message(user_input)
    with st.chat_message("user"):
        st.text(str(message.content))
    try:
        with st.spinner("Checking approved sources..."):
            chatbot.invoke({"messages": [message]}, config=config)
    except Exception as exc:
        # UI boundary: unexpected failures are visible, never success-shaped.
        logging.getLogger(__name__).error("Enquiry failed (%s)", type(exc).__name__)
        st.error("I couldn't complete this enquiry. Check local services and try again; no action was performed.")
        st.stop()
    st.rerun()

result = state.get("tool_result", {})
if INTERNAL_REVIEW_MODE and result.get("image_sku"):
    try:
        image = LocalSources().image_path(result["image_sku"])
        if image:
            with st.expander("Source product label photo (not safety certification)"):
                st.image(str(image), caption=f"label_{result['image_sku']} — verify the physical batch with support")
    except SourceError as exc:
        st.error(str(exc))

if INTERNAL_REVIEW_MODE and state.get("tool_name"):
    with st.expander("Tool trace"):
        st.json({
            "tool": state["tool_name"], "outcome": state.get("outcome"),
            "latency_ms": state.get("tool_latency_ms"),
            "sources": result.get("sources", []),
            "missing_fields": result.get("missing_fields", []),
        })

if INTERNAL_REVIEW_MODE:
    with st.expander("Trace history (current conversation)"):
        history = trace_history(st.session_state.thread_id)
        if not history:
            st.caption("No persisted trace entries for this conversation yet.")
        for entry in history:
            label = f"{entry['timestamp']} | {entry['tool'] or 'n/a'} | {entry['outcome'] or 'n/a'}"
            with st.expander(label):
                st.json(entry["details"])
try:
    usage = spend_summary()
    
    # Monitoring section in sidebar
    with st.sidebar.expander("📊 Usage & Monitoring", expanded=False):
        st.caption("This conversation thread:")
        thread_cost = cost_by_thread(st.session_state.thread_id)
        st.metric("Requests", thread_cost["request_count"])
        col1, col2 = st.columns(2)
        with col1:
            st.metric("Input Tokens", thread_cost["input_tokens"])
        with col2:
            st.metric("Output Tokens", thread_cost["output_tokens"])
        st.metric("Cost (USD)", f"${thread_cost['cost_usd']}")
        
        if thread_cost["tools_used"]:
            st.caption(f"Tools used: {', '.join(thread_cost['tools_used'])}")
        
        # Budget status (if API_BUDGET_USD is set)
        try:
            budget = os.getenv("API_BUDGET_USD", "")
            if budget:
                budget_status = get_budget_status(Decimal(budget))
                st.caption("Budget Status:")
                st.progress(
                    min(float(budget_status["percent_used"]) / 100, 1.0),
                    text=f"{budget_status['percent_used']:.1f}% used"
                )
                status_col1, status_col2 = st.columns(2)
                with status_col1:
                    st.metric("Remaining", f"${budget_status['remaining_usd']}")
                with status_col2:
                    st.metric("Status", budget_status["status"].upper())
                
                if budget_status["days_until_exhausted"]:
                    st.caption(
                        f"At current rate: {budget_status['days_until_exhausted']:.1f} days remaining"
                    )
        except (ValueError, TypeError):
            pass  # Budget not configured or invalid
        
        # Export button
        col1, col2 = st.columns(2)
        with col1:
            csv_report = export_usage_report(format="csv")
            st.download_button(
                label="📥 Download CSV",
                data=csv_report,
                file_name=f"shiokmart_usage_{st.session_state.thread_id[:8]}.csv",
                mime="text/csv",
            )
        with col2:
            json_report = export_usage_report(format="json")
            st.download_button(
                label="📥 Download JSON",
                data=json_report,
                file_name=f"shiokmart_usage_{st.session_state.thread_id[:8]}.json",
                mime="application/json",
            )
        
        # Daily trend
        try:
            trend = cost_trend(days=7)
            if trend:
                st.caption("7-day cost trend:")
                trend_data = {t["date"]: float(t["cost_usd"]) for t in trend}
                st.line_chart(trend_data, x_label="Date", y_label="Cost (USD)")
        except Exception:
            pass  # Trend unavailable
    
    st.sidebar.caption(
        f"All-time totals: {usage['requests']} requests · "
        f"API tokens: {usage['input_tokens']} in / {usage['output_tokens']} out · "
        f"Spend: USD {usage['cost_usd']}\n"
        + ("Optional LLM intent parsing; all business facts stay local."
           if enabled() else "Local routing enabled; no new model calls.")
    )
except Exception as exc:
    logging.getLogger(__name__).error("Usage read failed (%s)", type(exc).__name__)
    st.sidebar.error("Usage monitoring is unavailable.")
