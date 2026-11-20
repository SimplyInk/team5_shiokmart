"""Single-operator demo UI. Do not expose this app publicly without authorization."""

import base64
import logging
import os
import json
import re
import sqlite3
import uuid
from decimal import Decimal
from contextlib import closing
from datetime import datetime
from pathlib import Path

import streamlit as st
from langchain_core.messages import AIMessage, HumanMessage

from shiokmart.agent_loop import agent_loop_enabled
from shiokmart.backend import chatbot, safe_message, spend_summary
from shiokmart.config import settings
from shiokmart.data import LocalSources, SourceError
from shiokmart.intent import enabled
from shiokmart.monitoring import cost_by_thread, cost_trend, get_budget_status, export_usage_report
from shiokmart.tools import hide_staff_notes


EXPLICIT_INTERNAL_REVIEW_MODE = os.getenv("INTERNAL_REVIEW_MODE", "").strip().lower() in {
    "1", "true", "yes", "on"
}
INTERNAL_REVIEW_MODE = EXPLICIT_INTERNAL_REVIEW_MODE
ASSETS_DIR = Path(__file__).resolve().parent / "assets"
FAVICON_PATH = ASSETS_DIR / "shiokmart-icon.ico"
SIDEBAR_ICON_PATH = ASSETS_DIR / "sidebar_icon.png"


def get_logo_path(internal_mode: bool) -> Path:
    """Return the theme-appropriate ShiokMart CS Assist logo path."""
    filename = "logo_dark.png" if internal_mode else "logo_light.png"
    return ASSETS_DIR / filename


def move_thread_to_front(threads: list[str], tid: str) -> list[str]:
    """Return threads with tid placed first (most-recently-active-first)."""
    return [tid, *[item for item in threads if item != tid]]


def format_thread_label(state: dict | None) -> str:
    """Build a concise, PII-safe sidebar label from structured ChatState fields."""
    if not state or not state.get("messages"):
        return "New chat"

    intent = str(state.get("intent") or "").strip().lower()
    confirmed_sku = str(state.get("confirmed_sku") or "").strip().upper()
    if confirmed_sku:
        return f"Product Info · {confirmed_sku}"
    if intent == "product":
        return "Product Info"

    order_id = state.get("order_id")
    if order_id is not None:
        return f"Order · #{order_id}"
    if intent == "order":
        return "Order Status"

    refund_id = state.get("refund_id")
    if refund_id is not None:
        return f"Refund · #{refund_id}"
    consignment = str(state.get("consignment") or "").strip()
    if consignment:
        return f"Refund · {consignment}"
    if intent == "refund":
        return "Refund Status"

    if intent == "unsupported":
        return "General Enquiry"
    return "Enquiry"


def resolve_locked_thread_label(
    existing_labels: dict[str, str],
    thread_id: str,
    candidate_label: str,
) -> str:
    """Lock the thread label after its first non-empty turn, disambiguating duplicates.

    Note: when a conversation is restored via `?chat=` in a fresh session, `existing_labels`
    starts empty, so the label is computed once from the restored state and locked thereafter.
    """
    current = str(existing_labels.get(thread_id) or "").strip()
    if current and current != "New chat":
        return current
    if not candidate_label or candidate_label == "New chat":
        return "New chat"
    other_labels = {
        label for tid, label in existing_labels.items() if tid != thread_id and label
    }
    if candidate_label not in other_labels:
        return candidate_label
    suffix = 2
    while f"{candidate_label} ({suffix})" in other_labels:
        suffix += 1
    return f"{candidate_label} ({suffix})"


def friendly_source_label(raw_source: str) -> str:
    """Convert a technical table/file source into a customer-friendly citation label."""
    src = raw_source.strip()
    lowered = src.lower()
    sku_match = re.search(r"label_(SMX?-\d{3,6})\.(?:jpg|jpeg|png)", src, re.I)
    if sku_match:
        return f"Product label for {sku_match.group(1).upper()}"
    if lowered == "shiokmart.catalog":
        return "Product catalog"
    if lowered in {"shiokmart.orders", "shiokmart.order_items"}:
        return "Your order record"
    if lowered == "shiokmart.refunds":
        return "Refund record"
    if "courier" in lowered or lowered.endswith(".csv"):
        return "Courier delivery record"
    if "3pl_stock" in lowered or ".xlsx" in lowered:
        stock_sku = re.search(r"\b(SMX?-\d{3,6}|BND-[A-Z0-9-]+)\b", src, re.I)
        if stock_sku:
            return f"Warehouse stock record ({stock_sku.group(1).upper()})"
        return "Warehouse stock record"
    if "product_reviews" in lowered or "review_id=" in lowered:
        rev_id = re.search(r"review_id=(\d+)", src, re.I)
        if rev_id:
            return f"Customer review #{rev_id.group(1)}"
        return "Customer reviews"
    if "policy" in lowered:
        return "Returns policy"
    return src


def customer_visible_answer(text: str, internal_mode: bool | None = None) -> str:
    """Show technical sources in internal mode and customer-friendly labels in client mode."""
    is_internal = INTERNAL_REVIEW_MODE if internal_mode is None else internal_mode
    if is_internal:
        return text
    text = hide_staff_notes(text)
    marker = "\n\nSources: "
    index = text.find(marker)
    if index < 0:
        return text
    body = text[:index]
    raw_sources = [s.strip() for s in text[index + len(marker):].split(";") if s.strip()]
    friendly_sources: list[str] = []
    for raw in raw_sources:
        label = friendly_source_label(raw)
        if label not in friendly_sources:
            friendly_sources.append(label)
    if not friendly_sources:
        return body
    return f"{body}\n\nSources: {'; '.join(friendly_sources)}"


def apply_theme(internal_mode: bool, llm_mode: bool = False, agent_mode: bool = False) -> None:
    """Apply Dark Mode for Internal (Staff) and Light Mode for External (Client)."""
    mode_label = "🛠️ Internal (Staff)" if internal_mode else "🛍️ External (Client)"
    routing_label = "🤖 LLM Mode" if llm_mode else "📏 Rules Mode"
    agent_label = "Agent loop - Yes" if agent_mode else "Agent loop - No"
    try:
        st._config.set_option("theme.base", "dark" if internal_mode else "light")
    except Exception:
        pass
    if internal_mode:
        palette = {
            "scheme": "dark",
            "bg": "#0e1117",
            "secondary_bg": "#1a1f2c",
            "surface_bg": "#161b26",
            "json_bg": "#0d1117",
            "text": "#f0f4f8",
            "muted_text": "#9fb0c7",
            "border": "#3b475e",
            "button_border": "#4b5b78",
            "accent": "#4da3ff",
            "json_key": "#93c5fd",
            "json_string": "#86efac",
            "json_number": "#fcd34d",
            "alert_bg": "#2c2410",
            "alert_text": "#fef3c7",
            "alert_border": "#d97706",
            "badge_bg": "#1e293b",
            "badge_text": "#93c5fd",
            "badge_border": "#3b82f6",
            "toggle_track_bg": "#2563eb",
            "toggle_track_border": "#93c5fd",
            "toggle_thumb_bg": "#ffffff",
            "toggle_thumb_border": "#1e3a8a",
        }
    else:
        palette = {
            "scheme": "light",
            "bg": "#ffffff",
            "secondary_bg": "#f4f6f9",
            "surface_bg": "#f8fafc",
            "json_bg": "#f1f5f9",
            "text": "#1e293b",
            "muted_text": "#475569",
            "border": "#cbd5e1",
            "button_border": "#94a3b8",
            "accent": "#0284c7",
            "json_key": "#0369a1",
            "json_string": "#15803d",
            "json_number": "#b45309",
            "alert_bg": "#fffbeb",
            "alert_text": "#78350f",
            "alert_border": "#f59e0b",
            "badge_bg": "#f0f9ff",
            "badge_text": "#0369a1",
            "badge_border": "#38bdf8",
            "toggle_track_bg": "#cbd5e1",
            "toggle_track_border": "#475569",
            "toggle_thumb_bg": "#ffffff",
            "toggle_thumb_border": "#334155",
        }

    st.markdown(
        f"""
        <style>
            :root, .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] {{
                color-scheme: {palette["scheme"]};
                --primary-color: {palette["accent"]};
                --background-color: {palette["bg"]};
                --secondary-background-color: {palette["secondary_bg"]};
                --text-color: {palette["text"]};
                background-color: {palette["bg"]} !important;
                color: {palette["text"]} !important;
            }}
            header[data-testid="stHeader"] {{
                background-color: {palette["bg"]} !important;
            }}
            section[data-testid="stSidebar"],
            section[data-testid="stSidebar"] > div {{
                background-color: {palette["secondary_bg"]} !important;
                border-right: 1px solid {palette["border"]} !important;
            }}
            section[data-testid="stSidebar"] * {{
                color: {palette["text"]};
            }}
            .stApp h1, .stApp h2, .stApp h3, .stApp p, .stApp span, .stApp label,
            .stApp [data-testid="stMarkdownContainer"],
            .stApp [data-testid="stText"],
            .stApp [data-testid="stText"] *,
            .stApp [data-testid="stMetricValue"],
            .stApp [data-testid="stMetricLabel"] {{
                color: {palette["text"]} !important;
            }}
            .stApp [data-testid="stCaptionContainer"],
            .stApp [data-testid="stCaptionContainer"] *,
            .stApp [data-testid="stImageCaption"],
            .stApp [data-testid="stImageCaption"] * {{
                color: {palette["muted_text"]} !important;
            }}
            .stApp [data-testid="stAlert"],
            .stApp [data-baseweb="notification"] {{
                background-color: {palette["alert_bg"]} !important;
                color: {palette["alert_text"]} !important;
                border: 1px solid {palette["alert_border"]} !important;
                border-radius: 0.5rem !important;
            }}
            .stApp [data-testid="stAlert"] *,
            .stApp [data-baseweb="notification"] * {{
                color: {palette["alert_text"]} !important;
            }}
            .stApp [data-testid="stChatMessage"] {{
                background-color: {palette["surface_bg"]} !important;
                border: 1px solid {palette["border"]} !important;
                border-radius: 0.5rem;
            }}
            .stApp [data-testid="stChatMessage"] pre,
            .stApp [data-testid="stChatMessage"] code {{
                color: {palette["text"]} !important;
                background-color: transparent !important;
            }}
            /* Expanders (Tool trace, Trace history, product photo, sidebar monitoring) */
            .stApp [data-testid="stExpander"],
            .stApp [data-testid="stExpander"] > details,
            .stApp [data-testid="stExpander"] details {{
                background-color: {palette["surface_bg"]} !important;
                border: 1px solid {palette["border"]} !important;
                border-radius: 0.5rem !important;
                color: {palette["text"]} !important;
            }}
            .stApp [data-testid="stExpander"] summary,
            .stApp [data-testid="stExpander"] details > summary,
            .stApp [data-testid="stExpander"] details[open] > summary,
            .stApp [data-testid="stExpander"] summary:hover,
            .stApp [data-testid="stExpander"] summary:focus,
            .stApp [data-testid="stExpander"] summary:active {{
                background-color: {palette["secondary_bg"]} !important;
                color: {palette["text"]} !important;
                border-radius: 0.5rem !important;
            }}
            .stApp [data-testid="stExpander"] details[open] > summary {{
                border-bottom: 1px solid {palette["border"]} !important;
                border-bottom-left-radius: 0 !important;
                border-bottom-right-radius: 0 !important;
            }}
            .stApp [data-testid="stExpander"] summary *,
            .stApp [data-testid="stExpander"] summary p,
            .stApp [data-testid="stExpander"] summary span,
            .stApp [data-testid="stExpander"] summary svg {{
                color: {palette["text"]} !important;
                fill: {palette["text"]} !important;
                background-color: transparent !important;
            }}
            .stApp [data-testid="stExpanderDetails"],
            .stApp [data-testid="stExpander"] details > div {{
                background-color: {palette["surface_bg"]} !important;
                color: {palette["text"]} !important;
                border-bottom-left-radius: 0.5rem !important;
                border-bottom-right-radius: 0.5rem !important;
            }}
            /* JSON viewer inside Tool trace and Trace history (overrides react-json-view inline styles) */
            .stApp [data-testid="stJson"],
            .stApp [data-testid="stJson"] > div,
            .stApp [data-testid="stJson"] .react-json-view {{
                background-color: {palette["json_bg"]} !important;
                color: {palette["text"]} !important;
                border: 1px solid {palette["border"]} !important;
                border-radius: 0.375rem !important;
                padding: 0.5rem !important;
            }}
            .stApp [data-testid="stJson"] .react-json-view * {{
                background-color: transparent !important;
                color: {palette["text"]} !important;
            }}
            .stApp [data-testid="stJson"] .object-key,
            .stApp [data-testid="stJson"] .object-key *,
            .stApp [data-testid="stJson"] .array-key,
            .stApp [data-testid="stJson"] .array-key * {{
                color: {palette["json_key"]} !important;
            }}
            .stApp [data-testid="stJson"] .variable-value,
            .stApp [data-testid="stJson"] .variable-value * {{
                color: {palette["json_number"]} !important;
            }}
            .stApp [data-testid="stJson"] .string-value,
            .stApp [data-testid="stJson"] .string-value * {{
                color: {palette["json_string"]} !important;
            }}
            .stApp [data-testid="stJson"] .brace-row,
            .stApp [data-testid="stJson"] .brace-row *,
            .stApp [data-testid="stJson"] .node-ellipsis,
            .stApp [data-testid="stJson"] .object-meta-data,
            .stApp [data-testid="stJson"] .object-meta-data *,
            .stApp [data-testid="stJson"] .colon {{
                color: {palette["muted_text"]} !important;
            }}
            .stApp [data-testid="stJson"] svg,
            .stApp [data-testid="stJson"] svg * {{
                fill: {palette["muted_text"]} !important;
                color: {palette["muted_text"]} !important;
            }}
            .stApp [data-testid="stBottom"],
            .stApp [data-testid="stBottom"] > div {{
                background-color: {palette["bg"]} !important;
            }}
            .stApp [data-testid="stChatInput"] {{
                background-color: {palette["secondary_bg"]} !important;
                border: 1.5px solid {palette["button_border"]} !important;
                border-radius: 0.75rem !important;
            }}
            .stApp [data-testid="stChatInput"] > div,
            .stApp [data-testid="stChatInput"] [data-baseweb="textarea"],
            .stApp [data-testid="stChatInput"] [data-baseweb="base-input"] {{
                background-color: {palette["secondary_bg"]} !important;
                color: {palette["text"]} !important;
                border-color: transparent !important;
            }}
            .stApp [data-testid="stChatInput"] textarea {{
                color: {palette["text"]} !important;
                caret-color: {palette["text"]} !important;
                -webkit-text-fill-color: {palette["text"]} !important;
                background-color: transparent !important;
            }}
            .stApp [data-testid="stChatInput"] textarea::placeholder {{
                color: {palette["muted_text"]} !important;
                -webkit-text-fill-color: {palette["muted_text"]} !important;
                opacity: 1 !important;
            }}
            .stApp .stButton > button,
            .stApp .stDownloadButton > button {{
                background-color: {palette["secondary_bg"]} !important;
                color: {palette["text"]} !important;
                border: 1.5px solid {palette["button_border"]} !important;
            }}
            /* Unified blue pill capsule wrapping both the toggle switch and status label */
            .stApp [data-testid="stCheckbox"] {{
                display: flex;
                justify-content: flex-end;
            }}
            .stApp [data-testid="stCheckbox"] > label,
            .stApp [data-testid="stCheckbox"] label[data-baseweb="checkbox"] {{
                display: inline-flex !important;
                align-items: center !important;
                gap: 0.55rem !important;
                padding: 0.35rem 0.9rem !important;
                border-radius: 999px !important;
                background-color: {palette["badge_bg"]} !important;
                border: 1.5px solid {palette["badge_border"]} !important;
                box-shadow: 0 1px 2px rgba(0, 0, 0, 0.06);
                cursor: pointer !important;
                margin: 0 !important;
            }}
            /* Toggle switch track outline and background */
            .stApp [data-testid="stCheckbox"] > label > span:first-of-type,
            .stApp [data-testid="stCheckbox"] > label > div:first-of-type:not([data-testid="stWidgetLabel"]) {{
                background-color: {palette["toggle_track_bg"]} !important;
                border: 1.5px solid {palette["toggle_track_border"]} !important;
                box-sizing: border-box !important;
            }}
            /* Toggle switch knob (thumb) outline and background */
            .stApp [data-testid="stCheckbox"] > label > span:first-of-type > div,
            .stApp [data-testid="stCheckbox"] > label > span:first-of-type > span,
            .stApp [data-testid="stCheckbox"] > label > div:first-of-type:not([data-testid="stWidgetLabel"]) > div,
            .stApp [data-testid="stCheckbox"] > label > div:first-of-type:not([data-testid="stWidgetLabel"]) > span {{
                background-color: {palette["toggle_thumb_bg"]} !important;
                border: 1.5px solid {palette["toggle_thumb_border"]} !important;
                box-shadow: 0 1px 2px rgba(0, 0, 0, 0.25) !important;
                box-sizing: border-box !important;
            }}
            /* Status text inside the blue pills */
            .stApp [data-testid="stCheckbox"] [data-testid="stWidgetLabel"] p {{
                font-size: 0 !important;
                margin: 0 !important;
                line-height: 1.2 !important;
            }}
            .stApp .st-key-internal_review_mode [data-testid="stWidgetLabel"] p::after {{
                content: "{mode_label}";
                font-size: 0.85rem !important;
                font-weight: 600 !important;
                color: {palette["badge_text"]} !important;
                white-space: nowrap;
            }}
            .stApp .st-key-llm_routing_mode [data-testid="stWidgetLabel"] p::after {{
                content: "{routing_label}";
                font-size: 0.85rem !important;
                font-weight: 600 !important;
                color: {palette["badge_text"]} !important;
                white-space: nowrap;
            }}
            .stApp .st-key-agent_loop_mode [data-testid="stWidgetLabel"] p::after {{
                content: "{agent_label}";
                font-size: 0.85rem !important;
                font-weight: 600 !important;
                color: {palette["badge_text"]} !important;
                white-space: nowrap;
            }}
        </style>
        """,
        unsafe_allow_html=True,
    )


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

st.set_page_config(
    page_title="ShiokMart CS Assist",
    page_icon=str(FAVICON_PATH) if FAVICON_PATH.exists() else "🛒",
)

if "internal_review_mode" not in st.session_state:
    st.session_state.internal_review_mode = EXPLICIT_INTERNAL_REVIEW_MODE
if "llm_routing_mode" not in st.session_state:
    st.session_state.llm_routing_mode = enabled()
if "agent_loop_mode" not in st.session_state:
    st.session_state.agent_loop_mode = agent_loop_enabled()

title_col, toggle_col = st.columns([3, 1.35], vertical_alignment="center")
with title_col:
    logo_path = get_logo_path(bool(st.session_state.internal_review_mode))
    if logo_path.exists():
        st.image(str(logo_path), width=380)
    else:
        st.title("ShiokMart CS Assist")
with toggle_col:
    INTERNAL_REVIEW_MODE = st.toggle(
        "Internal (Staff) Mode",
        key="internal_review_mode",
    )
    LLM_ROUTING_MODE = st.toggle(
        "LLM Mode" if st.session_state.llm_routing_mode else "Rules Mode",
        key="llm_routing_mode",
        help="Switch between deterministic Rules Mode and LLM Mode (ENABLE_LLM_ROUTING).",
    )
    AGENT_LOOP_MODE = st.toggle(
        "Agent loop - Yes" if st.session_state.agent_loop_mode else "Agent loop - No",
        key="agent_loop_mode",
        help="Enable or disable the Track B tool-calling agent loop (ENABLE_AGENT_LOOP).",
    )

os.environ["INTERNAL_REVIEW_MODE"] = "true" if INTERNAL_REVIEW_MODE else "false"
os.environ["ENABLE_LLM_ROUTING"] = "true" if LLM_ROUTING_MODE else "false"
os.environ["ENABLE_AGENT_LOOP"] = "true" if AGENT_LOOP_MODE else "false"
apply_theme(INTERNAL_REVIEW_MODE, LLM_ROUTING_MODE, AGENT_LOOP_MODE)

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
    st.session_state.chat_labels = {}
elif "chat_labels" not in st.session_state:
    st.session_state.chat_labels = {}


def select_thread(tid: str) -> None:
    st.session_state.thread_id = tid
    st.query_params["chat"] = tid


with st.sidebar:
    if SIDEBAR_ICON_PATH.exists():
        icon_b64 = base64.b64encode(SIDEBAR_ICON_PATH.read_bytes()).decode("ascii")
        st.markdown(
            f"""
            <div style="display:flex;align-items:center;gap:12px;margin-bottom:0.75rem;">
                <img src="data:image/png;base64,{icon_b64}" width="46" height="46" style="border-radius:50%;display:block;" alt="ShiokMart" />
                <span style="font-size:1.35rem;font-weight:700;line-height:1.2;">CS Assist</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
    else:
        st.markdown("### CS Assist")

    if st.button("+ New chat", width="stretch", type="primary"):
        new_id = str(uuid.uuid4())
        st.session_state.chat_threads = move_thread_to_front(st.session_state.chat_threads, new_id)
        st.session_state.chat_labels[new_id] = "New chat"
        select_thread(new_id)
        st.rerun()

    st.divider()
    st.caption("Recent chats")
    for tid in st.session_state.chat_threads:
        label = st.session_state.chat_labels.get(tid, "New chat")
        is_active = tid == st.session_state.thread_id
        button_label = f"💬 {label}" if is_active else label
        if st.button(
            button_label,
            key=tid,
            width="stretch",
            type="primary" if is_active else "secondary",
        ):
            select_thread(tid)
            st.rerun()

    st.divider()
    st.caption("Keep this private URL to resume the current chat after a restart.")
select_thread(st.session_state.thread_id)
config = {
    "configurable": {
        "thread_id": st.session_state.thread_id,
        "internal_review_mode": INTERNAL_REVIEW_MODE,
    }
}

try:
    state = chatbot.get_state(config).values
except Exception as exc:
    logging.getLogger(__name__).error("Checkpoint read failed (%s)", type(exc).__name__)
    st.error("I couldn't restore the conversation. Check the local checkpoint database.")
    st.stop()

st.session_state.chat_labels[st.session_state.thread_id] = resolve_locked_thread_label(
    st.session_state.chat_labels,
    st.session_state.thread_id,
    format_thread_label(state),
)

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
            updated_state = chatbot.invoke({"messages": [message]}, config=config)
    except Exception as exc:
        # UI boundary: unexpected failures are visible, never success-shaped.
        logging.getLogger(__name__).error("Enquiry failed (%s)", type(exc).__name__)
        st.error("I couldn't complete this enquiry. Check local services and try again; no action was performed.")
        st.stop()
    st.session_state.chat_threads = move_thread_to_front(
        st.session_state.chat_threads, st.session_state.thread_id
    )
    st.session_state.chat_labels[st.session_state.thread_id] = resolve_locked_thread_label(
        st.session_state.chat_labels,
        st.session_state.thread_id,
        format_thread_label(updated_state),
    )
    st.rerun()

result = state.get("tool_result", {})
photo_skus = list(dict.fromkeys(result.get("image_skus") or ([result["image_sku"]] if result.get("image_sku") else [])))
if INTERNAL_REVIEW_MODE and photo_skus:
    try:
        with st.expander("Source product label photo (not safety certification)"):
            for photo_sku in photo_skus:
                image = LocalSources().image_path(photo_sku)
                if image:
                    st.image(str(image), caption=f"label_{photo_sku} — verify the physical batch with support")
    except SourceError as exc:
        st.error(str(exc))

if INTERNAL_REVIEW_MODE and state.get("tool_name"):
    with st.expander("Tool trace"):
        st.json({
            "tool": state["tool_name"], "outcome": state.get("outcome"),
            "latency_ms": state.get("tool_latency_ms"),
            "sources": result.get("sources", []),
            "missing_fields": result.get("missing_fields", []),
            # Staff-only: the reason for a hand-off or reconciliation. Shown here because the staff note
            # is removed from the agent's answer text (agent_loop._fallback_answer uses hide_staff_notes).
            "handoff_reason": state.get("handoff_reason", ""),
        })

if INTERNAL_REVIEW_MODE:
    with st.expander("Trace history (current conversation)"):
        history = trace_history(st.session_state.thread_id)
        if not history:
            st.caption("No persisted trace entries for this conversation yet.")
        for entry in history:
            # Name the order/SKU so each entry is not mistaken for another request's trace.
            details = entry["details"]
            subject = (f"order {details['order_id']}" if details.get("order_id")
                       else details.get("image_sku") or "n/a")
            label = (f"{entry['timestamp']} | {entry['tool'] or 'n/a'} | {subject} | "
                     f"{entry['outcome'] or 'n/a'}")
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
            + ("LLM mode: the model labels each question; all business facts stay local."
               if enabled() else "Local routing enabled; no new model calls.")
        )
    except Exception as exc:
        logging.getLogger(__name__).error("Usage read failed (%s)", type(exc).__name__)
        st.sidebar.error("Usage monitoring is unavailable.")
