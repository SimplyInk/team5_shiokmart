import os
import re
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

os.environ.setdefault("ENABLE_LLM_ROUTING", "false")
os.environ.setdefault("ENABLE_AGENT_LOOP", "false")

from shiokmart.config import settings
from shiokmart.data import CommerceRepository, LocalSources

POLICY = (
    "SHIOKMART RETURNS & REFUNDS POLICY (v3 DRAFT)\n"
    "1. Perishable items: within 24h with photo evidence.\n"
    "2. Ambient items: 7-day window, unopened only.\n"
    "NOTE (internal): v2 policy says 14-day; honour whichever is more generous.\n"
)


class FakeRepository(CommerceRepository):
    def __init__(self):
        self.product_rows = [
            {"sku": "SM-1001", "product_name": "Demo Snack", "brand": "Demo",
             "unit_price": Decimal("3.50"), "net_weight_g": 100,
             "storage_type": "ambient", "status": "ACTIVE"}
        ]
        self.order_row = {
            "order_id": 100208, "order_date": "2026-06-01", "order_total": Decimal("10.00"),
            "shipping_fee": Decimal("1.00"), "channel": "APP", "status": "DELIVERED",
        }
        self.item_rows = [{"line_id": 1, "sku": "SM-1001", "qty": 2,
                           "unit_price": Decimal("3.50")}]
        self.refund_rows = []
        self.calls = []

    def products(self, query):
        self.calls.append(("products", query))
        if re.fullmatch(r"SMX?-\d{3,6}", query, re.I):
            return [r for r in self.product_rows
                    if query.upper() in (r["sku"].upper(), r.get("alias_of", "").upper())]
        terms = re.findall(r"[\w'-]+(?:\.[\w'-]+)*", query.lower())
        if not terms:
            return []
        return [r for r in self.product_rows if all(t in r["product_name"].lower() for t in terms)]

    def order(self, order_id):
        self.calls.append(("order", order_id))
        return self.order_row

    def items(self, order_id):
        self.calls.append(("items", order_id))
        return self.item_rows

    def refunds(self, order_id):
        self.calls.append(("refunds", order_id))
        return [
            r for r in self.refund_rows
            if "order_id" not in r or int(r["order_id"]) == int(order_id)
        ]

    def refund_by_id(self, refund_id):
        self.calls.append(("refund_by_id", refund_id))
        for row in self.refund_rows:
            if int(row["refund_id"]) == int(refund_id):
                return row
        return None


def sources_in(folder: Path, status: str = "DELIVERED") -> LocalSources:
    csv = folder / "courier.csv"
    csv.write_text(
        "consignment_no,order_ref,handover_date,courier,delivery_status\n"
        f"SG1234567890,SM-100208,2026-06-01,DemoCourier,{status}\n", encoding="utf-8"
    )
    policy = folder / "policy.txt"
    policy.write_text(POLICY, encoding="utf-8")
    return LocalSources(replace(settings, courier_file=csv, policy_file=policy, image_dir=folder))
