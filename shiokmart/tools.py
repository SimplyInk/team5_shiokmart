"""Read-only enquiry tools and deterministic business rules."""

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
import re
from typing import Any

from shiokmart.data import CommerceRepository, LocalSources, SourceError
from shiokmart.guardrails import output_guard

ORDER_STATUSES = {"DELIVERED", "CANCELLED", "REFUND", "REFUNDED", "PARTIAL_REFUND",
                  "PENDING", "SHIPPED", "PROCESSING"}
REFUND_STATUSES = {"APPROVED", "REJECTED", "PENDING"}


@dataclass
class ToolResult:
    outcome: str
    answer: str
    sources: list[str] = field(default_factory=list)
    candidates: list[dict[str, str]] = field(default_factory=list)
    image_sku: str = ""
    sku: str = ""  # the single product answered, kept for follow-up questions
    business_status: str = ""
    missing_fields: list[str] = field(default_factory=list)
    handoff_reason: str = ""
    order_id: int | None = None

    def render(self) -> str:
        citation = "\n\nSources: " + "; ".join(self.sources) if self.sources else ""
        return output_guard(self.answer + citation)


def money(value: object) -> Decimal:
    try:
        amount = Decimal(str(value))
    except InvalidOperation as exc:
        raise SourceError("A monetary value is invalid; manual review is needed.") from exc
    if not amount.is_finite() or amount < 0:
        raise SourceError("A monetary value is invalid; manual review is needed.")
    return amount


def refund_lines(rows: list[dict[str, Any]], total: object) -> tuple[str, bool]:
    if not rows:
        return "No refund record was found; a refund status cannot be inferred.", False
    lines = []
    recorded_total = Decimal(0)
    for row in rows:
        amount = money(row["refund_amount"])
        recorded_total += amount
        status = row["status"]
        if status not in REFUND_STATUSES:
            raise SourceError("Refund status is unknown; manual review is required.")
        lines.append(f"Refund {row['refund_id']}: {status}; SGD {amount:.2f}; {row['refund_date']}.")
    exceeds = recorded_total > money(total)
    if exceeds:
        lines.append(
            f"Recorded refund amounts total SGD {recorded_total:.2f}, exceeding the "
            f"original order total SGD {money(total):.2f}. Manual reconciliation is needed. "
            "This is a sum of recorded amounts, including pending/rejected records, not money paid."
        )
    return "\n".join(lines), exceeds


LABEL_FACTS = {"halal": ("halal_status", "Halal"), "expiry": ("best_before", "Best before"),
               "ingredients": ("ingredients", "Ingredients")}


class EnquiryTools:
    def __init__(self, repository: CommerceRepository | None = None,
                 sources: LocalSources | None = None):
        self.repository = repository or CommerceRepository()
        self.sources = sources or LocalSources()

    def product_enquiry_tool(self, query: str, confirmed: bool = False,
                             read_label: str | bool = "") -> ToolResult:
        products = self.repository.products(query)
        if not products:
            return ToolResult("not_found", "No catalog match. Please check the product name or SKU.",
                              ["shiokmart.catalog"])
        candidates = [{"sku": row["sku"], "name": output_guard(row["product_name"])}
                      for row in products]
        if len(products) > 1:
            names = "\n".join(f"- {row['name']} ({row['sku']})" for row in candidates)
            return ToolResult("ambiguous",
                              "Several products match. Please pick one by SKU:\n" + names,
                              ["shiokmart.catalog"], candidates=candidates)
        row = products[0]
        topic = "label" if read_label is True else read_label
        if topic in LABEL_FACTS:
            return self.label_fact(row, topic)
        answer = (
            f"{row['product_name']} ({row['sku']})\n"
            f"Brand: {row['brand']}\nPrice: SGD {money(row['unit_price']):.2f}\n"
            f"Catalog net weight: {row['net_weight_g']} g\n"
            f"Catalog storage: {row['storage_type']}; catalog status: {row['status']}."
        )
        if row["net_weight_g"] is None:
            answer = answer.replace("None g", "not available")
        sources = ["shiokmart.catalog"]
        outcome = "found"
        if read_label:
            try:
                label = self.sources.label(row["sku"])
                # Verified label facts are quoted, never turned into safety claims or expiry guarantees.
                answer += (
                    f"\nLabel (verified): {label['text']}\n{label['warning']}"
                    "\nIf the label and catalog differ, neither is silently substituted; "
                    "customer support must verify the physical batch."
                )
                sources.append(str(label["source"]))
            except SourceError as exc:
                answer += f"\n{exc}"
                outcome = "undetermined"
        return self.with_image(ToolResult(outcome, answer, sources), row["sku"])

    def with_image(self, result: ToolResult, sku: str) -> ToolResult:
        result.sku = sku
        image = self.sources.image_path(sku)
        if image:
            name = (str(image.relative_to(self.sources.config.image_dir))
                    if image.is_relative_to(self.sources.config.image_dir) else image.name)
            if name not in result.sources:
                result.sources.append(name)
            result.image_sku = sku
        return result

    def label_fact(self, row: dict[str, Any], topic: str) -> ToolResult:
        """Answer only the label fact that was asked, from the verified record."""
        key, name = LABEL_FACTS[topic]
        title = f"{row['product_name']} ({row['sku']})"
        try:
            label = self.sources.label(row["sku"])
        except SourceError as exc:
            return ToolResult("undetermined", f"{title}\n{exc}", ["shiokmart.catalog"],
                              sku=row["sku"])
        value = label["facts"].get(key)
        answer = f"{title}\n{name}: {value}" if value else f"{title}\n{name} is not on the label record."
        return self.with_image(ToolResult("found", answer, [str(label["source"])]), row["sku"])

    def _order_context(self, order_id: int | None, consignment: str | None
                       ) -> tuple[dict[str, Any] | None, list[dict[str, str]], list[str]]:
        courier_rows, source = self.sources.courier(order_id, consignment)
        if consignment:
            refs = {row["order_ref"] for row in courier_rows}
            if not refs:
                return None, [], [source]
            if len(refs) != 1:
                raise SourceError("Consignment maps to multiple orders; manual review is needed.")
            order_id = int(next(iter(refs)).removeprefix("SM-"))
            # Resolve every shipment for the order, not only the supplied consignment.
            courier_rows, source = self.sources.courier(order_id)
        if order_id is None or order_id <= 0:
            raise SourceError("Please provide a valid order ID or consignment number.")
        return self.repository.order(order_id), courier_rows, ["shiokmart.orders", source]

    def order_enquiry_tool(self, order_id: int | None = None,
                           consignment: str | None = None) -> ToolResult:
        order, courier, sources = self._order_context(order_id, consignment)
        if order is None:
            return ToolResult("not_found", "No matching order was found. Please verify the identifier.", sources)
        status = order["status"]
        if status not in ORDER_STATUSES:
            return ToolResult("undetermined", "Order status is unknown; manual review is needed.", sources)
        answer = (
            f"Order {order['order_id']} ({order['order_date']})\nOrder status: {status}.\n"
            f"Order total: SGD {money(order['order_total']):.2f}; "
            f"shipping fee: SGD {money(order['shipping_fee']):.2f}; channel: {order['channel']}."
        )
        statuses = {row["delivery_status"] for row in courier}
        if len(statuses) > 1:
            answer += "\nCourier shipments disagree; an overall delivery status is undetermined."
        elif courier:
            answer += f"\nDelivery status: {courier[0]['delivery_status']} (courier CSV takes precedence)."
            if courier[0]["delivery_status"] != status:
                answer += f"\nConflict: orders reports {status}; matching courier data is trusted for delivery only."
        else:
            answer += f"\nNo courier match (June-only coverage). Using orders status: {status}."
        for row in courier:
            answer += f"\nConsignment {row['consignment_no']}: {row['delivery_status']} ({row['courier']})."
        items = self.repository.items(order["order_id"])
        sources.append("shiokmart.order_items")
        if not items:
            answer += "\nNo order items were found."
        for item in items:
            qty = item["qty"]
            if not isinstance(qty, int) or qty <= 0:
                raise SourceError("An order item quantity is invalid; manual review is needed.")
            subtotal = money(item["unit_price"]) * qty
            answer += f"\nItem {item['sku']}: quantity {qty}, line total SGD {subtotal:.2f}."
            if item["sku"].startswith("BND-"):
                answer += " Bundle details require manual review (legacy system)."
        if status in {"REFUND", "REFUNDED", "PARTIAL_REFUND"}:
            text, _ = refund_lines(self.repository.refunds(order["order_id"]), order["order_total"])
            answer += "\n" + text
            sources.append("shiokmart.refunds")
        return ToolResult("undetermined" if len(statuses) > 1 else "found",
                          answer, sources, business_status=status, order_id=order["order_id"])

    def refund_enquiry_tool(self, order_id: int) -> ToolResult:
        order, courier, sources = self._order_context(order_id, None)
        if order is None:
            return ToolResult("not_found", "No matching order was found. Please verify the order ID.", sources)
        refunds = self.repository.refunds(order_id)
        text, exceeds = refund_lines(refunds, order["order_total"])
        sources.append("shiokmart.refunds")
        policy = self.sources.policy()
        sources.append(f"{policy['source']} (sha256 {policy['version']})")
        statuses = {row["delivery_status"] for row in courier}
        status = order["status"]
        reason = ""
        outcome = "undetermined"
        if status not in ORDER_STATUSES:
            reason = "The order status is unknown."
        elif not courier:
            reason = "Courier delivery evidence is missing; order date is not proof of delivery date."
        elif len(statuses) != 1:
            reason = "Courier shipments have conflicting delivery statuses."
        elif status != "DELIVERED" and statuses != {status}:
            reason = "Orders and courier statuses conflict; delivery precedence cannot determine refund eligibility."
        elif status != "DELIVERED" or not statuses.issubset({"DELIVERED", "LOST_CLAIM"}):
            if status == "DELIVERED" and statuses != {"DELIVERED"}:
                reason = "Orders and courier statuses conflict; manual review is required."
            else:
                outcome = "ineligible"
                reason = "The required delivered-order / delivered-or-lost-claim courier condition is not met."
        else:
            windows = sorted(set(re.findall(r"\b(\d+)[ -]day\b", policy["text"], re.I)),
                             key=int)
            conflict = (
                f"The supplied policy conflicts on {' versus '.join(windows)} days; "
                "the more generous window must be honoured, not silently narrowed."
                if len(windows) > 1 else
                "The supplied policy and incomplete requirement 3.6 need manual assessment."
            )
            policy_state = "a draft" if re.search(r"\bdraft\b", policy["text"], re.I) else "not approved for automated eligibility"
            reason = (
                "The delivery-status condition is met, but final eligibility is undetermined. "
                f"The policy is {policy_state} and the delivery date, reported date, item condition, "
                f"photo evidence and batch expiry have not been verified. {conflict}"
            )
        if exceeds:
            outcome = "undetermined"
            reason += " Recorded refunds exceed the order value and require reconciliation."
        answer = (
            f"Order {order_id}; orders status: {status}; "
            f"courier status: {', '.join(sorted(statuses)) or 'not found'}.\n{text}\n"
            f"Eligibility: {outcome}. {reason}\n"
            "No refund has been initiated. Contact customer support for a policy assessment."
        )
        # Only expose customer-relevant policy clauses, not internal document notes.
        clauses = [line for line in policy["text"].splitlines()
                   if line[:2] in {"1.", "2.", "3.", "4.", "5.", "6."}]
        answer += "\nPolicy reference (draft, subject to review):\n" + "\n".join(clauses)
        return ToolResult(outcome, answer, sources, business_status=outcome,
                          missing_fields=["delivery_date", "report_date", "item_condition",
                                          "photo_evidence", "batch_expiry"],
                          handoff_reason=reason)
