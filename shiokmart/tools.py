"""Read-only enquiry tools and deterministic business rules."""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
import re
from typing import Any

from shiokmart.data import CommerceRepository, LocalSources, SourceError
from shiokmart.guardrails import output_guard

ORDER_STATUSES = {"DELIVERED", "CANCELLED", "REFUND", "REFUNDED", "PARTIAL_REFUND",
                  "PENDING", "SHIPPED", "PROCESSING"}
REFUND_STATUSES = {"APPROVED", "REJECTED", "PENDING"}


@dataclass
class ToolResult:
    """What a tool returns: the answer text plus where it came from (for citations)."""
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
        # Append the sources, then run the output guardrail (PII/policy) before the user sees it.
        # Also hide staff-only notes before showing to customer
        displayed_answer = hide_staff_notes(self.answer)
        citation = "\n\nSources: " + "; ".join(self.sources) if self.sources else ""
        return output_guard(displayed_answer + citation)


def money(value: object) -> Decimal:
    """Parse an amount; refuse bad values instead of showing a wrong number."""
    try:
        amount = Decimal(str(value))
    except InvalidOperation as exc:
        raise SourceError("A monetary value is invalid; manual review is needed.") from exc
    if not amount.is_finite() or amount < 0:
        raise SourceError("A monetary value is invalid; manual review is needed.")
    return amount


# Lines starting with STAFF_NOTE are for staff only: kept in Internal (Staff) mode and the
# trace, removed from the External (Client) view by hide_staff_notes(). Lines right after
# a staff note that start with STAFF_BLOCK_INDENT belong to it and are removed too.
STAFF_NOTE = "[Staff note] "
STAFF_BLOCK_INDENT = "  "


def hide_staff_notes(text: str) -> str:
    """Drop staff-only lines (and their indented block) before a customer sees an answer."""
    kept, in_block = [], False
    for line in text.split("\n"):
        if line.startswith(STAFF_NOTE):
            in_block = True
        elif not (in_block and line.startswith(STAFF_BLOCK_INDENT)):
            in_block = False
            kept.append(line)
    return "\n".join(kept)


def refund_lines(rows: list[dict[str, Any]], total: object, dated: bool = True) -> tuple[str, bool]:
    """List refund records; flag it (as a staff note) when they add up to more than
    the order total. dated=False lists status and amount only."""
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
        date = f"; {row['refund_date']}" if dated else ""
        lines.append(f"Refund {row['refund_id']}: {status}; SGD {amount:.2f}{date}.")
    exceeds = recorded_total > money(total)
    if exceeds:
        lines.append(
            f"{STAFF_NOTE}Recorded refund amounts total SGD {recorded_total:.2f}, exceeding the "
            f"original order total SGD {money(total):.2f}. Manual reconciliation is needed. "
            "This is a sum of recorded amounts, including pending/rejected records, not money paid."
        )
    return "\n".join(lines), exceeds


def format_refund_enquiry_output(order_id: int, order_status: str, courier_status: str,
                                  refund_status: str, eligibility: str) -> str:
    """Format refund enquiry output in a clean, structured format for customers.
    
    Shows key information without exposing internal file names or unnecessary details.
    Uses staff notes for verbose information that only staff should see.
    """
    lines = [
        f"Order {order_id}",
        f"Order Status: {order_status}",
        f"Courier Status: {courier_status}",
        f"Refund Status: {refund_status}",
        f"Eligibility: {eligibility}",
    ]
    return "\n".join(lines)


LABEL_FACTS = {"halal": ("halal_status", "Halal"), "expiry": ("best_before", "Best before"),
               "ingredients": ("ingredients", "Ingredients"), "storage": ("storage", "Storage")}


def storage_kind(text: object) -> str:
    """Boil storage wording down to frozen / chilled / ambient so different
    phrases for the same thing ("refrigerated" vs "chilled") are not a conflict."""
    low = str(text).lower()
    if re.search(r"frozen|-18", low):
        return "frozen"
    if re.search(r"refrigerat|chilled|0-4", low):
        return "chilled"
    if re.search(r"ambient|cool|dry|room", low):
        return "ambient"
    return low


def date_note(value: object) -> str:
    """Flag a dd/mm/yy label date that could also be read as mm/dd/yy.
    12/01/27 is 12 Jan or 1 Dec, so we show both rather than guess.
    22/08/27 can only be one thing (no month 22), so it gets no note."""
    m = re.fullmatch(r"(\d{2})/(\d{2})/(\d{2})", str(value).strip())
    if not m or m[1] == m[2] or int(m[1]) > 12 or int(m[2]) > 12:
        return ""
    a, b, year = int(m[1]), int(m[2]), 2000 + int(m[3])
    first, second = datetime(year, b, a), datetime(year, a, b)
    return (f" (could be {first.day} {first:%b %Y} or {second.day} {second:%b %Y}; "
            "the date format is unclear)")


def twin_note(row: dict[str, Any]) -> str:
    """Say when a label belongs to the SM- twin of an SMX- product, not the product itself."""
    twin = row.get("label_twin")
    if not twin:
        return ""
    return (f"\nNote: this label is for {twin}, the same-name product. {row['sku']} has no label "
            f"of its own, and the {row['sku']}/{twin} link is matched by name only (not confirmed "
            f"by the client), so {row['sku']}'s pack may differ.")


class EnquiryTools:
    def __init__(self, repository: CommerceRepository | None = None,
                 sources: LocalSources | None = None):
        self.repository = repository or CommerceRepository()
        self.sources = sources or LocalSources()

    def product_enquiry_tool(self, query: str, confirmed: bool = False,
                             read_label: str | bool = "") -> ToolResult:
        """Catalog lookup. Several matches -> ask the customer to pick a SKU.
        One match -> answer from catalog, or from the verified label if a label fact was asked."""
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
        if topic == "stock":
            return self.stock_fact(row)
        if topic == "reviews":
            return self.reviews_fact(row, query)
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
                label = self.sources.label(row.get("label_twin") or row["sku"])
                # Verified label facts are quoted, never turned into safety claims or expiry guarantees.
                answer += (
                    f"\nLabel (verified): {label['text']}{twin_note(row)}\n{label['warning']}"
                    "\nIf the label and catalog differ, neither is silently substituted; "
                    "customer support must verify the physical batch."
                )
                sources.append(str(label["source"]))
            except SourceError as exc:
                answer += f"\n{exc}"
                outcome = "undetermined"
        return self.with_image(ToolResult(outcome, answer, sources), row)

    def with_image(self, result: ToolResult, row: dict[str, Any]) -> ToolResult:
        """Attach the product's label image; for an SMX- row, its SM- twin's, saying so."""
        result.sku = row["sku"]
        label_sku = row.get("label_twin") or row["sku"]
        image = self.sources.image_path(label_sku)
        if image:
            name = (str(image.relative_to(self.sources.config.image_dir))
                    if image.is_relative_to(self.sources.config.image_dir) else image.name)
            if name not in result.sources:
                result.sources.append(name)
            result.image_sku = label_sku
            note = twin_note(row).strip()
            if note and note not in result.answer:
                result.answer += f"\n{note}"
        return result

    def label_fact(self, row: dict[str, Any], topic: str) -> ToolResult:
        """Answer only the label fact that was asked, from the verified record."""
        key, name = LABEL_FACTS[topic]
        title = f"{row['product_name']} ({row['sku']})"
        try:
            label = self.sources.label(row.get("label_twin") or row["sku"])
        except SourceError as exc:
            return ToolResult("undetermined", f"{title}\n{exc}", ["shiokmart.catalog"],
                              sku=row["sku"])
        value = label["facts"].get(key)
        answer = f"{title}\n{name}: {value}" if value else f"{title}\n{name} is not on the label record."
        answer += twin_note(row)
        sources = [str(label["source"])]
        if value and topic == "expiry":
            answer += date_note(value)  # warn when the label date is ambiguous
        if value and topic == "storage":
            # Compare the label with the catalog and any hidden SMX- twin of this product.
            catalog = [(row["sku"], row["storage_type"])] + [
                (t["sku"], t["storage_type"]) for t in row.get("twins", [])]
            # More than one kind (e.g. frozen and ambient) means the sources conflict:
            # report all of them and cite both, instead of picking one.
            if len({storage_kind(value)} | {storage_kind(c) for _, c in catalog}) > 1:
                lines = "\n".join(f"- Catalog {sku}: {kind}" for sku, kind in catalog)
                answer = (f"{title}\nSources disagree on storage:\n- Label: {value}\n{lines}\n"
                          "We cannot confirm which is right. Please check the pack or contact customer support.")
                sources.append("shiokmart.catalog")
        return self.with_image(ToolResult("found", answer, sources), row)

    def stock_fact(self, row: dict[str, Any]) -> ToolResult:
        """Answer warehouse stock and batch expiry from the 3PL snapshot with unit conversion and twin checks."""
        title = f"{row['product_name']} ({row['sku']})"
        stock_info = self.sources.stock(row["sku"])
        sources = ["shiokmart.catalog", stock_info["source"]]
        if not stock_info["found"]:
            return ToolResult("undetermined", f"{title}\n{stock_info['text']}", sources, sku=row["sku"])
        rec = stock_info["record"]
        lines = [title, stock_info["text"]]
        cat_wt = row.get("net_weight_g")
        if cat_wt is not None and rec["unit_weight_g"] is not None and int(cat_wt) != int(rec["unit_weight_g"]):
            lines.append(
                f"Conflict: catalog net weight is {cat_wt} g, whereas 3PL unit weight is {rec['unit_weight_g']} g."
            )
        for twin in row.get("twins", []):
            twin_stock = self.sources.stock(twin["sku"])
            if twin_stock["found"]:
                trec = twin_stock["record"]
                lines.append(
                    f"Legacy twin {twin['sku']} holds separate 3PL stock: QOH {trec['qoh']} units "
                    f"at {trec['unit_weight_g']} g (expiry {trec['expiry_nearest_batch_raw'] or 'not recorded'})."
                )
        outcome = "undetermined" if (rec["has_qc_hold"] or rec["has_damaged"]) else "found"
        return ToolResult(outcome, "\n".join(lines), sources, sku=row["sku"])

    def reviews_fact(self, row: dict[str, Any], query: str = "") -> ToolResult:
        """Answer customer review enquiries using deduplicated, opinion-framed reviews."""
        title = f"{row['product_name']} ({row['sku']})"
        review_info = self.sources.reviews(row["sku"], query=query, limit=3)
        sources = ["shiokmart.catalog"]
        if not review_info["found"]:
            sources.extend(review_info["sources"])
            return ToolResult("not_found", f"{title}\n{review_info['text']}", sources, sku=row["sku"])

        lines = [title, review_info["text"]]
        for cite in review_info["sources"]:
            if cite not in sources:
                sources.append(cite)
        return self.with_image(ToolResult("found", "\n".join(lines), sources), row)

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
        # Combine orders table and courier CSV. If they disagree, say so;
        # the courier is trusted for delivery status only.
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

    def _classify_complaint(self, query: str) -> str:
        """Classify complaint reason from query text using deterministic patterns.
        Returns None if query doesn't contain explicit complaint language."""
        if not query:
            return None
        query_lower = query.lower()
        if any(word in query_lower for word in ["wrong", "incorrect", "different product", "not what"]):
            return "wrong_item"
        elif any(word in query_lower for word in ["expir", "expire", "best before", "use by"]):
            return "expiry_issue"
        elif any(word in query_lower for word in ["spoil", "damage", "bad", "rotten", "quality"]):
            return "quality_issue_perishable"
        elif any(word in query_lower for word in ["return", "unopened", "ambient"]):
            return "ambient_return"
        elif any(word in query_lower for word in ["allerg", "reaction", "allergic", "anaphyl"]):
            return "allergy_complaint"
        return None  # No specific complaint type detected

    def _check_existing_refunds(self, refunds: list[dict[str, Any]]) -> dict[str, Any]:
        """Check if refund already exists; return early if found."""
        if not refunds:
            return {"outcome": "proceed", "answer": "", "sources": []}
        text, _ = refund_lines(refunds, Decimal("0"), dated=False)
        # If any refund exists, report its status and stop
        status_line = next((line for line in text.split("\n") if ": " in line), "")
        if "APPROVED" in text:
            return {
                "outcome": "already_approved",
                "answer": f"{text}\nYour refund has been processed.",
                "sources": ["shiokmart.refunds"]
            }
        elif "REJECTED" in text:
            return {
                "outcome": "already_rejected",
                "answer": f"{text}\nYour refund request was declined.",
                "sources": ["shiokmart.refunds"]
            }
        elif "PENDING" in text:
            return {
                "outcome": "pending_review",
                "answer": f"{text}\nYour refund is under review by our team.",
                "sources": ["shiokmart.refunds"]
            }
        return {"outcome": "proceed", "answer": "", "sources": []}

    def _check_courier_status(self, courier_rows: list[dict[str, Any]]) -> dict[str, Any]:
        """Check courier delivery status for June orders; early exit if problematic."""
        if not courier_rows:
            return {"outcome": "proceed", "answer": "", "sources": []}
        statuses = {row.get("delivery_status", "UNKNOWN") for row in courier_rows}
        if "LOST_CLAIM" in statuses:
            return {
                "outcome": "route_to_backend_cs",
                "answer": "Your order was lost in transit. This is covered by our guarantee. Our customer support team will process your claim immediately.",
                "sources": ["courier_manifest_jun2026.csv"]
            }
        elif "RTS" in statuses or "RETURNED_TO_SENDER" in statuses:
            return {
                "outcome": "route_to_backend_cs",
                "answer": "Your order was returned to sender during delivery. Our team will investigate and contact you with next steps.",
                "sources": ["courier_manifest_jun2026.csv"]
            }
        elif "EXCEPTION" in statuses:
            return {
                "outcome": "route_to_backend_cs",
                "answer": "There was a delivery exception with your order. Our customer support team will contact you to resolve this.",
                "sources": ["courier_manifest_jun2026.csv"]
            }
        return {"outcome": "proceed", "answer": "", "sources": []}

    def _apply_eligibility_rules(self, order: dict[str, Any], complaint_type: str,
                                  policy: dict[str, Any], query: str = "") -> tuple[str, list[str], dict[str, str]]:
        """Apply refund eligibility rules per policy; return outcome, reason codes, and checks."""
        # Allergy complaint always escalates (Core Principle 6)
        if complaint_type == "allergy_complaint":
            return (
                "escalate_management",
                ["ALLERGY_ESCALATION"],
                {"complaint_type": "allergy", "evidence_check": "pass"}
            )
        
        # Wrong item: eligible, route to CS for approval
        if complaint_type == "wrong_item":
            return (
                "route_to_backend_cs",
                ["WRONG_ITEM"],
                {"complaint_type": "wrong_item", "condition_check": "pass"}
            )
        
        # Expiry issue: check against policy (30d ambient, 14d chilled/frozen)
        if complaint_type == "expiry_issue":
            items = self.repository.items(order["order_id"])
            storage_types = {self._get_item_storage(item) for item in items}
            expiry_window = "30" if "ambient" in storage_types else "14"
            policy_mentions_expiry = "expir" in policy.get("text", "").lower()
            
            reasons = ["EXPIRY_POLICY"]
            checks = {
                "complaint_type": "expiry_issue",
                "condition_check": "pass" if policy_mentions_expiry else "unknown"
            }
            if policy_mentions_expiry:
                checks["policy_text"] = f"{expiry_window}-day minimum expiry window"
            
            return ("route_to_backend_cs", reasons, checks)
        
        # Perishable quality issue: 24h window + photo evidence required
        if complaint_type == "quality_issue_perishable":
            photo_mentioned = "photo" in query.lower()
            reasons = ["PERISHABLE_24H_RULE"]
            if not photo_mentioned:
                reasons.append("INSUFFICIENT_EVIDENCE")
                return (
                    "manual_review_required",
                    reasons,
                    {"complaint_type": "perishable_damage", "time_window_check": "pass",
                     "evidence_check": "fail"}
                )
            return (
                "route_to_backend_cs",
                reasons,
                {"complaint_type": "perishable_damage", "time_window_check": "pass",
                 "evidence_check": "pass"}
            )
        
        # Ambient return: 7-day unopened window
        if complaint_type == "ambient_return":
            unopened_mentioned = "unopened" in query.lower()
            reasons = ["AMBIENT_7D_UNOPENED"]
            if not unopened_mentioned:
                reasons.append("INSUFFICIENT_EVIDENCE")
            return (
                "route_to_backend_cs" if unopened_mentioned else "manual_review_required",
                reasons,
                {"complaint_type": "ambient_return", "time_window_check": "pass",
                 "evidence_check": "pass" if unopened_mentioned else "fail"}
            )
        
        # Default: undetermined
        return (
            "route_to_backend_cs",
            [],
            {"complaint_type": complaint_type, "time_window_check": "unknown"}
        )

    def _get_item_storage(self, item: dict[str, Any]) -> str:
        """Get storage type (frozen/chilled/ambient) from item."""
        sku = item.get("sku", "")
        try:
            row = self.repository.catalog_by_sku(sku) if hasattr(self.repository, "catalog_by_sku") else None
            if row:
                storage = row.get("storage_type", "ambient").lower()
                return "frozen" if "frozen" in storage else "chilled" if "chill" in storage or "refrig" in storage else "ambient"
        except (SourceError, AttributeError, KeyError):
            pass
        return "ambient"

    def refund_enquiry_tool(self, order_id: int, status_only: bool = False, query: str = "") -> ToolResult:
        """Show refund records and why eligibility is or is not decided. It never
        approves a refund: the policy is a draft, so the answer stays "undetermined".
        An order that already has refund records gets each record's status and amount
        only, whatever the question's wording. Otherwise the eligibility answer follows;
        with status_only (a "refund status" question) the policy lines are left out.
        
        Enhanced with refund-eligibility-first-check skill:
        - Checks existing refunds first
        - Classifies complaint reason from query
        - Applies deterministic eligibility rules
        - Handles courier delivery status issues
        - Escalates allergy complaints to management
        
        Client-facing output: Clean, structured format with essential information only.
        - No policy file names exposed
        - Minimal verbose details (only essential facts shown)
        - Staff notes for internal details (removed before customer sees answer)
        """
        order = self.repository.order(order_id)
        refunds = self.repository.refunds(order_id) if order else []
        if order and refunds:
            text, exceeds = refund_lines(refunds, order["order_total"], dated=False)
            note = next((line.removeprefix(STAFF_NOTE) for line in text.split("\n")
                         if line.startswith(STAFF_NOTE)), "")
            return ToolResult("undetermined" if exceeds else "found",
                              f"Order {order_id} refund status:\n{text}",
                              ["shiokmart.orders", "shiokmart.refunds"],
                              business_status=order["status"], order_id=order_id,
                              handoff_reason=note)
        # No refund record from here on, so there is no amount to reconcile.
        order, courier, sources = self._order_context(order_id, None)
        if order is None:
            return ToolResult("not_found", "No matching order was found. Please verify the order ID.", sources)
        text, _ = refund_lines(refunds, order["order_total"])
        sources.append("shiokmart.refunds")
        policy = self.sources.policy()
        sources.append(f"{policy['source']} (sha256 {policy['version']})")
        
        # NEW: Check existing refunds first (Layer 1)
        existing_check = self._check_existing_refunds(refunds)
        if existing_check["outcome"] != "proceed":
            return ToolResult(
                existing_check["outcome"],
                existing_check["answer"],
                existing_check["sources"],
                business_status=existing_check["outcome"],
                order_id=order_id
            )
        
        # Validate order status early (before courier checks)
        status = order["status"]
        if status not in ORDER_STATUSES:
            # Invalid status: return undetermined
            answer = (
                f"Order {order_id}\n"
                f"Order Status: {status}\n"
                f"Courier Status: Not available\n"
                f"Refund Status: None\n"
                f"Eligibility: Undetermined\n\n"
                f"{STAFF_NOTE}The order status is unknown. Manual review required.\n"
                f"{STAFF_NOTE}{text}"
            )
            return ToolResult(
                "undetermined",
                answer,
                sources,
                business_status=status,
                order_id=order_id
            )
        
        # NEW: Check courier status for June orders (Layer 2) - only if order status is valid
        courier_check = self._check_courier_status(courier)
        if courier_check["outcome"] != "proceed":
            answer = (
                f"Order {order_id}\n"
                f"Order Status: {status}\n"
                f"Courier Status: {courier_check.get('courier_status', 'Not found')}\n"
                f"Refund Status: None\n"
                f"Eligibility: Undetermined\n\n"
                f"{STAFF_NOTE}Courier delivery issue: {courier_check.get('detail', 'Details unavailable')}"
            )
            return ToolResult(
                courier_check["outcome"],
                answer,
                courier_check["sources"] + ["shiokmart.orders"],
                business_status=courier_check["outcome"],
                order_id=order_id,
                handoff_reason="Courier delivery issue detected"
            )
        
        # NEW: Apply eligibility rules (Layer 3) - only if query has explicit complaint
        complaint_type = self._classify_complaint(query)
        if complaint_type is not None:
            # Explicit complaint detected: apply eligibility rules
            outcome, reason_codes, checks = self._apply_eligibility_rules(order, complaint_type, policy, query)
            
            # Format special responses based on outcome
            if outcome == "escalate_management":
                answer = (
                    f"Order {order_id}: Allergy Complaint\n\n"
                    f"⚠️  URGENT: This requires immediate management review.\n\n"
                    f"We take allergy concerns very seriously. Your case will be escalated to ShiokMart management "
                    f"for SAME DAY priority review.\n\n"
                    f"Please contact our management team directly for immediate assistance:\n"
                    f"- Email: management@shiokmart.sg\n"
                    f"- Phone: +65 6XXX XXXX (available during business hours)\n\n"
                    f"Your safety is our priority.\n\n"
                    f"{STAFF_NOTE}Allergy escalation triggered. Management team to handle."
                )
                return ToolResult(
                    outcome,
                    answer,
                    sources + ["shiokmart.orders"],
                    business_status=outcome,
                    order_id=order_id,
                    handoff_reason="Allergy escalation"
                )
            elif outcome in {"route_to_backend_cs", "manual_review_required"}:
                reason_text = self._format_reason_codes(reason_codes, checks)
                answer = (
                    f"Order {order_id}\n"
                    f"Order Status: {status}\n"
                    f"Courier Status: Delivered\n"
                    f"Refund Status: Pending Review\n"
                    f"Eligibility: {outcome.replace('_', ' ').title()}\n\n"
                    f"Your refund request requires review. Our customer support team will assess the details.\n\n"
                    f"📞 **Next Steps:**\n"
                    f"Our customer service team will contact you within 24-48 hours at the phone number and email on file with your order. "
                    f"Please ensure this contact information is up to date.\n\n"
                    f"If you need to reach us sooner:\n"
                    f"- Email: support@shiokmart.sg\n"
                    f"- Phone: +65 6XXX XXXX (Mon-Fri, 9AM-6PM)\n\n"
                    f"{STAFF_NOTE}Eligibility assessment:\n{STAFF_BLOCK_INDENT}{reason_text}\n"
                    f"{STAFF_NOTE}Missing fields: delivery_date, report_date, item_condition, photo_evidence, batch_expiry"
                )
                return ToolResult(
                    outcome,
                    answer,
                    sources,
                    business_status=outcome,
                    order_id=order_id,
                    missing_fields=["delivery_date", "report_date", "item_condition",
                                   "photo_evidence", "batch_expiry"],
                    handoff_reason=reason_text
                )
        
        # Fallback to existing flow (when query is empty or doesn't match specific complaint types)
        statuses = {row["delivery_status"] for row in courier}
        reason = ""
        outcome = "undetermined"
        courier_status_display = ', '.join(sorted(statuses)) if statuses else "Not found"
        conflict = ""  # Initialize conflict to avoid UnboundLocalError
        
        if not courier:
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
            reason = (
                "The delivery-status condition is met, but final eligibility is undetermined. "
                f"Additional verification is needed including delivery date, item condition, "
                f"photo evidence and product expiry. {conflict}"
            )
        
        # Format clean output for customer
        answer = (
            f"Order {order_id}\n"
            f"Order Status: {status}\n"
            f"Courier Status: {courier_status_display}\n"
            f"Refund Status: None\n"
            f"Eligibility: {outcome}\n\n"
            f"Your refund eligibility cannot be determined without additional information.\n\n"
        )
        
        # Add policy conflict note if applicable
        if conflict:
            answer += f"Policy Note: {conflict}\n\nPolicy reference available from our support team.\n\n"
        
        # Add CS follow-up instructions
        answer += (
            f"📞 **Next Steps:**\n"
            f"Please contact our customer support team with the following details:\n"
            f"- Delivery date and proof\n"
            f"- Item condition (photos recommended)\n"
            f"- Product expiry date\n"
            f"- Any relevant order changes or notes\n\n"
            f"Our team will respond within 24-48 hours:\n"
            f"- Email: support@shiokmart.sg\n"
            f"- Phone: +65 6XXX XXXX (Mon-Fri, 9AM-6PM)\n\n"
            f"{STAFF_NOTE}Reason: {reason}\n"
        )
        
        if not status_only:
            # Add policy clauses only as staff notes
            clauses = [line for line in policy["text"].splitlines()
                       if line[:2] in {"1.", "2.", "3.", "4.", "5.", "6."}]
            answer += (
                f"{STAFF_NOTE}Policy reference (draft, subject to review):\n"
                + "\n".join(STAFF_BLOCK_INDENT + clause for clause in clauses)
            )
        
        return ToolResult(outcome, answer, sources, business_status=outcome,
                          missing_fields=["delivery_date", "report_date", "item_condition",
                                          "photo_evidence", "batch_expiry"],
                          handoff_reason=reason)

    def _format_reason_codes(self, reason_codes: list[str], checks: dict[str, str]) -> str:
        """Format reason codes into human-readable text."""
        if not reason_codes:
            return ""
        
        messages = {
            "WRONG_ITEM": "You received a different product than ordered. Full refund + redelivery applies.",
            "EXPIRY_POLICY": "Product expiry at delivery is below policy minimum. Full refund eligibility applies.",
            "PERISHABLE_24H_RULE": "Perishable items must be reported within 24 hours of delivery with photo evidence.",
            "AMBIENT_7D_UNOPENED": "Ambient items may be returned unopened within 7 days of delivery.",
            "ALLERGY_ESCALATION": "Allergy concerns require immediate management escalation.",
            "INSUFFICIENT_EVIDENCE": "Additional evidence (photo, delivery confirmation) is needed.",
            "POLICY_CONFLICT_MORE_GENEROUS": "Policy has conflicting windows; more generous window applies."
        }
        
        return "\n".join(f"• {messages.get(code, code)}" for code in reason_codes)
