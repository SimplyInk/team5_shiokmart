"""Unit tests for refund_id lookup without order_id and order/refund ID mismatch detection."""

from decimal import Decimal

from langchain_core.messages import HumanMessage

from shiokmart.backend import route
from shiokmart.tools import EnquiryTools
from tests.conftest import FakeRepository, sources_in


def test_refund_by_id_tool_found_calls_refund_by_id_once(tmp_path):
    repo = FakeRepository()
    repo.refund_rows = [
        {"refund_id": 7005, "order_id": 100208, "refund_date": "2026-06-10",
         "refund_amount": Decimal("10.00"), "status": "PENDING"}
    ]
    tools = EnquiryTools(repo, sources_in(tmp_path))
    result = tools.refund_by_id_tool(7005, query="where is my refund 7005?")
    assert result.outcome == "found"
    assert "Order 100208 refund status:" in result.answer
    assert "Refund 7005: PENDING" in result.answer
    assert "shiokmart.refunds" in result.sources
    assert repo.calls.count(("refund_by_id", 7005)) == 1


def test_refund_by_id_tool_not_found(tmp_path):
    repo = FakeRepository()
    repo.refund_rows = []
    tools = EnquiryTools(repo, sources_in(tmp_path))
    result = tools.refund_by_id_tool(9999, query="check refund 9999")
    assert result.outcome == "not_found"
    assert "9999" in result.answer
    assert "shiokmart.refunds" in result.sources


def test_refund_enquiry_flags_mismatched_refund_id_when_order_has_no_refunds(tmp_path):
    repo = FakeRepository()
    # Order 100208 has NO refunds; refund 7001 belongs to order 90017.
    repo.refund_rows = [
        {"refund_id": 7001, "order_id": 90017, "refund_date": "2026-06-05",
         "refund_amount": Decimal("10.00"), "status": "REJECTED"}
    ]
    tools = EnquiryTools(repo, sources_in(tmp_path))
    result = tools.refund_enquiry_tool(100208, status_only=True, refund_id=7001)
    assert result.outcome == "clarification"
    assert "Refund 7001 is not linked to order 100208." in result.answer
    assert "90017" not in result.answer


def test_route_extracts_refund_id_without_order_id():
    routed = route({"messages": [HumanMessage(content="where is my refund 7005?")]})
    assert routed["intent"] == "refund"
    assert routed["refund_id"] == 7005
    assert routed["order_id"] is None
    assert routed["outcome"] == ""


def test_route_extracts_both_order_and_refund_id():
    routed = route({"messages": [HumanMessage(content="is refund 7001 for order 90002?")]})
    assert routed["intent"] == "refund"
    assert routed["order_id"] == 90002
    assert routed["refund_id"] == 7001


def test_route_does_not_treat_order_id_after_refund_as_refund_id():
    routed = route({"messages": [HumanMessage(content="refund 90036 status")]})
    assert routed["intent"] == "refund"
    assert routed["order_id"] == 90036
    assert routed["refund_id"] is None


def test_route_does_not_treat_date_after_refund_as_refund_id():
    routed = route({"messages": [HumanMessage(content="refund 2026-06-10 not received")]})
    assert routed["intent"] == "refund"
    assert routed["order_id"] is None
    assert routed["refund_id"] is None


def test_route_rejects_refund_id_with_consignment():
    routed = route({"messages": [HumanMessage(content="refund 7005 for SG1655061608")]})
    assert routed["outcome"] == "clarification"
    assert "one order ID, refund ID, or consignment number at a time" in routed["answer"]
