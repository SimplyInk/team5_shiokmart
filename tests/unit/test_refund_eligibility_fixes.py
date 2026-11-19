"""Regression tests for four refund-eligibility bugs found in the main-branch review (19 Nov 2026).

1. Clause 4 read the first "N days" in a message as the days left before expiry ("received 2 days
   ago, best before in 3 months" qualified).
2. A customer's stated timing ("delivered 5 days ago") overrode the order's own estimated delivery
   months earlier, and the reply said "eligible" next to that estimate.
3. A LOST_CLAIM / RTS / EXCEPTION courier record showed "Courier Status: Not found" with no next step.
4. Item storage always fell back to "ambient" (the lookup called a method that does not exist), so a
   frozen order was checked against the 30-day ambient expiry limit.

Offline: a fake repository, courier CSV and verified-facts reader; no MySQL or LLM.
"""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from shiokmart.data import SourceError
from shiokmart.tools import EnquiryTools, expiry_days_remaining, hide_staff_notes, storage_kind
from shiokmart.verified_facts import LabelFact, LabelLookup
from tests.conftest import FakeRepository, sources_in


class StorageFacts:
    """Verified label storage lines by SKU; any other category or SKU has no facts."""

    def __init__(self, storage_by_sku=None, error=None):
        self.storage_by_sku = storage_by_sku or {}
        self.error = error

    def lookup(self, sku, category):
        if self.error:
            raise self.error
        text = self.storage_by_sku.get(sku) if category == "storage" else None
        if text is None:
            return LabelLookup()
        return LabelLookup([LabelFact("A1234", text, f"label_{sku}.jpg", 1, "2026-11-14T10:00", "v1", raw=text)])


def tools_for(tmp_path, status="DELIVERED", storage_by_sku=None, catalog_storage="ambient", facts_error=None):
    repo = FakeRepository()
    repo.product_rows[0]["storage_type"] = catalog_storage
    return EnquiryTools(repo, sources_in(tmp_path, status), StorageFacts(storage_by_sku, facts_error))


# --- 1. Clause 4: only a duration that can be time left counts -----------------------------------

@pytest.mark.parametrize("text, expected", [
    ("I received it 2 days ago and the best before is in 3 months", 90),
    ("delivered 5 days ago, expiry date 60 days away", 60),
    ("expiry date on the packet is 3 weeks away", 21),
    ("the ambient product only has 25 days until expiry", 25),
    ("ordered 2 days ago and it expired already", 0),
    ("expires in 10 days, or maybe 20 days, not sure", None),  # two different numbers: ask, never pick
    ("delivered 3 days ago and the expiry looks short", None),  # only "ago": no time left stated
])
def test_expiry_days_remaining_ignores_past_durations(text, expected):
    assert expiry_days_remaining(text) == expected


def test_long_shelf_life_after_recent_delivery_does_not_qualify(tmp_path):
    scenario = tools_for(tmp_path)._evaluate_refund_scenario(
        "I received it 2 days ago and the best before is in 3 months")
    assert scenario["outcome"] == "ineligible"


def test_short_expiry_with_delivery_days_still_qualifies(tmp_path):
    # REF002 wording: the number tied to expiry (20) is used, not the delivery "3 days ago".
    scenario = tools_for(tmp_path)._evaluate_refund_scenario(
        "It was delivered 3 days ago but I notice the ambient item expires in 20 days.")
    assert scenario["outcome"] == "eligible"
    assert "clause 4" in scenario["answer"]


# --- 2. Stated timing against the order's estimated delivery --------------------------------------

def test_stated_recent_delivery_does_not_override_old_estimate(tmp_path):
    # Courier handover 01/06/2026 -> estimated delivery 03/06/2026, months before today.
    result = tools_for(tmp_path).refund_enquiry_tool(
        100208, query="I want to return an unopened item, it was delivered 5 days ago")
    assert result.outcome == "undetermined"
    assert "Eligibility: undetermined" in result.answer
    assert "our records estimate delivery on 03/06/2026" in result.answer
    assert "qualifies under clause 2" not in result.answer
    assert "delivery_date" in result.missing_fields


def test_stated_timing_inside_window_of_estimate_still_qualifies():
    scenario = {"outcome": "eligible", "answer": "qualifies under clause 2", "handoff_reason": "",
                "missing_fields": [], "window_days": 14}
    today = date(2026, 11, 19)
    assert EnquiryTools._check_stated_timing(scenario, today - timedelta(days=10), today) is scenario
    late = EnquiryTools._check_stated_timing(scenario, today - timedelta(days=15), today)
    assert late["outcome"] == "undetermined"


def test_clause_1_photo_case_respects_24_hour_estimate():
    scenario = {"outcome": "eligible", "answer": "qualifies under clause 1", "handoff_reason": "",
                "missing_fields": [], "window_days": 1}
    today = date(2026, 11, 19)
    late = EnquiryTools._check_stated_timing(scenario, today - timedelta(days=5), today)
    assert late["outcome"] == "undetermined"
    assert "24-hour reporting window" in late["answer"]


def test_timing_free_clause_is_not_affected_by_old_estimate(tmp_path):
    # Clause 3 (wrong item) has no time window, so an old delivery estimate does not change it.
    result = tools_for(tmp_path).refund_enquiry_tool(100208, query="I received the wrong item")
    assert result.outcome == "eligible"
    assert "qualifies under clause 3" in result.answer


# --- 3. Courier LOST_CLAIM / RTS / EXCEPTION ------------------------------------------------------

@pytest.mark.parametrize("status, meaning", [
    ("LOST_CLAIM", "a lost-parcel claim"),
    ("RTS", "the parcel was returned to sender"),
    ("EXCEPTION", "a delivery exception"),
])
def test_courier_problem_shows_real_status_and_next_step(tmp_path, status, meaning):
    result = tools_for(tmp_path, status).refund_enquiry_tool(100208, query="can I get a refund?")
    customer = hide_staff_notes(result.render())
    assert result.outcome == "route_to_backend_cs"
    assert f"Courier Status: {status}" in customer
    assert "Not found" not in customer
    assert f"{meaning} ({status}) for consignment SG1234567890" in customer
    assert "support@shiokmart.sg" in customer
    assert "guarantee" not in customer.lower()  # not in the policy: never promised


def test_courier_problem_cites_the_courier_file_and_policy(tmp_path):
    result = tools_for(tmp_path, "LOST_CLAIM").refund_enquiry_tool(100208, query="refund please")
    assert "shiokmart.orders" in result.sources
    assert any(source.endswith("courier.csv") for source in result.sources)
    assert any("sha256" in source for source in result.sources)
    assert "Details unavailable" not in result.answer
    assert "LOST_CLAIM for consignment SG1234567890" in result.handoff_reason


# --- 4. Item storage: label first, then catalog, never assumed ------------------------------------

@pytest.mark.parametrize("text, kind", [
    ("Keep frozen -18°C", "frozen"),
    ("Keep refrigerated 0-4°C", "chilled"),
    ("Store in a cool, dry place", "ambient"),
    ("chilled", "chilled"),
    ("", ""),
])
def test_storage_kind(text, kind):
    assert storage_kind(text) == kind


def test_label_storage_beats_catalog_column(tmp_path):
    tools = tools_for(tmp_path, storage_by_sku={"SM-1001": "Keep frozen -18°C"}, catalog_storage="ambient")
    assert tools._get_item_storage({"sku": "SM-1001"}) == "frozen"


def test_catalog_storage_used_when_label_unreadable(tmp_path):
    tools = tools_for(tmp_path, catalog_storage="chilled", facts_error=SourceError("down"))
    assert tools._get_item_storage({"sku": "SM-1001"}) == "chilled"


def test_bundle_or_unknown_sku_storage_is_unknown(tmp_path):
    tools = tools_for(tmp_path)
    assert tools._get_item_storage({"sku": "BND-CNY-01"}) == ""
    assert tools._get_item_storage({"sku": "SM-9999"}) == ""


def test_frozen_order_uses_14_day_expiry_limit(tmp_path):
    # 20 days left: qualifies for ambient (< 30) but not for frozen (>= 14).
    tools = tools_for(tmp_path, storage_by_sku={"SM-1001": "Keep frozen -18°C"})
    items = [{"line_id": 1, "sku": "SM-1001", "qty": 1, "unit_price": Decimal("3.50")}]
    scenario = tools._evaluate_refund_scenario("the item expires in 20 days", items=items)
    assert scenario["outcome"] == "ineligible"


def test_unknown_storage_between_limits_goes_to_a_person(tmp_path):
    tools = tools_for(tmp_path)
    items = [{"line_id": 1, "sku": "BND-CNY-01", "qty": 1, "unit_price": Decimal("20.00")}]
    scenario = tools._evaluate_refund_scenario("the item expires in 20 days", items=items)
    assert scenario["outcome"] == "undetermined"
    assert "item_storage" in scenario["missing_fields"]
    # Under 14 days qualifies whatever the storage, so that case is still decided.
    assert tools._evaluate_refund_scenario("the item expires in 10 days", items=items)["outcome"] == "eligible"
