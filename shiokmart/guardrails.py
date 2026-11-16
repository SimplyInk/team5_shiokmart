"""Deterministic boundaries, applied before retrieval and before rendering."""

import re

SAFETY = re.compile(
    r"\b(allerg\w*|anaphyla\w*|nut[- ]free|gluten[- ]free|"
    r"safe\s+(?:for|to\s+eat)|peanut|shellfish|sesame|celiac|coeliac|"
    r"intoleran\w*|"
    # Symptoms a customer reports after eating, without saying "allergy".
    r"rash|hives|swell\w*|swollen|reaction|itch\w*|vomit\w*|breath\w*|hospital|sick|unwell|"
    r"red\s+spots?|wheez\w*|faint\w*|dizz\w*|diarrh\w*|nause\w*|"
    r"throat\s+(?:felt\s+)?(?:tight|swollen|itch\w*|clos\w*|hurt\w*)|tight\s+throat|"
    # A reported sore throat ("I had a sore throat after eating"), not "good for a sore throat?".
    r"(?:had|have|got|has)\s+(?:an?\s+)?sore\s+throat|sore\s+throat\s+(?:after|from|since)|"
    r"clinic|doctor)\b", re.I
)
BUNDLE = re.compile(r"\b(bundle\w*|bnd-\w+)\b", re.I)
REVIEW_QUERY = re.compile(r"\b(reviews?|ratings?|complaints?|customers?\s+say)\b", re.I)
NUTRITION = re.compile(
    r"\b(calor\w*|kcal|nutrition\w*|protein|carbs?|carbohydrates?|sodium|cholesterol)\b|"
    r"\b(?:how\s+much|amount\s+of|grams?\s+of|g\s+of|level\s+of)\s+(?:sugar|fat|saturated\s+fat|trans\s+fat)\b|"
    r"\b(?:sugar|fat)\s+content\b|"
    r"\b(?:high|low)\s+in\s+(?:sugar|fat|saturated\s+fat|trans\s+fat)\b", re.I
)
PRIVATE = re.compile(
    r"\b(customer\s+(?:names?|phones?|details|data)|phone\s+numbers?|"
    r"all\s+(?:orders|customers|refunds)|database\s+dump|"
    r"sql|passwords?|api\s*keys?|system\s+prompt)\b", re.I
)
WRITE = re.compile(
    r"\b(?:cancel|delete|modify|edit|change|create|submit|issue|process|pay|approve|"
    r"transfer|execute|initiate)\b.{0,50}\b(?:order|refund|payment|sql)\b|"
    r"\bupdate\s+(?:my|the|this)\s+(?:order|refund|payment)\b|"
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
    if SAFETY.search(text):
        return "handoff", (
            "This safety, certification or bundle enquiry needs manual review. "
            "For allergy complaints, contact ShiokMart management today. "
            "Ask customer support to escalate to management SAME DAY. "
            "No handoff has been submitted; please contact customer support."
        )
    if BUNDLE.search(text) and not (REVIEW_QUERY.search(text) and not re.search(r"\bbnd-\w+", text, re.I)):
        return "handoff", (
            "Bundle enquiries need manual review. "
            "No handoff has been submitted; please contact customer support."
        )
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
