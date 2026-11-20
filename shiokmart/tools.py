"""Read-only enquiry tools and deterministic business rules."""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
import re
from typing import Any

from shiokmart.config import settings
from shiokmart.data import CommerceRepository, LocalSources, SourceError
from shiokmart.guardrails import BUNDLE_NAMES, output_guard, REVIEW_QUERY, SUPPORT_CONTACT
from shiokmart.verified_facts import (ALLERGEN_LINES, VerifiedFactsReader, filter_lookup,
                                      group_allergen_answers, group_halal_answer, render_lookup)

# A halal question that also asks about something else keeps the list, so the other topic is not dropped.
OTHER_TOPIC = re.compile(r"\b(stor\w*|expir\w*|best\s*before|ingredient\w*|weight|price|how\s+much|label|"
                         r"allerg\w*|vegan|vegetarian|nuts?|contain\w*)\b", re.I)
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
    image_skus: list[str] = field(default_factory=list)  # every matched product's label photo (staff preview)
    sku: str = ""  # the single product answered, kept for follow-up questions
    business_status: str = ""
    missing_fields: list[str] = field(default_factory=list)
    handoff_reason: str = ""
    order_id: int | None = None

    def render(self) -> str:
        """Render guarded text for staff; the customer view removes staff notes."""
        citation = "\n\nSources: " + "; ".join(dict.fromkeys(self.sources)) if self.sources else ""
        return output_guard(self.answer + citation)


def _parse_date(value: object) -> date | None:
    """Parse a date, datetime, or YYYY-MM-DD string into a date."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        text = value.strip()
        if len(text) >= 10:
            try:
                return date.fromisoformat(text[:10])
            except ValueError:
                return None
    return None


def add_working_days(start_date: date, days: int) -> date:
    """Add working days (Mon-Fri), skipping weekends."""
    current = start_date
    added = 0
    while added < days:
        current += timedelta(days=1)
        if current.weekday() < 5:
            added += 1
    return current


def estimate_delivery_date(
    order: dict[str, Any], courier_rows: list[dict[str, Any]]
) -> tuple[date | None, str]:
    """Estimate delivery from courier handover (+2 working days) or order date (+3 working days)."""
    handover_dates = [
        parsed
        for row in courier_rows
        if (parsed := _parse_date(row.get("handover_date"))) is not None
    ]
    if handover_dates:
        return add_working_days(max(handover_dates), 2), "handover date + 2 working days"
    order_date = _parse_date(order.get("order_date"))
    if order_date is not None:
        return add_working_days(order_date, 3), "order date + 3 working days"
    return None, ""


def window_boundary_note(
    est_date: date | None, query: str = "", today: date | None = None
) -> str:
    """Return a customer prompt when estimated delivery or stated timing sits near a return window boundary."""
    if est_date is None:
        return ""
    elapsed = ((today or date.today()) - est_date).days
    lower = query.lower()
    is_perishable = any(w in lower for w in ("chilled", "frozen", "perishable", "melted", "spoiled"))
    perishable_boundary = is_perishable and (
        0 <= elapsed <= 2
        or bool(re.search(r"\b(?:24\s*h(?:ours?)?|1\s+day|yesterday)\b", lower))
    )
    ambient_boundary = not is_perishable and (
        12 <= elapsed <= 16
        or bool(re.search(r"\b(?:1[2-6]\s+days?|two\s+weeks?|2\s+weeks?)\b", lower))
    )
    if perishable_boundary:
        return (
            "The estimated delivery date is near the 24-hour perishable reporting window. "
            "Please let us know when your order actually arrived; customer support will review eligibility."
        )
    if ambient_boundary:
        return (
            "The estimated delivery date is near the 14-day return window boundary. "
            "Please let us know when your order actually arrived; customer support will review eligibility."
        )
    return ""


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


def refund_lines(
    rows: list[dict[str, Any]],
    total: object,
    dated: bool = True,
    shipping_fee: object = 0,
) -> tuple[str, bool]:
    """List refund records; flag it (as a staff note) when they exceed the order total
    (or order total + shipping fee per client ruling 4 / B12). dated=False lists status and amount only."""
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
    order_total = money(total)
    fee = money(shipping_fee or 0)
    max_with_shipping = order_total + fee
    exceeds = recorded_total > order_total
    if recorded_total > max_with_shipping:
        limit_desc = (
            f"original order total SGD {order_total:.2f} plus shipping fee SGD {fee:.2f} "
            f"(SGD {max_with_shipping:.2f})"
            if fee > 0
            else f"original order total SGD {order_total:.2f} (free shipping)"
        )
        lines.append(
            f"{STAFF_NOTE}Recorded refund amounts total SGD {recorded_total:.2f}, exceeding the "
            f"{limit_desc}. Manual reconciliation is needed. "
            "This is a sum of recorded amounts, including pending/rejected records, not money paid."
        )
    elif exceeds:
        lines.append(
            f"{STAFF_NOTE}Recorded refund amounts total SGD {recorded_total:.2f}, exceeding the "
            f"original order total SGD {order_total:.2f} but within order total plus shipping fee "
            f"SGD {fee:.2f} (SGD {max_with_shipping:.2f}). Manual reconciliation is needed to confirm "
            "whether the fault was ShiokMart's (wrong item, damaged, or missing). "
            "This is a sum of recorded amounts, including pending/rejected records, not money paid."
        )
    return "\n".join(lines), exceeds


def _refund_order_conflict(
    order_status: str, refunds: list[dict[str, Any]], order_total: object | None = None
) -> str:
    """Return a staff-only note when orders marks an order refunded while refunds records REJECTED or PENDING."""
    if order_status not in {"REFUND", "REFUNDED", "PARTIAL_REFUND"}:
        return ""
    mismatched = [
        row for row in refunds if row.get("status") in {"REJECTED", "PENDING"}
    ]
    if not mismatched:
        return ""
    details = ", ".join(
        f"Refund {row['refund_id']} {row['status']} SGD {money(row['refund_amount']):.2f}"
        for row in mismatched
    )
    total_part = f" (order total SGD {money(order_total):.2f})" if order_total is not None else ""
    return (
        f"{STAFF_NOTE}Order-versus-refund mismatch: orders reports {order_status}{total_part}, "
        f"whereas refunds records {details}. Refunds table is authoritative; order status is for staff reconciliation."
    )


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
               "ingredients": ("ingredients", "Ingredients"), "storage": ("storage", "Storage"),
               "allergens_contains": ("allergens_contains", "Contains"),
               "allergens_may_contain": ("allergens_may_contain", "May contain"),
               "net_weight": ("net_weight", "Net weight")}
# The category each topic has in verified_facts (stage 4 writes these names).
LABEL_CATEGORY = {"halal": "halal", "expiry": "best_before", "ingredients": "ingredients",
                  "storage": "storage", "allergens_contains": "allergens_contains",
                  "allergens_may_contain": "allergens_may_contain", "net_weight": "net_weight"}
# Shown after every allergen answer: the label is the source, and the pack in hand may be another
# batch (client, 17 Nov: "please check the pack you received, as batches change").
ALLERGEN_CAVEAT = ("Please check the pack you received, as batches change. "
                   "An allergen that is not listed here may still be present.")
# Client, 17 Nov (C10): a product often has two or three batches on the shelf and a new batch never gets a
# new code, so a date is for the batch in our photo (or the warehouse's nearest batch), not necessarily the pack.
BATCH_CAVEAT = ("This date is for the batch in our label photo. Your pack may be from a different batch, "
                "so please check the date on the pack you received.")
STOCK_BATCH_CAVEAT = ("The expiry shown is for the warehouse's nearest batch. Your pack may be from a different "
                      "batch, so please check the date on the pack you received.")
# A general question about the policy itself ("What is the return policy?"), not about one case.
POLICY_QUESTION = re.compile(
    r"\b(?:return|returns|refund|refunds)\s+(?:policy|policies|rules?|terms)\b"
    r"|\bpolicy\s+on\s+(?:returns?|refunds?)\b|\bterms\s+of\s+(?:returns?|refunds?)\b"
    r"|\bhow\s+(?:do|does)\s+(?:the\s+)?(?:returns?|refunds?)\s+work\b", re.I)
# Client, 17 Nov (B4): apply the more generous version clause by clause, so 14 days (v2) for unopened
# ambient items, plus the v3 draft's perishable, wrong-item, expiry, payment and allergy clauses. Numbered
# as in returns_policy_v3_draft.txt, and worded as what qualifies straight away, not as the only cases.
POLICY_SUMMARY = (
    "Our returns policy, clause by clause. These cases qualify straight away:\n"
    "1. Chilled or frozen items that arrive melted or damaged, reported within 24 hours of delivery "
    "with a photo.\n"
    "2. Unopened ambient items, returned within 14 days of delivery.\n"
    "3. A wrong item sent: full refund and redelivery, no return needed.\n"
    "4. Expiry on delivery under 30 days (ambient) or under 14 days (chilled or frozen): full refund.\n"
    "5. Refunds go to your original payment method within 5 to 7 working days. Shopee and Lazada orders "
    "follow the platform's refund timeline.\n"
    "6. Allergy-related complaints go to management for same-day review.\n"
    "Anything else, such as a change of mind on a chilled item, goes to our support team. "
    "Send me an order ID if you would like me to check a specific order."
)
# Topics a general "label" question answers with, in the order shown to the customer.
LABEL_SUMMARY_TOPICS = ("halal", "expiry", "ingredients", "storage", "allergens", "net_weight")


DURATION = re.compile(r"\b(\d+)\s*(days?|weeks?|months?)\b(\s+ago\b)?", re.I)
DURATION_DAYS = {"day": 1, "week": 7, "month": 30}
ALREADY_EXPIRED = re.compile(
    r"\b(already\s+expired|expired\s+already|expired\s+food|sold\s+me\s+expired)\b", re.I)


def expiry_days_remaining(text: str) -> int | None:
    """Days left before expiry, as the customer states it, for the clause 4 check.

    Only a duration that can be time left counts: "2 days ago" is when something happened, not
    time left, so it is ignored. With no such duration, or two different ones, the answer is None
    and the customer is asked for the dates, rather than a number being picked (never guess)."""
    found = {int(m[1]) * DURATION_DAYS[m[2].lower().rstrip("s")]
             for m in DURATION.finditer(text) if not m[3]}
    if len(found) == 1:
        return found.pop()
    if not found and ALREADY_EXPIRED.search(text):
        return 0
    return None


def storage_kind(text: str) -> str:
    """"frozen", "chilled" or "ambient" from a label storage line or catalog value; "" if unclear."""
    low = text.lower()
    if re.search(r"\bfrozen\b|\bfreez\w*|-\s*18\s*°?\s*c", low):
        return "frozen"
    if re.search(r"\bchill\w*|\brefrigerat\w*|\bfridge\b|\b0\s*-\s*4\s*°?\s*c", low):
        return "chilled"
    if re.search(r"\bambient\b|\bcool,?\s+dry\b|\bdry\s+place\b|\broom\s+temperature\b", low):
        return "ambient"
    return ""


def batch_code(text: str) -> str:
    """A batch code such as A3579 (one letter and four digits). SKUs always have a dash, so they never match."""
    found = re.search(r"\b([A-Za-z]\d{4})\b", text)
    return found[1].upper() if found else ""


def alias_note(row: dict[str, Any]) -> str:
    """Say when the customer's SMX- code was answered as its SM- twin (client ruling, 17 Nov:
    same product; the SM- price and label are the correct ones)."""
    alias = row.get("alias_of")
    if not alias:
        return ""
    return (f"Note: {alias} is the same product as {row['sku']}; the {alias} code came from our "
            f"platform move. The {row['sku']} price and label apply.")


class EnquiryTools:
    def __init__(self, repository: CommerceRepository | None = None,
                 sources: LocalSources | None = None,
                 facts: VerifiedFactsReader | None = None):
        self.repository = repository or CommerceRepository()
        self.sources = sources or LocalSources()
        self.facts = facts or VerifiedFactsReader()

    def product_enquiry_tool(self, query: str, confirmed: bool = False,
                             read_label: str | bool = "", customer_text: str = "") -> ToolResult:
        """Product enquiry. Catalog lookup, or verified label facts when a label topic is asked."""
        return self._product_enquiry(query, confirmed, read_label, customer_text)

    def _product_enquiry(self, query: str, confirmed: bool = False,
                         read_label: str | bool = "", customer_text: str = "") -> ToolResult:
        """Catalog lookup. Several matches -> ask the customer to pick a SKU.
        One match -> answer from catalog, or from the verified label if a label fact was asked."""
        products = self.repository.products(query)
        batch = batch_code(query)
        if not products and batch:
            # A batch code ("batch A3579") names the product through the verified label facts.
            try:
                skus = self.facts.skus_for_batch(batch)
            except SourceError as exc:
                return ToolResult("error", f"Batch {batch}: {exc}", ["verified_facts"])
            if not skus:
                return ToolResult("undetermined",
                                  f"I couldn't find batch {batch} in the verified label facts. "
                                  "Please check the batch number or ask our staff.", ["verified_facts"])
            products = [row for sku in skus for row in self.repository.products(sku)]
        if not products:
            return ToolResult("not_found", "I couldn't find that product in our catalogue. Could you try the full product name, or its SKU code (it starts with SM-)?",
                              ["shiokmart.catalog"])
        candidates = [{"sku": row["sku"], "name": output_guard(row["product_name"])}
                      for row in products]
        if len(products) > 1 and read_label == "halal" and not OTHER_TOPIC.search(customer_text or ""):
            # Several products match a halal question: answer each label, with the answer first (no pick list).
            grouped = [(row["sku"], output_guard(row["product_name"]), self.facts.lookup(row["sku"], "halal"))
                       for row in products]
            answer, cited = group_halal_answer(grouped)
            return ToolResult("found", answer, cited, image_skus=[row["sku"] for row in products])
        if len(products) > 1 and read_label == "allergens":
            # A plain allergy question that matches several products: give every product's label lines at
            # once, with identical lines shown once (founder reply, 17 Nov, point 5). No pick list.
            grouped = [(row["sku"], output_guard(row["product_name"]),
                        {cat: self.facts.lookup(row["sku"], cat) for cat, _ in ALLERGEN_LINES})
                       for row in products]
            answer, cited = group_allergen_answers(grouped, asked=customer_text or query)
            # No candidates: every match is already answered, so the app shows no Confirm buttons.
            return ToolResult("found", answer + "\n\n" + ALLERGEN_CAVEAT, cited,
                              image_skus=[row["sku"] for row in products])
        if len(products) > 1:
            names = "\n".join(f"- {row['name']} ({row['sku']})" for row in candidates)
            return ToolResult("ambiguous",
                              "Several products match. Please pick one by SKU:\n" + names,
                              ["shiokmart.catalog"], candidates=candidates)
        row = products[0]
        result = self._answer_row(row, query, batch, read_label)
        note = alias_note(row)
        if note and note not in result.answer:
            result.answer += f"\n{note}"
        return result

    def _answer_row(self, row: dict[str, Any], query: str, batch: str,
                    read_label: str | bool) -> ToolResult:
        """Answer one product row: a label fact, stock, reviews, or the catalog summary."""
        topic = "label" if read_label is True else read_label
        if topic == "allergens":
            res = self.label_allergens(row, batch)
            if res.outcome == "found" and REVIEW_QUERY.search(query):
                res.answer += (
                    "\nCustomer reviews reflect individual claims rather than verified ingredient lists; "
                    "this answer is taken from the verified product label."
                    f"\n{STAFF_NOTE}Label-vs-review allergen enquiry for {row['sku']}; "
                    "log any conflicting review for brand verification."
                )
            return res
        if topic in LABEL_FACTS:
            return self.label_fact(row, topic, batch)
        if topic == "label":
            return self.label_summary(row, batch)
        if topic == "stock":
            return self.stock_fact(row)
        if topic == "reviews":
            return self.reviews_fact(row, query)
        if topic == "dietary":
            answer = (
                f"{row['product_name']} ({row['sku']})\n"
                "Vegan or vegetarian suitability is not stated on the product label. "
                "Please check the ingredients list or contact customer support."
            )
            return self.with_image(ToolResult("undetermined", answer, ["shiokmart.catalog"], sku=row["sku"]), row)
        answer = (
            f"{row['product_name']} ({row['sku']})\n"
            f"Brand: {row['brand']}\nPrice: SGD {money(row['unit_price']):.2f}\n"
            f"Catalog net weight: {row['net_weight_g']} g\n"
            # The catalog storage column is unreliable (C11). A plain answer replaces it with the label's
            # storage line below; a price or weight question leaves storage out, so it needs no label lookup.
            + (f"Catalog status: {row['status']}." if read_label
               else f"Catalog storage: {row['storage_type']}; catalog status: {row['status']}.")
        )
        if row["net_weight_g"] is None:
            answer = answer.replace("None g", "not available")
        sources = ["shiokmart.catalog"]
        outcome = "found"
        if not read_label:  # a plain product question shows the verified storage line (C11)
            answer, sources = self.storage_from_label(row, answer, sources)
        return self.with_image(ToolResult(outcome, answer, sources), row)

    def with_image(self, result: ToolResult, row: dict[str, Any]) -> ToolResult:
        """Attach the product's label image and its citation."""
        result.sku = row["sku"]
        image = self.sources.image_path(row["sku"])
        if image:
            name = (str(image.relative_to(self.sources.config.image_dir))
                    if image.is_relative_to(self.sources.config.image_dir) else image.name)
            if name not in result.sources:
                result.sources.append(name)
            result.image_sku = row["sku"]
        return result

    def label_fact(self, row: dict[str, Any], topic: str, batch: str = "") -> ToolResult:
        """Answer a label fact only from the verified facts published by stage 4.

        A value is returned only when a person's decision (or a stage 2 pass) recorded it for a
        label photo. A gap, or a product with no verified facts, is said plainly. Nothing is guessed.
        """
        _, name = LABEL_FACTS[topic]
        category = LABEL_CATEGORY[topic]
        sku = row["sku"]
        title = f"{row['product_name']} ({sku})"
        try:
            lookup = self.facts.lookup(sku, category)
        except SourceError as exc:
            answer = f"{title}\n{name}: {exc}"
            return self.with_image(ToolResult("error", answer, ["verified_facts"], sku=sku), row)
        if batch:
            lookup = filter_lookup(lookup, batch)
            if not lookup.facts and not lookup.gaps:
                answer = f"{title}\n{name}: no verified value for batch {batch}. Please ask our staff."
                return self.with_image(ToolResult("undetermined", answer, [], sku=sku), row)
        outcome, answer, sources = render_lookup(title, name, lookup, category)
        if outcome != "found":
            return self.with_image(ToolResult(outcome, answer, sources, sku=sku), row)
        if topic == "expiry":
            answer += "\n" + BATCH_CAVEAT
        if topic.startswith("allergens"):
            answer += "\n" + ALLERGEN_CAVEAT
        return self.with_image(ToolResult("found", answer, sources, sku=sku), row)

    def label_allergens(self, row: dict[str, Any], batch: str = "", with_ingredients: bool = True) -> ToolResult:
        """Allergens from the label: the printed Ingredients line, then the 'contains' and 'may
        contain' lists together, so a question about one allergen (e.g. sesame) is answered from
        whichever list names it. The answer names the photo and batch it was read from."""
        sku = row["sku"]
        title = f"{row['product_name']} ({sku})"
        sections, sources, found, read_from = [], [], False, []
        # The all-in-one label answer already shows the Ingredients line, so it asks without it.
        topics = (("ingredients", "Ingredients"),) if with_ingredients else ()
        for topic, name in topics + (("allergens_contains", "Contains"), ("allergens_may_contain", "May contain")):
            try:
                lookup = self.facts.lookup(sku, LABEL_CATEGORY[topic])
            except SourceError as exc:
                return self.with_image(ToolResult("error", f"{title}\nAllergens: {exc}", ["verified_facts"], sku=sku), row)
            if batch:
                lookup = filter_lookup(lookup, batch)
            _, _, cited = render_lookup(title, name, lookup, LABEL_CATEGORY[topic])
            sources.extend(s for s in cited if s not in sources)
            if lookup.facts:
                found = found or topic != "ingredients"
                sections.append(f"{name}:\n" + "\n".join(f"- batch {f.batch}: {f.raw or f.value}" for f in lookup.facts))
                read_from.extend((f.photo_file, f.batch) for f in lookup.facts)
        if not found:
            answer = (f"{title}\nAllergens: there is no readable label for this product yet, so I can't "
                      f"answer from the label. {SUPPORT_CONTACT}")
            return self.with_image(ToolResult("undetermined", answer, sources, sku=sku), row)
        photos = "; ".join(dict.fromkeys(f"{photo} (batch {b})" for photo, b in read_from if photo))
        origin = f"Read from the label photo {photos}. " if photos else ""
        answer = f"{title}\n" + "\n".join(sections) + "\n" + origin + ALLERGEN_CAVEAT
        return self.with_image(ToolResult("found", answer, sources, sku=sku), row)

    def storage_from_label(self, row: dict[str, Any], answer: str, sources: list[str]) -> tuple[str, list[str]]:
        """Client ruling, 17 Nov (C11): the catalog storage column is unreliable and the label is right.
        A plain product answer shows the verified label storage line in its place and cites the photo.
        With no verified label line the catalog value stays."""
        try:
            lookup = self.facts.lookup(row["sku"], "storage")
        except SourceError:
            return answer + "\nI couldn't check the label storage line right now.", sources
        if not lookup.facts:
            return answer, sources
        shown = "; ".join(f"{fact.raw or fact.value} (batch {fact.batch})" for fact in lookup.facts)
        answer = answer.replace(f"Catalog storage: {row['storage_type']}; ", f"Storage (from the label): {shown}; ")
        _, _, cited = render_lookup(row["product_name"], "Storage", lookup, "storage")
        return answer, sources + [src for src in cited if src not in sources]

    def label_summary(self, row: dict[str, Any], batch: str = "") -> ToolResult:
        """A general label question: every verified label fact for the product, one block per field."""
        blocks, sources, outcomes = [], [], set()
        for topic in LABEL_SUMMARY_TOPICS:
            result = (self.label_allergens(row, batch, with_ingredients=False) if topic == "allergens"
                      else self.label_fact(row, topic, batch))
            outcomes.add(result.outcome)
            if result.outcome == "error":
                return result
            blocks.append(result.answer)
            sources.extend(s for s in result.sources if s not in sources)
        outcome = "found" if "found" in outcomes else "undetermined"
        return self.with_image(ToolResult(outcome, "\n\n".join(blocks), sources, sku=row["sku"]), row)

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
        if rec["expiry_nearest_batch_raw"]:
            lines.append(STOCK_BATCH_CAVEAT)
        outcome = "undetermined" if (rec["has_qc_hold"] or rec["has_damaged"]) else "found"
        return ToolResult(outcome, "\n".join(lines), sources, sku=row["sku"])

    def verified_allergen_text(self, sku: str) -> str | None:
        """All verified ingredient and allergen text for a product, as one string for matching.
        None when there are no verified facts for it, or they cannot be read (the caller says so)."""
        try:
            texts = []
            for category in ("ingredients", "allergens_contains", "allergens_may_contain"):
                texts.extend(f.raw or f.value for f in self.facts.lookup(sku, category).facts)
        except SourceError:
            return None
        return " ".join(texts) if texts else None

    def reviews_fact(self, row: dict[str, Any], query: str = "") -> ToolResult:
        """Answer customer review enquiries using deduplicated, opinion-framed reviews."""
        title = f"{row['product_name']} ({row['sku']})"
        review_info = self.sources.reviews(row["sku"], query=query, limit=3,
                                           label_allergen_text=self.verified_allergen_text)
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
                           consignment: str | None = None,
                           query: str = "") -> ToolResult:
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
            answer += f"\nNo courier match (no handover record). Using orders status: {status}."
        est_date, basis = estimate_delivery_date(order, courier)
        if est_date is not None and status != "CANCELLED":
            answer += (
                f"\nEstimated delivery: {est_date.strftime('%d/%m/%Y')} "
                f"(estimate based on {basis}; courier file records handover, not delivery)."
            )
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
            bundle_label = BUNDLE_NAMES.get(item["sku"].upper(), "")
            sku_display = f"{item['sku']} ({bundle_label})" if bundle_label else item["sku"]
            answer += f"\nItem {sku_display}: quantity {qty}, line total SGD {subtotal:.2f}."
            if item["sku"].upper().startswith("BND-"):
                answer += " Bundle details require manual review (legacy system)."
        if status in {"REFUND", "REFUNDED", "PARTIAL_REFUND"}:
            refunds = self.repository.refunds(order["order_id"])
            text, _ = refund_lines(refunds, order["order_total"], shipping_fee=order.get("shipping_fee", 0))
            answer += "\n" + text
            refund_conflict = _refund_order_conflict(status, refunds, order["order_total"])
            if refund_conflict:
                answer += "\n" + refund_conflict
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
        """A courier record of a lost, returned or failed delivery goes to a person (source-rules §2.8).

        Returns the courier status shown to the customer, a customer line with how to reach support,
        and a staff detail naming the consignments. The answer's sources are the caller's own."""
        statuses = {row.get("delivery_status", "UNKNOWN") for row in courier_rows}
        meaning = {
            "LOST_CLAIM": "a lost-parcel claim",
            "RTS": "the parcel was returned to sender",
            "EXCEPTION": "a delivery exception",
        }
        problem = next((status for status in meaning if status in statuses), "")
        if not problem:
            return {"outcome": "proceed"}
        consignments = ", ".join(row["consignment_no"] for row in courier_rows
                                 if row.get("delivery_status") == problem)
        return {
            "outcome": "route_to_backend_cs",
            "courier_status": ", ".join(sorted(statuses)),
            "answer": (
                f"The courier record shows {meaning[problem]} ({problem}) for consignment {consignments}. "
                "A person needs to check this before refund eligibility can be decided. "
                f"{SUPPORT_CONTACT} No handoff has been submitted from this chat."
            ),
            "detail": f"courier status {problem} for consignment {consignments}; route to customer support.",
        }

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
        """Storage of an ordered item: "frozen", "chilled", "ambient", or "" when it cannot be told.

        The verified label storage line comes first and the catalog column second (client ruling C11:
        the catalog column is unreliable). A bundle, an unknown SKU or an unreadable source gives "",
        never an assumed "ambient"."""
        sku = str(item.get("sku", "")).upper()
        if not re.fullmatch(r"SMX?-\d{3,6}", sku):
            return ""
        try:
            rows = self.repository.products(sku)
        except SourceError:
            return ""
        if len(rows) != 1:
            return ""
        row = rows[0]  # an SMX- code resolves to its SM- twin here
        try:
            label = " ".join(f.raw or f.value for f in self.facts.lookup(row["sku"], "storage").facts)
        except SourceError:
            label = ""
        return storage_kind(label) or storage_kind(str(row.get("storage_type") or ""))

    @staticmethod
    def _refund_processing_line(channel: str | None = None) -> str:
        """Return the channel-appropriate refund processing timeline."""
        ch = (channel or "").strip().upper()
        if ch in {"SHOPEE", "LAZADA"}:
            return f"{ch.title()} orders follow the platform's refund timeline instead of ShiokMart's 5 to 7 working days."
        return "CS will process it to your original payment method within 5 to 7 working days."

    def _evaluate_refund_scenario(
        self,
        query: str,
        channel: str | None = None,
        items: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any] | None:
        """Evaluate clear-cut refund scenarios against returns policy clauses (v3 + v2 14-day window)."""
        if not query or not query.strip():
            return None
        q = query.lower()
        timeline = self._refund_processing_line(channel)

        # Clause 6: Allergy-related complaints always escalate to management SAME DAY.
        if re.search(r"\b(allerg\w*|reaction|anaphyl\w*|rash|swelling|hives)\b", q):
            return {
                "outcome": "escalate_management",
                "answer": (
                    "Allergy-related complaints are escalated to ShiokMart management for SAME DAY review "
                    "and are not handled through the standard refund flow. "
                    "Please contact support@shiokmart.sg or WhatsApp (number on the website), "
                    "Mon to Sat 09:00 to 18:00 (closed on public holidays)."
                ),
                "handoff_reason": "Allergy-related complaint requires SAME DAY management escalation (clause 6).",
                "missing_fields": [],
            }

        # Out of policy: cheaper elsewhere / price match.
        if re.search(r"\b(cheaper|price\s*match|lower\s*price|supermarket\s+downstairs)\b", q):
            return {
                "outcome": "undetermined",
                "answer": (
                    "We do not offer price matching or refunds for items found cheaper elsewhere. "
                    "Please contact customer support (support@shiokmart.sg or WhatsApp, Mon to Sat 09:00 to 18:00, "
                    "closed on public holidays) if you would like to speak with our team."
                ),
                "handoff_reason": "Price match / cheaper elsewhere is not covered by the returns policy.",
                "missing_fields": [],
            }

        # Clause 3: Wrong item sent -> full refund + redelivery, no return needed.
        if re.search(
            r"\b(wrong\s+(?:item|product)|incorrect\s+(?:item|product)|not\s+what\s+i\s+ordered)\b"
            r"|received\s+.+\s+(?:instead|but\s+i\s+ordered)",
            q,
        ):
            return {
                "outcome": "eligible",
                "answer": (
                    "This qualifies under clause 3 of our returns policy (wrong item sent: "
                    f"full refund and redelivery, no return needed); {timeline}"
                ),
                "handoff_reason": "Qualifies under clause 3 (wrong item sent).",
                "missing_fields": [],
            }

        # Determine storage category from order items if available, else from query keywords.
        storage = "ambient"
        storage_unknown = False  # some ordered item's storage could not be told (e.g. a bundle)
        if items:
            item_storages = [self._get_item_storage(item) for item in items if item.get("sku")]
            if any(s in {"frozen", "chilled"} for s in item_storages):
                storage = next(s for s in item_storages if s in {"frozen", "chilled"})
            # Unknown, or perishable and ambient items in one order: which limit applies depends on the item.
            storage_unknown = "" in item_storages or (
                "ambient" in item_storages and any(s in {"frozen", "chilled"} for s in item_storages))
        elif re.search(r"\b(mochi|frozen|chilled|ice\s*cream|refrigerat\w*|milk|yogurt)\b", q):
            storage = "chilled"
        is_perishable = storage in {"chilled", "frozen"}

        # Clause 4: Expiry on delivery (< 30 days ambient, < 14 days chilled/frozen).
        if re.search(r"\b(expir\w*|best\s*before|use\s*by)\b", q):
            threshold = 14 if is_perishable else 30
            storage_label = "chilled/frozen" if is_perishable else "ambient"
            days_remaining = expiry_days_remaining(q)

            if days_remaining is not None:
                if storage_unknown and 14 <= days_remaining < 30:
                    return {  # under 30 qualifies for ambient, not for chilled/frozen: never guess which
                        "outcome": "undetermined",
                        "answer": (
                            "Under clause 4 of our returns policy, expiry on delivery under 30 days qualifies for "
                            "ambient items and under 14 days for chilled or frozen items. I couldn't tell which "
                            "applies to the item in this order, so customer support will check it. "
                            + SUPPORT_CONTACT
                        ),
                        "handoff_reason": "Clause 4 threshold depends on item storage, which is unknown or mixed.",
                        "missing_fields": ["item_storage"],
                    }
                if days_remaining < threshold:
                    return {
                        "outcome": "eligible",
                        "answer": (
                            f"This qualifies under clause 4 of our returns policy (expiry on delivery under "
                            f"{threshold} days for {storage_label}); {timeline}"
                        ),
                        "handoff_reason": f"Qualifies under clause 4 (expiry < {threshold} days for {storage_label}).",
                        "missing_fields": [],
                    }
                return {
                    "outcome": "ineligible",
                    "answer": (
                        "Items with expiry meeting our minimum threshold on delivery (at least 30 days for ambient, "
                        "14 days for chilled/frozen) do not qualify under clause 4. "
                        "Please contact customer support if there is another issue."
                    ),
                    "handoff_reason": "Expiry meets policy minimum threshold.",
                    "missing_fields": [],
                }
            return {
                "outcome": "undetermined",
                "answer": (
                    "Under clause 4 of our returns policy, items with under 30 days expiry on delivery (ambient) "
                    "or under 14 days (chilled/frozen) qualify for a full refund. "
                    "Please share the best-before date on the pack and your delivery date so we can check."
                ),
                "handoff_reason": "Expiry date or delivery date missing for clause 4 check.",
                "missing_fields": ["batch_expiry", "delivery_date"],
            }

        # Perishable change of mind -> hand off to a person.
        if is_perishable and re.search(r"\b(change[d]?\s+of\s+mind|don'?t\s+want|do\s+not\s+want|no\s+longer\s+want)\b", q):
            return {
                "outcome": "undetermined",
                "answer": (
                    "Change-of-mind returns on perishable (chilled/frozen) items are not covered automatically. "
                    "Please contact customer support (support@shiokmart.sg or WhatsApp, Mon to Sat 09:00 to 18:00, "
                    "closed on public holidays) for assistance."
                ),
                "handoff_reason": "Change of mind on a perishable item requires manual review.",
                "missing_fields": [],
            }

        # Clause 1: Perishable melted or damaged within 24h with photo.
        if re.search(r"\b(melt\w*|soft|spoil\w*|rotten|thawed|warm|cold\s*chain)\b", q) or (
            is_perishable and re.search(r"\b(damag\w*|defect\w*)\b", q)
        ):
            has_photo = bool(re.search(r"\b(photo|picture|pic|image|attached)\b", q)) and not bool(
                re.search(r"\b(no\s+photo|without\s+(?:a\s+)?photo|don'?t\s+have\s+(?:a\s+)?photo)\b", q)
            )
            m_ago = re.search(r"\b(\d+)\s*days?\s*ago\b", q)
            over_24h = bool(m_ago and int(m_ago.group(1)) > 1)
            if over_24h:
                return {
                    "outcome": "undetermined",
                    "answer": (
                        "Under clause 1 of our returns policy, melted or damaged perishables qualify only when "
                        "reported within 24 hours of delivery with a photo. "
                        "Please contact customer support to review your case."
                    ),
                    "handoff_reason": "Perishable issue reported outside 24-hour window.",
                    "missing_fields": [],
                }
            if has_photo:
                return {
                    "outcome": "eligible",
                    "answer": (
                        "This qualifies under clause 1 of our returns policy (perishable item arrived melted or "
                        f"damaged, reported within 24 hours with a photo); {timeline}"
                    ),
                    "handoff_reason": "Qualifies under clause 1 (perishable within 24h with photo).",
                    "missing_fields": [],
                    "window_days": 1,
                }
            return {
                "outcome": "undetermined",
                "answer": (
                    "Under clause 1 of our returns policy, melted or damaged perishables qualify if reported within "
                    "24 hours of delivery with a photo. Please share a photo of the item (or contact customer support "
                    "if you don't have one)."
                ),
                "handoff_reason": "Photo evidence required for clause 1 perishable check.",
                "missing_fields": ["photo_evidence"],
            }

        # Clause 2 (with v2 14-day override): Unopened ambient item inside 14-day window.
        if re.search(r"\b(unopened|sealed|opened|return|change[d]?\s+of\s+mind)\b", q):
            if re.search(r"\bopened\b", q) and not re.search(r"\bunopened\b", q):
                return {
                    "outcome": "undetermined",
                    "answer": (
                        "Under clause 2 of our returns policy, ambient items must be unopened to qualify for a return. "
                        "Opened items are not eligible automatically; please contact customer support."
                    ),
                    "handoff_reason": "Opened item is not covered by automatic ambient return.",
                    "missing_fields": [],
                }
            if re.search(r"\bunopened\b", q):
                m_days = re.search(r"\b(\d+)\s*days?\b", q)
                if m_days:
                    days_since = int(m_days.group(1))
                    if days_since <= 14:
                        return {
                            "outcome": "eligible",
                            "answer": (
                                "This qualifies under clause 2 of our returns policy (14-day return window for "
                                f"unopened ambient items); {timeline}"
                            ),
                            "handoff_reason": "Qualifies under clause 2 (unopened ambient within 14 days).",
                            "missing_fields": [],
                            "window_days": 14,
                        }
                    return {
                        "outcome": "ineligible",
                        "answer": (
                            "This is outside the 14-day return window for unopened ambient items. "
                            "Please contact customer support if you need further assistance."
                        ),
                        "handoff_reason": "Outside 14-day return window.",
                        "missing_fields": [],
                    }
                return {
                    "outcome": "undetermined",
                    "answer": (
                        "Unopened ambient items qualify under clause 2 within 14 days of delivery. "
                        "When was your order delivered?"
                    ),
                    "handoff_reason": "Delivery date needed for 14-day window check.",
                    "missing_fields": ["delivery_date"],
                }

        # Clause 5: refund timing. Marketplace orders follow the platform's timeline. The order's
        # channel comes from the database; with no order, the customer's own words name it.
        if re.search(r"\b(when|how\s+long|how\s+many\s+days)\b.*\brefund|\brefund\w*\b.*\b(when|how\s+long|how\s+many\s+days)\b", q):
            stated = re.search(r"\b(shopee|lazada)\b", q)
            marketplace = (channel or (stated.group(1) if stated else "")).strip().upper()
            if marketplace in {"SHOPEE", "LAZADA"}:
                return {
                    "outcome": "undetermined",
                    "answer": (
                        f"{self._refund_processing_line(marketplace)} "
                        "Eligibility itself is not decided here."
                    ),
                    "handoff_reason": "Marketplace refund timing follows the platform (clause 5).",
                    "missing_fields": [],
                }

        return None

    @staticmethod
    def _check_stated_timing(scenario: dict[str, Any] | None, est_date: date | None,
                             today: date | None = None) -> dict[str, Any] | None:
        """A case that qualifies only on the customer's stated timing (clause 1's 24 hours, clause 2's
        14 days) does not qualify when the order's own estimated delivery is outside that window.
        The estimate is not proof of delivery either, so neither side is picked: a person checks."""
        window = (scenario or {}).get("window_days")
        if scenario is None or scenario["outcome"] != "eligible" or not window or est_date is None:
            return scenario
        elapsed = ((today or date.today()) - est_date).days
        if elapsed <= window:
            return scenario
        window_text = "24-hour reporting window" if window == 1 else f"{window}-day return window"
        return {
            "outcome": "undetermined",
            "answer": (
                f"Your message places delivery inside the {window_text}, but our records estimate delivery "
                f"on {est_date.strftime('%d/%m/%Y')}, which is outside it. That date is an estimate, not proof "
                "of delivery, so customer support will check when your order actually arrived before "
                f"eligibility is decided. {SUPPORT_CONTACT}"
            ),
            "handoff_reason": (
                f"Customer-stated timing conflicts with estimated delivery {est_date.isoformat()} "
                f"({elapsed} days ago, window {window} days)."
            ),
            "missing_fields": ["delivery_date"],
        }

    def refund_policy_tool(self, query: str = "") -> ToolResult:
        """Explain the supplied policy or evaluate a clear scenario without inventing an order."""
        policy = self.sources.policy()
        sources = [f"{policy['source']} (sha256 {policy['version']})"]
        scenario = self._evaluate_refund_scenario(query)
        if scenario is not None:
            answer = (
                f"{scenario['answer']}\n"
                "Policy source: returns policy.\n"
                + self._refund_policy_reference(policy)
            )
            return ToolResult(
                scenario["outcome"],
                answer,
                sources,
                business_status=scenario["outcome"],
                missing_fields=scenario["missing_fields"],
                handoff_reason=scenario["handoff_reason"],
            )
        if POLICY_QUESTION.search(query or ""):
            return ToolResult(
                "found",
                f"{POLICY_SUMMARY}\nPolicy source: returns policy.\n" + self._refund_policy_reference(policy),
                sources,
            )
        answer = (
            "Eligibility: undetermined. Manual review is needed.\n"
            "Please provide the order ID to check refund records, delivery date, "
            "item condition, photo evidence and expiry at delivery.\n"
            "Contact customer support; no handoff has been submitted.\n"
            "Policy source: returns policy.\n"
            + self._refund_policy_reference(policy)
        )
        return ToolResult(
            "undetermined", answer,
            sources,
            missing_fields=["order_id", "delivery_date", "report_date", "item_condition",
                            "photo_evidence", "batch_expiry"],
        )

    def _refund_policy_reference(self, policy: dict[str, str]) -> str:
        """Quote runtime policy clauses and flag conflicting return windows."""
        windows = sorted(set(re.findall(r"\b(\d+)[ -]day\b", policy["text"], re.I)), key=int)
        conflict = (
            f"{STAFF_NOTE}The supplied policy conflicts on {' versus '.join(windows)} days; "
            "the more generous window must be honoured, not silently narrowed.\n"
            if len(windows) > 1 else ""
        )
        clauses = [line for line in policy["text"].splitlines()
                   if line[:2] in {"1.", "2.", "3.", "4.", "5.", "6."}]
        eligibility_note = (
            f"{STAFF_NOTE}A case may be full refund eligible under the quoted policy, but final "
            "eligibility remains undetermined until the evidence is verified.\n"
            if any("full refund" in clause.lower() for clause in clauses) else ""
        )
        return (
            conflict + eligibility_note
            + f"{STAFF_NOTE}Policy reference (draft, subject to review):\n"
            + "\n".join(STAFF_BLOCK_INDENT + clause for clause in clauses)
        )

    def refund_by_id_tool(self, refund_id: int, query: str = "") -> ToolResult:
        """Look up a refund record by refund_id and delegate to refund_enquiry_tool."""
        row = self.repository.refund_by_id(refund_id)
        if row is None:
            return ToolResult(
                "not_found",
                f"No matching refund record was found for refund {refund_id}. Please verify the refund ID.",
                ["shiokmart.refunds"],
            )
        return self.refund_enquiry_tool(int(row["order_id"]), status_only=True, query=query)

    def refund_enquiry_tool(
        self, order_id: int, status_only: bool = False, query: str = "", refund_id: int | None = None
    ) -> ToolResult:
        """Show refund records and why eligibility is or is not decided. It never
        approves a refund: the policy is a draft, so the answer stays "undetermined".
        An order that already has refund records gets each record's status and amount
        only, whatever the question's wording. Otherwise the eligibility answer follows;
        with status_only (a "refund status" question) the policy lines are left out.
        
        Complaint wording cannot bypass delivery checks or establish missing evidence.
        Policy clauses and reconciliation notes remain available to the staff view.
        """
        if refund_id is not None:
            ref_row = self.repository.refund_by_id(refund_id)
            if ref_row is None or int(ref_row["order_id"]) != order_id:
                return ToolResult(
                    "clarification",
                    f"Refund {refund_id} is not linked to order {order_id}. Please verify the order ID and refund ID.",
                    ["shiokmart.refunds"],
                    order_id=order_id,
                )
        order = self.repository.order(order_id)
        refunds = self.repository.refunds(order_id) if order else []
        if order and refunds:
            text, exceeds = refund_lines(
                refunds, order["order_total"], dated=True, shipping_fee=order.get("shipping_fee", 0)
            )
            refund_conflict = _refund_order_conflict(order["status"], refunds, order["order_total"])
            if refund_conflict:
                text = f"{text}\n{refund_conflict}"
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
        
        # Clause 6: Allergy-related complaints always escalate to management SAME DAY.
        early_scenario = self._evaluate_refund_scenario(query, channel=order.get("channel"))
        if early_scenario is not None and early_scenario["outcome"] == "escalate_management":
            answer = (
                f"Order {order_id}\n"
                f"Order Status: {status}\n\n"
                f"{early_scenario['answer']}\n"
                "Policy source: returns policy.\n\n"
            )
            if not status_only:
                answer += self._refund_policy_reference(policy)
            return ToolResult(
                early_scenario["outcome"],
                answer,
                sources,
                business_status=early_scenario["outcome"],
                order_id=order_id,
                handoff_reason=early_scenario["handoff_reason"],
            )

        # NEW: Check courier status for June orders (Layer 2) - only if order status is valid
        courier_check = self._check_courier_status(courier)
        if courier_check["outcome"] != "proceed":
            answer = (
                f"Order {order_id}\n"
                f"Order Status: {status}\n"
                f"Courier Status: {courier_check['courier_status']}\n"
                f"Refund Status: None. {text}\n"
                f"Eligibility: Undetermined. Manual review is needed.\n\n"
                f"{courier_check['answer']}\n"
                f"{STAFF_NOTE}Courier delivery issue: {courier_check['detail']}\n"
                "Policy source: returns policy.\n\n"
            )
            if not status_only:
                answer += self._refund_policy_reference(policy)
            return ToolResult(
                courier_check["outcome"],
                answer,
                sources,
                business_status=courier_check["outcome"],
                order_id=order_id,
                handoff_reason=courier_check["detail"],
            )
        
        # Delivery evidence is checked regardless of complaint wording.
        statuses = {row["delivery_status"] for row in courier}
        reason = ""
        outcome = "undetermined"
        courier_status_display = ', '.join(sorted(statuses)) if statuses else "Not found"

        est_date, basis = estimate_delivery_date(order, courier)
        boundary_note = window_boundary_note(est_date, query)
        est_line = (
            f"Estimated delivery: {est_date.strftime('%d/%m/%Y')} "
            f"(estimate based on {basis}; not proof of actual delivery)\n"
            if est_date is not None and status != "CANCELLED"
            else ""
        )

        # A cancelled order with no courier record saying otherwise has no delivered
        # item to return. A courier row that contradicts it still goes to manual review below.
        if status == "CANCELLED" and statuses <= {"CANCELLED"}:
            answer = (
                f"Order {order_id}\n"
                f"Order Status: {status}\n"
                f"Courier Status: {courier_status_display}\n"
                f"Refund Status: None. {text}\n"
                f"Eligibility: cancelled, so not eligible\n\n"
                f"The order record shows CANCELLED, so there is no delivered item to return.\n"
                f"No refund has been initiated by this read-only app.\n"
                f"Contact support at support@shiokmart.sg or on WhatsApp if you believe this is wrong. "
                f"Policy source: returns policy.\n\n"
            )
            if not status_only:
                answer += self._refund_policy_reference(policy)
            return ToolResult("ineligible", answer, sources, business_status="ineligible",
                              order_id=order_id)

        if courier and len(statuses) != 1:
            reason = "Courier shipments have conflicting delivery statuses."
        elif courier and status != "DELIVERED" and statuses != {status}:
            reason = "Orders and courier statuses conflict; delivery precedence cannot determine refund eligibility."
        elif courier and (status != "DELIVERED" or not statuses.issubset({"DELIVERED", "LOST_CLAIM"})):
            if status == "DELIVERED" and statuses != {"DELIVERED"}:
                reason = "Orders and courier statuses conflict; manual review is required."
            else:
                outcome = "ineligible"
                reason = "The required delivered-order / delivered-or-lost-claim courier condition is not met."
        elif not courier and status != "DELIVERED":
            outcome = "ineligible"
            reason = "The required delivered-order condition is not met."
        elif boundary_note:
            reason = boundary_note
        else:
            items = self.repository.items(order_id) if hasattr(self.repository, "items") else []
            scenario = self._evaluate_refund_scenario(query, channel=order.get("channel"), items=items)
            scenario = self._check_stated_timing(scenario, est_date)
            if scenario is not None:
                answer = (
                    f"Order {order_id}\n"
                    f"Order Status: {status}\n"
                    f"Courier Status: {courier_status_display}\n"
                    f"{est_line}"
                    f"Refund Status: None. {text}\n"
                    f"Eligibility: {scenario['outcome']}\n\n"
                    f"{scenario['answer']}\n"
                    "Policy source: returns policy.\n\n"
                )
                if not status_only:
                    answer += self._refund_policy_reference(policy)
                return ToolResult(
                    scenario["outcome"],
                    answer,
                    sources,
                    business_status=scenario["outcome"],
                    order_id=order_id,
                    missing_fields=scenario["missing_fields"],
                    handoff_reason=scenario["handoff_reason"],
                )
            if not courier:
                reason = "Courier delivery evidence is missing; order date is not proof of delivery date."
            else:
                reason = (
                    "The delivery-status condition is met, but final eligibility is undetermined. "
                    f"Additional verification is needed including delivery date, item condition, "
                    f"photo evidence and product expiry."
                )
        # Format clean output for customer
        answer = (
            f"Order {order_id}\n"
            f"Order Status: {status}\n"
            f"Courier Status: {courier_status_display}\n"
            f"{est_line}"
            f"Refund Status: None. {text}\n"
            f"Eligibility: {outcome}\n\n"
            f"{reason}\n\n"
            f"Your refund eligibility cannot be determined without additional information.\n"
            f"No refund has been initiated by this read-only app.\n"
            f"Contact customer support. Policy source: returns policy.\n\n"
        )
        
        answer += (
            f"Please contact our customer support team with the following details:\n"
            f"- Delivery date and proof\n"
            f"- Item condition and photo evidence\n"
            f"- Product expiry date\n"
            f"- Any relevant order changes or notes\n\n"
        )
        
        if not status_only:
            answer += self._refund_policy_reference(policy)
        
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
