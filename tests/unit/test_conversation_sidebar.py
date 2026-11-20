"""Unit tests for sidebar conversation sorting and descriptive labels in shiokmart/app.py."""

import ast
from pathlib import Path
from PIL import Image


APP_FILE = Path(__file__).resolve().parents[2] / "shiokmart" / "app.py"


def _load_app_helpers():
    """Extract and compile pure helper functions from shiokmart/app.py without running Streamlit."""
    source = APP_FILE.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(APP_FILE))
    targets = {"move_thread_to_front", "format_thread_label", "resolve_locked_thread_label"}
    selected = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in targets
    ]
    module = ast.Module(body=selected, type_ignores=[])
    namespace: dict = {}
    exec(compile(module, str(APP_FILE), "exec"), namespace)
    return (
        namespace["move_thread_to_front"],
        namespace["format_thread_label"],
        namespace["resolve_locked_thread_label"],
    )


move_thread_to_front, format_thread_label, resolve_locked_thread_label = _load_app_helpers()


def test_move_thread_to_front_places_new_and_active_threads_first():
    """Golden: new chats and newly active existing threads move to index 0 without duplicates."""
    threads = ["t1", "t2", "t3"]
    assert move_thread_to_front(threads, "t4") == ["t4", "t1", "t2", "t3"]
    assert move_thread_to_front(["t4", "t1", "t2", "t3"], "t2") == ["t2", "t4", "t1", "t3"]


def test_format_thread_label_golden_cases():
    """Golden: descriptive, PII-safe labels derived from structured ChatState fields."""
    assert format_thread_label(None) == "New chat"
    assert format_thread_label({"messages": []}) == "New chat"

    assert format_thread_label({
        "messages": ["hi"],
        "intent": "product",
        "confirmed_sku": "sm-1001",
    }) == "Product Info · SM-1001"

    assert format_thread_label({
        "messages": ["hi"],
        "intent": "order",
        "order_id": 12345678,
    }) == "Order · #12345678"

    assert format_thread_label({
        "messages": ["hi"],
        "intent": "refund",
        "refund_id": 9001,
    }) == "Refund · #9001"

    assert format_thread_label({
        "messages": ["hi"],
        "intent": "refund",
    }) == "Refund Status"

    assert format_thread_label({
        "messages": ["hi"],
        "intent": "product",
        "product_query": "organic pandan kaya spread",
    }) == "Product Info"

    assert format_thread_label({
        "messages": ["hi"],
        "intent": "unsupported",
    }) == "General Enquiry"


def test_app_wires_most_recently_active_sorting_and_labels():
    """app.py uses move_thread_to_front and format_thread_label for sidebar rendering."""
    source = APP_FILE.read_text(encoding="utf-8")
    assert "move_thread_to_front(st.session_state.chat_threads, new_id)" in source
    assert "move_thread_to_front(\n        st.session_state.chat_threads, st.session_state.thread_id" in source
    assert "format_thread_label(updated_state)" in source
    assert "format_thread_label(state)" in source


def test_format_thread_label_never_leaks_raw_user_pii():
    """Regression: raw product_query text with names/phones/emails must never appear in labels."""
    pii_queries = [
        "Hi I'm Tan Ah Kow 91234567, is kaya toast halal?",
        "my email is tan@example.com does the otah have peanut",
        "Ahmad bin Ali here, do you sell durian mochi",
    ]
    for raw_query in pii_queries:
        label = format_thread_label({
            "messages": [raw_query],
            "intent": "product",
            "product_query": raw_query,
        })
        assert label == "Product Info"
        for token in ("Tan", "91234567", "tan@example.com", "Ahmad", "Ali"):
            assert token not in label


def test_resolve_locked_thread_label_locks_after_first_turn_and_disambiguates():
    """Golden: first non-empty turn locks the label; duplicates get a numeric suffix."""
    labels = {"t1": "New chat", "t2": "Order · #12345678"}

    # Turn 1 sets and locks the label for t1
    first = resolve_locked_thread_label(labels, "t1", "General Enquiry")
    assert first == "General Enquiry"
    labels["t1"] = first

    # Subsequent turn on t1 must NOT overwrite the locked label
    second = resolve_locked_thread_label(labels, "t1", "Product Info · SM-1001")
    assert second == "General Enquiry"

    # A new thread t3 with the same generic label gets disambiguated
    labels["t3"] = "New chat"
    assert resolve_locked_thread_label(labels, "t3", "General Enquiry") == "General Enquiry (2)"


def test_resolve_locked_thread_label_after_session_restore():
    """Restoring via ?chat= starts with empty labels, computes once from state, then locks."""
    restored_labels: dict[str, str] = {}
    restored_label = resolve_locked_thread_label(restored_labels, "restored-tid", "Order · #12345678")
    assert restored_label == "Order · #12345678"
    restored_labels["restored-tid"] = restored_label

    # Subsequent turns in the restored session keep the locked label
    assert (
        resolve_locked_thread_label(restored_labels, "restored-tid", "Product Info · SM-1001")
        == "Order · #12345678"
    )


def test_app_wires_sidebar_ux_without_deprecated_width_arg():
    """app.py renders full-width sidebar controls and footer URL note using width='stretch'."""
    source = APP_FILE.read_text(encoding="utf-8")
    assert 'st.button("+ New chat", width="stretch", type="primary")' in source
    assert 'st.caption("Recent chats")' in source
    assert "use_container_width" not in source


def test_sidebar_uses_transparent_png_while_favicon_stays_ico():
    """Sidebar header uses sidebar_icon.png (46px) and page_icon keeps shiokmart-icon.ico."""
    sidebar_icon = Path(__file__).resolve().parents[2] / "shiokmart" / "assets" / "sidebar_icon.png"
    assert sidebar_icon.exists(), f"Missing {sidebar_icon}"
    with Image.open(sidebar_icon) as img:
        assert img.mode == "RGBA"
        assert img.width == img.height
        assert img.getpixel((0, 0))[3] == 0

    source = APP_FILE.read_text(encoding="utf-8")
    assert 'FAVICON_PATH = ASSETS_DIR / "shiokmart-icon.ico"' in source
    assert 'SIDEBAR_ICON_PATH = ASSETS_DIR / "sidebar_icon.png"' in source
