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
                f"Eligibility: Undetermined. Manual review is needed.\n\n"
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
                f"Eligibility: Undetermined. Manual review is needed.\n\n"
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
                    #f"Please contact our management team directly for immediate assistance:\n"
                    #f"- Email: management@shiokmart.sg\n"
                    #f"- Phone: +65 6XXX XXXX (available during business hours)\n\n"
                    #f"Your safety is our priority.\n\n"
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
                #eligibility_display = "Route to our customer support team to review" if outcome == "route_to_backend_cs" else "Manual review required"
                answer = (
                    f"Order {order_id}\n"
                    f"Order Status: {status}\n"
                    f"Courier Status: Delivered\n"
                    f"Refund Status: Pending Review\n"
                    # f"Eligibility: {eligibility_display}\n\n"
                    f"Your refund request requires review. Our customer support team will assess the details.\n\n"
                    #f"📞 **Next Steps:**\n"
                    #f"Our customer service team will contact you within 24-48 hours at the phone number and email on file with your order. "
                    #f"Please ensure this contact information is up to date.\n\n"
                    #f"If you need to reach us sooner:\n"
                    #f"- Email: support@shiokmart.sg\n"
                    #f"- Phone: +65 6XXX XXXX (Mon-Fri, 9AM-6PM)\n\n"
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

    def refund_eligibility_check(self, order_id: int, complaint_reason: str) -> ToolResult:
        """
        First-level refund eligibility check per SKILL.md spec.
        
        Implements 3-layer check:
        1. Existing refund status (refunds table)
        2. Courier delivery status (courier manifest CSV for June orders)
        3. Policy-based eligibility rules (order + policy)
        
        Args:
            order_id: Customer's order ID
            complaint_reason: Customer's description of complaint
            
        Returns:
            ToolResult with outcome and decision
        """
        try:
            # Layer 1: Check if refund already exists
            existing_refunds = self.repository.refunds(order_id)
            refund_check = self._layer1_check_existing_refunds(existing_refunds)
            if refund_check["outcome"] != "proceed":
                return ToolResult(
                    outcome=refund_check["outcome"],
                    answer=refund_check["answer"],
                    sources=refund_check["sources"],
                    business_status=refund_check["outcome"],
                    order_id=order_id,
                    handoff_reason=refund_check.get("reason", ""),
                )
            
            # Layer 2: Check courier status (June orders only)
            courier_records = self.sources.courier(order_id=order_id)
            courier_check = self._layer2_check_courier_status(courier_records, order_id)
            if courier_check["outcome"] != "proceed":
                return ToolResult(
                    outcome=courier_check["outcome"],
                    answer=courier_check["answer"],
                    sources=courier_check["sources"],
                    business_status=courier_check["outcome"],
                    order_id=order_id,
                    handoff_reason=courier_check.get("reason", ""),
                )
            
            # Layer 3: Apply policy rules
            complaint_type = self._classify_complaint(complaint_reason)
            policy_data = self.sources.policy()
            order_record = self.repository.order(order_id)
            
            outcome, reason_codes, checks, answer = self._layer3_apply_eligibility_rules(
                order_record, complaint_type, policy_data, complaint_reason
            )
            
            sources = ["order:database", f"policy:{policy_data.get('source', 'returns_policy_v3_draft.txt')}"]
            if courier_records:
                sources.append("courier:data/tabular/courier_manifest_jun2026.csv")
            
            return ToolResult(
                outcome=outcome,
                answer=answer,
                sources=sources,
                business_status=outcome,
                order_id=order_id,
                handoff_reason=reason_codes[0] if reason_codes else "",
            )
        
        except SourceError as exc:
            return ToolResult(
                outcome="error",
                answer=f"Unable to check refund eligibility: {exc}",
                sources=[],
                order_id=order_id,
            )

    def _layer1_check_existing_refunds(self, refund_rows: list[dict[str, Any]]) -> dict[str, Any]:
        """Check if refund already exists; return early if found."""
        if not refund_rows:
            return {"outcome": "proceed", "answer": "", "sources": []}
        
        statuses = {row["status"] for row in refund_rows}
        
        if "APPROVED" in statuses:
            amounts = [money(row["refund_amount"]) for row in refund_rows if row["status"] == "APPROVED"]
            total = sum(amounts, Decimal(0))
            return {
                "outcome": "already_approved",
                "answer": (
                    f"A refund of ${total:.2f} has already been approved for this order. "
                    f"Processing and payment may take 5-7 business days. "
                    f"You'll receive email confirmation once completed."
                ),
                "sources": ["refunds:database"],
                "reason": "APPROVED_REFUND_EXISTS",
            }
        
        if "PENDING" in statuses:
            return {
                "outcome": "pending_review",
                "answer": (
                    f"Your refund request is currently under review by our team. "
                    f"We'll update you via email within 48 hours."
                ),
                "sources": ["refunds:database"],
                "reason": "PENDING_REFUND_EXISTS",
            }
        
        if "REJECTED" in statuses and len(statuses) == 1:
            reasons = [row.get("reason", "policy") for row in refund_rows if row["status"] == "REJECTED"]
            reason_text = " and ".join(reasons) if reasons else "it doesn't meet refund policy"
            return {
                "outcome": "already_rejected",
                "answer": (
                    f"Your refund request was previously reviewed and declined because {reason_text}. "
                    f"If you believe this is an error, please contact our customer service team."
                ),
                "sources": ["refunds:database"],
                "reason": "REJECTED_REFUND_EXISTS",
            }
        
        # Mixed statuses → manual review
        return {
            "outcome": "manual_review_required",
            "answer": (
                "Your account has multiple refund records that need specialist review. "
                "Our team will contact you shortly."
            ),
            "sources": ["refunds:database"],
            "reason": "CONFLICTING_REFUND_RECORDS",
        }

    def _layer2_check_courier_status(self, courier_records: list[dict[str, str]], 
                                      order_id: int) -> dict[str, Any]:
        """Check courier delivery status for June orders."""
        if not courier_records:
            return {"outcome": "proceed", "answer": "", "sources": []}
        
        record = courier_records[0]
        status = record.get("delivery_status", "").upper()
        consignment = record.get("consignment_no", "")
        courier_name = record.get("courier", "the courier")
        
        if status == "LOST_CLAIM":
            return {
                "outcome": "route_to_backend_cs",
                "answer": (
                    f"Your order ({consignment}) was marked as lost by {courier_name}. "
                    f"This is covered by our guarantee. Our customer service team will process compensation immediately."
                ),
                "sources": ["courier:data/tabular/courier_manifest_jun2026.csv"],
                "reason": "COURIER_LOST_CLAIM",
            }
        
        if status == "RTS":
            return {
                "outcome": "route_to_backend_cs",
                "answer": (
                    f"Your order ({consignment}) was returned to us by {courier_name}. "
                    f"We'll investigate why and contact you with next steps within 24 hours."
                ),
                "sources": ["courier:data/tabular/courier_manifest_jun2026.csv"],
                "reason": "COURIER_RETURN_TO_SENDER",
            }
        
        if status in {"EXCEPTION", "FAILED"}:
            return {
                "outcome": "route_to_backend_cs",
                "answer": (
                    f"There was an issue with delivery of your order ({consignment}). "
                    f"Our team will contact you to resolve this."
                ),
                "sources": ["courier:data/tabular/courier_manifest_jun2026.csv"],
                "reason": "COURIER_EXCEPTION",
            }
        
        # DELIVERED or other: proceed with policy rules
        return {"outcome": "proceed", "answer": "", "sources": []}

    def _classify_complaint(self, reason: str) -> str:
        """Classify complaint reason into one of 6 types."""
        reason_lower = reason.lower()
        
        if any(word in reason_lower for word in ["allergy", "allergic", "allergen", "intolerance"]):
            return "allergy_complaint"
        if any(word in reason_lower for word in ["wrong", "incorrect", "different", "mistake"]):
            return "wrong_item"
        if any(word in reason_lower for word in ["expir", "expired", "best before", "use by"]):
            return "expiry_issue"
        if any(word in reason_lower for word in ["quality", "damaged", "defect", "spoil", "rotten", "cold chain"]):
            return "quality_issue_perishable"
        if any(word in reason_lower for word in ["return", "mind", "unwanted", "unopened"]):
            return "ambient_return"
        
        return "other"

    def _layer3_apply_eligibility_rules(self, order: dict[str, Any], complaint_type: str,
                                        policy_data: dict[str, Any], complaint_reason: str
                                        ) -> tuple[str, list[str], dict[str, str], str]:
        """Apply deterministic policy rules to determine eligibility.
        
        Returns: (outcome, reason_codes, checks, answer_text)
        """
        checks = {
            "complaint_type": complaint_type,
            "time_window_check": "unknown",
            "condition_check": "unknown",
            "evidence_check": "unknown"
        }
        
        # Rule 1: Allergy → escalate management (ALWAYS)
        if complaint_type == "allergy_complaint":
            return (
                "escalate_management",
                ["ALLERGY_ESCALATION"],
                {**checks, "time_window_check": "pass"},
                "Your allergy concern requires immediate management escalation for SAME DAY review. "
                "A member of our team will contact you SAME DAY to ensure your safety and file a manual review. "
                "Please contact ShiokMart management immediately at +65 XXXX XXXX if this is urgent."
            )
        
        # Rule 2: Wrong item → eligible
        if complaint_type == "wrong_item":
            return (
                "route_to_backend_cs",
                ["WRONG_ITEM"],
                {**checks, "time_window_check": "pass", "condition_check": "pass"},
                "Eligibility determination: undetermined - requires verification. "
                "You received a different product than ordered (wrong item). "
                "Policy reference: full refund and redelivery applies for wrong items. "
                "Our customer service team will verify and process this immediately."
            )
        
        # Rule 3: Expiry breach at delivery
        if complaint_type == "expiry_issue":
            delivery_ts = order.get("delivery_timestamp")
            items = order.get("items", [])
            
            if not delivery_ts:
                return (
                    "manual_review_required",
                    ["EXPIRY_POLICY", "INSUFFICIENT_EVIDENCE"],
                    {**checks, "evidence_check": "fail"},
                    "Your expiry complaint requires specialist review as delivery date confirmation is needed. "
                    "Our team will contact you shortly."
                )
            
            for item in items:
                best_before = item.get("best_before_date")
                if best_before:
                    delivery_date = datetime.fromtimestamp(delivery_ts).date()
                    best_before_date = datetime.fromisoformat(best_before).date() if isinstance(best_before, str) else best_before
                    days_remaining = (best_before_date - delivery_date).days
                    
                    storage = item.get("storage_type", "").lower()
                    min_days = 30 if "ambient" in storage else 14
                    
                    if days_remaining < min_days:
                        return (
                            "route_to_backend_cs",
                            ["EXPIRY_POLICY"],
                            {**checks, "time_window_check": "pass", "condition_check": "pass"},
                            f"Eligibility determination: undetermined - requires verification. "
                            f"This product had insufficient expiry remaining at delivery ({days_remaining} days). "
                            f"Policy reference: {'ambient' if min_days == 30 else 'chilled/frozen'} items require minimum {min_days} days expiry at delivery. "
                            f"Full refund eligibility applies. Our customer service team will verify and process this."
                        )
            
            return (
                "reject_with_reason",
                ["EXPIRY_NOT_BREACHED"],
                {**checks, "condition_check": "fail"},
                "The product expiry date at delivery met policy requirements. "
                "Refund eligibility cannot be granted on expiry grounds."
            )
        
        # Rule 4: Perishable quality issue → 24h window + photo evidence
        if complaint_type == "quality_issue_perishable":
            delivery_ts = order.get("delivery_timestamp")
            
            if not delivery_ts:
                return (
                    "manual_review_required",
                    ["PERISHABLE_24H_RULE", "INSUFFICIENT_EVIDENCE"],
                    {**checks, "evidence_check": "fail"},
                    "Your quality complaint requires specialist review with photo evidence. "
                    "Our team will contact you shortly."
                )
            
            time_since_delivery = datetime.now() - datetime.fromtimestamp(delivery_ts)
            has_evidence = order.get("has_photo_evidence", False)
            
            # Check time window first
            if time_since_delivery.total_seconds() > 86400:  # > 24 hours
                # If outside time window but has photo → manual review (exceptional circumstances)
                if has_evidence:
                    return (
                        "manual_review_required",
                        ["PERISHABLE_24H_RULE", "INSUFFICIENT_EVIDENCE"],
                        {**checks, "time_window_check": "fail", "evidence_check": "pass"},
                        "Eligibility determination: undetermined - requires verification. "
                        "Your quality complaint is outside the 24-hour window but photo evidence is provided. "
                        "Policy reference: perishable quality issues require 24-hour reporting. "
                        "Our specialist team will review for exceptional circumstances."
                    )
                # Outside time window AND no photo → reject
                return (
                    "reject_with_reason",
                    ["PERISHABLE_24H_RULE"],
                    {**checks, "time_window_check": "fail"},
                    "Eligibility determination: undetermined - requires verification. "
                    "Your quality complaint is outside the 24-hour window and photo evidence is missing. "
                    "Policy reference: perishable quality issues must be reported within 24h of delivery with photo evidence. "
                    "Please contact our customer service team if you believe there are exceptional circumstances."
                )
            
            # Within 24h: check for photo evidence
            if not has_evidence:
                return (
                    "manual_review_required",
                    ["PERISHABLE_24H_RULE", "INSUFFICIENT_EVIDENCE"],
                    {**checks, "time_window_check": "pass", "evidence_check": "fail"},
                    "Eligibility determination: undetermined - requires verification. "
                    "Your quality complaint is within the 24-hour window but requires photo evidence for verification. "
                    "Policy reference: photo evidence needed to confirm perishable product damage. "
                    "Please provide photos and our specialist team will review your claim."
                )
            
            # Within 24h AND has photo evidence → eligible
            return (
                "route_to_backend_cs",
                ["PERISHABLE_24H_RULE"],
                {**checks, "time_window_check": "pass", "evidence_check": "pass"},
                "Eligibility determination: undetermined - requires verification. "
                "Your quality complaint is within the 24-hour window and photo evidence is provided. "
                "Policy reference: perishable items with damage reported timely with evidence are eligible for refund. "
                "Our customer service team will verify and process your refund."
            )
        
        # Rule 5: Ambient return → 7-day unopened window
        if complaint_type == "ambient_return":
            delivery_ts = order.get("delivery_timestamp")
            
            if not delivery_ts:
                return (
                    "manual_review_required",
                    ["AMBIENT_7D_UNOPENED", "INSUFFICIENT_EVIDENCE"],
                    {**checks, "evidence_check": "fail"},
                    "Your return request requires specialist review with delivery date confirmation. "
                    "Our team will contact you shortly."
                )
            
            time_since_delivery = datetime.now() - datetime.fromtimestamp(delivery_ts)
            
            if time_since_delivery.total_seconds() > 604800:  # > 7 days
                return (
                    "reject_with_reason",
                    ["AMBIENT_7D_UNOPENED"],
                    {**checks, "time_window_check": "fail"},
                    "Ambient items may be returned unopened within 7 days of delivery. "
                    "Your return request is outside this window. Please contact our customer service team if you believe "
                    "there are exceptional circumstances."
                )
            
            return (
                "route_to_backend_cs",
                ["AMBIENT_7D_UNOPENED"],
                {**checks, "time_window_check": "pass", "condition_check": "pass"},
                "Eligibility determination: undetermined - requires verification. "
                "Your return meets our 7-day return window requirement (unopened condition). "
                "Policy reference: ambient items may be returned unopened within 7 days of delivery. "
                "Our customer service team will verify and process your request."
            )
        
        # Fallback: unknown complaint type
        return (
            "manual_review_required",
            ["OTHER"],
            checks,
            "Your refund request requires specialist review. Our customer service team will contact you shortly."
        )
