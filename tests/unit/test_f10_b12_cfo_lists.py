"""Unit tests for B12 (shipping-fee over-refund rule) and F10 (founder/CFO lists)."""

from decimal import Decimal

from scripts.monitoring.export_client_lists import build_client_lists
from shiokmart.tools import STAFF_NOTE, refund_lines


def test_b12_refund_exceeds_even_with_shipping():
    rows = [{"refund_id": 7019, "refund_date": "2025-06-09", "refund_amount": Decimal("20.33"), "status": "APPROVED"}]
    text, exceeds = refund_lines(rows, total=Decimal("13.08"), dated=True, shipping_fee=Decimal("3.90"))
    assert exceeds is True
    assert f"{STAFF_NOTE}Recorded refund amounts total SGD 20.33" in text
    assert "plus shipping fee SGD 3.90 (SGD 16.98)" in text


def test_b12_refund_within_order_plus_shipping_flags_fault_check():
    rows = [{"refund_id": 7099, "refund_date": "2025-06-10", "refund_amount": Decimal("16.98"), "status": "APPROVED"}]
    text, exceeds = refund_lines(rows, total=Decimal("13.08"), dated=True, shipping_fee=Decimal("3.90"))
    assert exceeds is True
    assert "within order total plus shipping fee SGD 3.90 (SGD 16.98)" in text
    assert "fault was ShiokMart's" in text


def test_b12_refund_free_shipping_exceeds_order_total():
    rows = [{"refund_id": 7100, "refund_date": "2025-06-10", "refund_amount": Decimal("50.00"), "status": "APPROVED"}]
    text, exceeds = refund_lines(rows, total=Decimal("44.93"), dated=True, shipping_fee=Decimal("0.00"))
    assert exceeds is True
    assert "(free shipping)" in text


def test_f10_build_client_lists_collects_all_four_reports():
    catalog = [
        {"sku": "SM-1025", "product_name": "Gula Melaka Granola", "unit_price": Decimal("13.04")},
        {"sku": "SMX-612", "product_name": "Gula Melaka Granola", "unit_price": Decimal("11.74")},
    ]
    orders = [
        {"order_id": 90119, "order_total": Decimal("13.08"), "shipping_fee": Decimal("3.90"), "status": "REFUNDED"},
        {"order_id": 90120, "order_total": Decimal("20.00"), "shipping_fee": Decimal("0.00"), "status": "PARTIAL_REFUND"},
    ]
    refunds = [
        {"refund_id": 7019, "order_id": 90119, "refund_date": "2025-06-09", "refund_amount": Decimal("20.33"),
         "reason": "item melted", "status": "APPROVED"},
        {"refund_id": 7020, "order_id": 90120, "refund_date": "2025-06-10", "refund_amount": Decimal("10.00"),
         "reason": "changed mind", "status": "REJECTED"},
    ]
    reviews = [{"review_id": 60018, "sku": "SM-1046", "rating": 2, "text": "Tastes like it has prawn inside"}]
    labels = [{"sku": "SM-1046", "ingredients": "glutinous rice flour, pandan", "allergens_contains": "none"}]

    lists = build_client_lists(catalog, orders, refunds, reviews, labels)
    assert len(lists["order_vs_refund_mismatches"]) == 1
    assert lists["order_vs_refund_mismatches"][0]["order_id"] == 90120
    assert len(lists["refunds_exceeding_order_total"]) == 1
    assert lists["refunds_exceeding_order_total"][0]["exceeds_even_with_shipping"] is True
    assert len(lists["smx_twin_prices"]) == 1
    assert lists["smx_twin_prices"][0]["price_diff_sgd"] == "1.30"
    assert len(lists["label_vs_review_conflicts"]) == 1
    assert lists["label_vs_review_conflicts"][0]["review_id"] == 60018
