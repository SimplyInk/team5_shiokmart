"""The staff-only tool trace shows the hand-off reason; the customer answer path does not add it."""

from pathlib import Path

APP_FILE = Path(__file__).resolve().parents[2] / "shiokmart" / "app.py"


def test_tool_trace_panel_includes_handoff_reason_inside_internal_block():
    source = APP_FILE.read_text(encoding="utf-8")
    start = source.index('if INTERNAL_REVIEW_MODE and state.get("tool_name"):')
    end = source.index('if INTERNAL_REVIEW_MODE:', start)
    block = source[start:end]
    assert '"handoff_reason": state.get("handoff_reason", "")' in block


def test_customer_answer_function_does_not_read_handoff_reason():
    source = APP_FILE.read_text(encoding="utf-8")
    start = source.index("def customer_visible_answer(")
    end = source.index("\ndef ", start + 1)
    assert "handoff_reason" not in source[start:end]
