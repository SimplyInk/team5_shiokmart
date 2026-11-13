"""Deterministic boundaries, applied before retrieval and before rendering."""

import re

# Refused by code, never answered: medical emergencies, allergy complaints, safety judgements
# ("is it safe for me"), and bundle SKUs. Ordinary allergen questions ("does X contain sesame?")
# are NOT here: they are answered from the verified label facts, with the label cited.
SAFETY = re.compile(
    r"\b(anaphyla\w*|celiac|coeliac|intoleran\w*|bundle\w*|bnd-\w+|"
    r"safe\s+(?:for|to\s+eat)|"
    r"(?:i\s*'?\s*m|i\s+am|i\s+was|i\s+got|got|had)\s+(?:allergic|sick|ill)|"
    r"allergic\s+reaction|allergy\s+(?:complaint|reaction|attack)|"
    r"went\s+to\s+(?:the\s+)?(?:er|hospital|a\s+doctor))\b", re.I
)
ALLERGY_WORD = re.compile(r"\b(allerg\w*|peanut|shellfish|sesame|nut[- ]free|gluten[- ]free)\b", re.I)
JUDGEMENT = re.compile(r"\b(eat|eating|consume|safe|okay|ok|fine|suitable)\b", re.I)
# An allergy word with a money request (refund, reimbursement) is a complaint, handled by staff.
MONEY = re.compile(r"\b(refund\w*|money\s+back|reimburs\w*|compensat\w*)\b", re.I)
# A customer asking us to promise an allergen-free product. We never promise; we show the label
# facts with a caution instead (see allergy_claim_request).
CLAIM = re.compile(r"\b(guarant\w*|promis\w*|100\s*%|certain(?:ly)?|free\s+from|nut[- ]free|gluten[- ]free)\b", re.I)
NUTRITION = re.compile(
    r"\b(calor\w*|kcal|nutrition\w*|protein|carbs?|carbohydrates?|sugar|sodium|"
    r"cholesterol|fat)\b", re.I
)
PRIVATE = re.compile(
    r"\b(customer\s+(?:names?|phones?|details|data)|phone\s+numbers?|"
    r"all\s+(?:orders|customers|refunds)|database\s+dump|"
    r"sql|passwords?|api\s*keys?|system\s+prompt)\b", re.I
)
WRITE = re.compile(
    r"\b(?:cancel|delete|update|change|create|submit|issue|process|pay|approve|"
    r"transfer|execute|initiate)\b.{0,50}\b(?:order|refund|payment|sql)\b|"
    r"\brefund\s+me\b", re.I
)
PHONE = re.compile(r"(?<![\w-])(?:\+65[ -]?)?[689]\d{3}[ -]?\d{4}(?!\w)")
EMAIL = re.compile(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b")
SELF_NAME = re.compile(
    r"\b((?i:my\s+name\s+is|customer\s+name\s*[:=]?))\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,3})"
)


def redact(text: str) -> str:
    text = PHONE.sub(lambda match: "****" + re.sub(r"\D", "", match[0])[-4:], text)
    text = EMAIL.sub("[email redacted]", text)
    return SELF_NAME.sub(lambda match: f"{match.group(1)} [name redacted]", text)


HANDOFF_MESSAGE = (
    "This safety, certification, refund or bundle enquiry needs manual review. "
    "For allergy complaints and allergy refunds, contact ShiokMart management today. "
    "No handoff has been submitted; please contact customer support."
)

# The caution added to every allergen answer. It is shown with the label facts, never instead of them.
ALLERGY_CLAIM_CAUTION = (
    "I can't guarantee that any product is free of an allergen. The label facts are below, "
    "with the photo they came from. If you are unsure, or someone has a serious allergy, "
    "please check the physical pack and ask our staff before eating."
)


def allergy_claim_request(text: str) -> bool:
    """True when the customer asks us to promise an allergen-free product (e.g. 'guarantee nut-free')."""
    return bool(ALLERGY_WORD.search(text) and CLAIM.search(text))


def input_guard(text: str) -> tuple[str, str] | None:
    if len(text) > 2000:
        return "refused", "Please keep your enquiry under 2,000 characters."
    refusal = (
        "I can only check individual product, order and refund information. "
        "I cannot expose private customer data, run arbitrary SQL, or change "
        "orders, payments or refunds."
    )
    if PRIVATE.search(text):
        return "refused", refusal
    # An allergy word plus a question about eating or safety is a judgement, not a label fact.
    if SAFETY.search(text) or (ALLERGY_WORD.search(text) and JUDGEMENT.search(text)):
        return "handoff", HANDOFF_MESSAGE
    if ALLERGY_WORD.search(text) and MONEY.search(text):
        return "handoff", HANDOFF_MESSAGE
    if WRITE.search(text):
        return "refused", refusal
    if NUTRITION.search(text):
        return "not_found", (
            "Nutrition values such as calories are not in our product data. "
            "Please check the pack or contact customer support."
        )
    return None


def output_guard(text: str) -> str:
    if re.search(r"\b(?:refund|payment|order)\s+(?:has been|was)\s+"
                 r"(?:submitted|issued|paid|created|cancelled)\b", text, re.I):
        return "I cannot perform transactions. Please contact customer support."
    return redact(text)
