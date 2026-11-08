"""Single-operator demo UI. Do not expose this app publicly without authorization."""

import logging
import uuid

import streamlit as st
from langchain_core.messages import AIMessage, HumanMessage

from langraph_rag_backend import chatbot, safe_message, spend_summary
from shiokmart_data import LocalSources, SourceError
from shiokmart_intent import enabled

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
            st.text(str(message.content))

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
if result.get("image_sku"):
    try:
        image = LocalSources().image_path(result["image_sku"])
        if image:
            with st.expander("Source product label photo (not safety certification)"):
                st.image(str(image), caption=f"label_{result['image_sku']} — verify the physical batch with support")
    except SourceError as exc:
        st.error(str(exc))

if state.get("tool_name"):
    with st.expander("Tool trace"):
        st.json({
            "tool": state["tool_name"], "outcome": state.get("outcome"),
            "latency_ms": state.get("tool_latency_ms"),
            "sources": result.get("sources", []),
            "missing_fields": result.get("missing_fields", []),
        })
try:
    usage = spend_summary()
    st.sidebar.caption(
        f"Local requests: {usage['requests']} · API tokens: "
        f"{usage['input_tokens']} in / {usage['output_tokens']} out · "
        f"API spend/reservations: USD {usage['cost_usd']}\n"
        + ("Optional LLM intent parsing; all business facts stay local."
           if enabled() else "Local routing enabled; no new model calls.")
    )
except Exception as exc:
    logging.getLogger(__name__).error("Usage read failed (%s)", type(exc).__name__)
    st.sidebar.error("Usage monitoring is unavailable.")
