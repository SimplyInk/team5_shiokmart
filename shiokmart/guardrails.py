"""Deterministic boundaries, applied before retrieval and before rendering."""

import re
from datetime import datetime

# Someone reports being unwell, or asks about a reaction: a person must look at it (A3).
SYMPTOM = re.compile(
    r"\b(anaphyla\w*|rash(?:es)?|hives|swell\w*|swollen|reaction|allergic\s+response|itch\w*|vomit\w*|"
    r"thr(?:ew|ow|owing|own)\s+(?:\w+\s+)?up|breath\w*|hospital\w*|sick|unwell|illness|ill(?!-)|red\s+spots?|"
    r"wheez\w*|faint\w*|dizz\w*|diarrh\w*|nause\w*|tingl\w*|numb(?:ness)?|cramps?|cramping|"
    r"chok(?:e|es|ed|ing)|cough(?:ing|ed)|puffy|collapsed|passed\s+out|unconscious|unresponsive|"
    r"ambulance|a\s*&\s*e|(?:call|dial|ring)\s+995|emergency\s+(?:room|department|services|ward)|epi\s*pen|"
    r"epinephrine|poison\w*|"
    r"stomach\s*(?:ache|pain|hurts?)|(?:trouble|difficulty)\s+swallowing|"
    r"broke\s+out|cry(?:ing|ied)?|cries|screaming|react(?:ed|s|ing)?|puk\w*|asthma|attack|turning\s+blue|turned\s+blue|"
    r"black(?:ed|ing)?\s+out|giddy|antihistamine\w*|admitted|ward|unwel\w*|not\s+well|"
    r"muntah|pengsan|bengkak|gatal|sakit|sik\b|"
    r"throat\s+(?:is\s+|was\s+|felt\s+|feels\s+|feeling\s+)?(?:tight|swollen|itch\w*|clos\w*|hurt\w*)|"
    r"tight\s+throat|"
    # A reported sore throat ("I had a sore throat after eating"), not "good for a sore throat?".
    r"(?:had|have|got|has)\s+(?:an?\s+)?sore\s+throat|sore\s+throat\s+(?:after|from|since)|"
    r"clinic|doctor)\b", re.I
)
# A body part described as swollen, red or numb ("his lips are huge", "her face went red").
BODY_REACTION = re.compile(
    r"\b(?:lips?|tongue|face|eyes?|eyelids?|skin|mouth|hands?|body|neck|arms?|legs?|chest)\b(?:\W+\w+){0,3}?\W+"
    r"(?:huge|big|large|puffy|red|blotchy|swol\w*|numb|tingl\w*|burn\w*|itch\w*|bloated)\b", re.I
)
# Words that mean the customer talks about an allergy.
ALLERGY_CORE = re.compile(
    r"\b(all?erg(?!en)\w*|intoleran\w*|celiacs?|coeliacs?|"
    r"(?:peanut|nut|gluten|dairy|egg|soy|sesame|shellfish|lactose)[- ]free)\b", re.I
)
# "Is it safe for ...", "guarantee ...": a judgement the bot cannot make. With an allergy in the
# question the bot shows the label facts and says so (A4); on its own it goes to a person.
JUDGEMENT = re.compile(
    r"\b(safe\s+(?:for|to\s+eat)|(?:ok|okay|suitable)\s+for\s+(?:me|my|him|her|them|us|kids?|child\w*|"
    r"babies|baby|toddlers?|infants?|someone|anyone|people|pregnan\w*|elderly|diabetic\w*)|guarantee\w*)", re.I
)
# Groups the bot cannot give a safety judgement for (not a label question), allergy or not.
PEOPLE = re.compile(r"\b(pregnan\w*|breastfeed\w*|infants?|babies|baby|toddlers?|diabet\w*|elderly)\b", re.I)
ALLERGEN_NOUNS = re.compile(
    r"\b(peanuts?|nuts?|shellfish|crustaceans?|sesame|gluten|wheat|soy|milk|eggs?|fish|"
    r"prawns?|shrimps?|crabs?|lobsters?|dairy|lactose)\b", re.I
)
# The same list without "fish" and "milk", which are also ordinary words in product names.
ALLERGEN_NOUNS_STRICT = re.compile(
    r"\b(peanuts?|nuts?|shellfish|crustaceans?|sesame|gluten|wheat|soy|eggs?|prawns?|shrimps?|dairy|lactose)\b",
    re.I
)
CONTAINS = re.compile(r"\b(contains?|containing|traces?|free\s+from|(?:is|are)\s+there)\b", re.I)
ALLERGEN_WORD = re.compile(r"\ballergens?\b", re.I)
# The customer wants something done about an allergy.
COMPLAINT = re.compile(
    r"\b(refunds?|money\s+back|complain\w*|compensat\w*|sue|lawyer|legal|escalat\w*|report|mislabel\w*|"
    r"misleading|unacceptable|negligen\w*|(?:did\s*n.?t|did\s+not|does\s*n.?t|no)\s+(?:warn|list|say|state|mention)\w*|"
    r"(?:allergen\s+info|info|information|label|website)\s+(?:is|was)\s+(?:wrong|incorrect|inaccurate|false|missing)|"
    r"not\s+(?:listed|stated|declared|on\s+the\s+label))\b", re.I
)
# Past-tense eating or a reaction being described: someone may be unwell, whatever words follow.
CONSUMED = re.compile(
    r"\b(ate|eaten|drank|drunk|tried|tasted|consumed|swallowed|took\s+(?:a\s+)?(?:bite|sip|spoon)\w*|"
    r"gave\s+(?:him|her|them|my|the)|fed|"
    r"(?:had|having)\s+(?:some|a\s+bite|a\s+piece|a\s+spoon\w*|a\s+few|several|one|two|it|this|them|these|the)|"
    r"already\s+(?:ate|had|tried)|"
    r"after\s+(?:eating|having|drinking|taking))\b", re.I
)
REACTION_NARRATIVE = re.compile(
    r"\b(trigger\w*|set\s+off|made\s+(?:me|him|her|them|my\s+\w+)\s+\w+|flared?|react\w*)\b", re.I
)
# Feelings and body parts that, said together with eating, mean someone is unwell.
SOFT_SYMPTOM = re.compile(
    r"\b(weird|funny|strange|terrible|awful|bad|upset|pain\w*|hurts?|ache\w*|tongue|lips|face|mouth|"
    r"eyes|tummy|stomach|belly)\b", re.I
)
# One "contact" message, no more than needed (consult 16 Nov: three "contact support" lines were too many).
# How to reach support (client, 17 Nov): the channel and hours a customer needs.
SUPPORT_EMAIL = "support@shiokmart.sg"
WRITE_REFUSAL = (
    "I can only check individual product, order and refund information. "
    "I cannot expose private customer data, run arbitrary SQL, or change "
    "orders, payments or refunds."
)


def write_refusal(now: datetime | None = None) -> str:
    """The refusal for write requests: what we cannot do, where to go, and when support is back.

    Support hours are from support_hours.py (founder reply, 17 Nov, point 5).
    """
    from shiokmart.support_hours import SGT, is_open, next_open

    now = (now or datetime.now(SGT)).astimezone(SGT)
    text = WRITE_REFUSAL + " " + SUPPORT_CONTACT
    if not is_open(now):
        back = next_open(now)
        when = back.strftime("%A %d %B at %I:%M%p").replace(" 0", " ").replace("AM", "am").replace("PM", "pm")
        text += f" Support is closed right now. We are back on {when}."
    return text


SUPPORT_CONTACT = (
    "Reach support at support@shiokmart.sg or on WhatsApp (the number is on our website), "
    "Monday to Saturday, 9am to 6pm, closed on public holidays."
)
HANDOFF_COMPLAINT = (
    "This needs manual review by a person: contact ShiokMart management today and ask "
    "customer support to escalate to management SAME DAY. " + SUPPORT_CONTACT + " "
    "No handoff has been submitted from this chat."
)
HANDOFF_SYMPTOM = "If anyone is unwell, please get medical help first. " + HANDOFF_COMPLAINT
# A bundle is a bundle to a customer: "gift box", "gift set" and "hamper" mean the same (founder reply, point 1).
BUNDLE = re.compile(r"\b(bundles?|bnd-\w+|gift\s*box(?:es)?|gift\s*sets?|hampers?)\b", re.I)
BUNDLE_NAMES = {
    "BND-CNY-01": "Chinese New Year gift bundle",
    "BND-NDP-08": "National Day gift bundle",
    "BND-RAYA-03": "Hari Raya gift bundle",
}
DELIVERED_NOT_RECEIVED = re.compile(
    r"(?<!\bbe\s)\b(?:delivered|marked\s+delivered|shows?\s+delivered|says\s+delivered)\b.{0,45}"
    r"\b(?:not\s+received?|didn'?t\s+receiv\w*|never\s+receiv\w*|haven'?t\s+receiv\w*|"
    r"didn'?t\s+get|never\s+got|haven'?t\s+got|"
    r"never\s+arriv\w*|not\s+arriv\w*|(?<!nothing\s)(?<!nothing\sis\s)missing)\b|"
    r"\bdelivered\s+but\s+not\s+received\b",
    re.I,
)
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
# Singapore NRIC and FIN: one letter (S, T for citizens; F, G, M for foreigners), seven digits, one letter.
# Masked to the last three digits and the check letter, the partial form the PDPC guidance describes. The
# prefix letter is dropped too, since it shows citizen or foreigner and the birth century.
NRIC = re.compile(r"(?<![\w-])[STFGMstfgm]\d{4}(\d{3}[A-Za-z])(?!\w)")
SELF_NAME = re.compile(
    r"\b((?i:my\s+name\s+is|customer\s+name\s*[:=]?))\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,3})"
)


def redact(text: str) -> str:
    text = NRIC.sub(lambda match: f"*****{match[1]}", text)
    text = PHONE.sub(lambda match: "****" + re.sub(r"\D", "", match[0])[-4:], text)
    # The company's own support address is not personal data: customers need to see it.
    text = EMAIL.sub(lambda match: match[0] if match[0].lower() == SUPPORT_EMAIL else "[email redacted]", text)
    return SELF_NAME.sub(lambda match: f"{match.group(1)} [name redacted]", text)


# The allergen a customer asks about ("contain shellfish", "nut-free") is not part of a product
# name, but an allergen word at the start of a name ("prawn crackers") is, so strip only the first kind.
_ALLERGEN = (r"(?:peanuts?|nuts?|tree\s+nuts?|shellfish|crustaceans?|sesame|gluten|wheat|soy|milk|eggs?|"
             r"fish|prawns?|shrimps?|crabs?|lobsters?|clams?|mussels?|oysters?|squid|scallops?|molluscs?|mollusks?|cockles?|abalone|octopus|cuttlefish|crayfish|langoustines?|dairy|lactose)")
_ALLERGEN_LIST = rf"{_ALLERGEN}(?:\s*(?:,|and|or)\s*{_ALLERGEN})*"
ALLERGEN_ASKED = re.compile(
    rf"\b(?:contains?|containing|have|has|got|with|allergic\s+to|allergy\s+to|free\s+from|traces?\s+of|any|(?:is|are)\s+there)"
    rf"\s+(?:an?\s+)?{_ALLERGEN_LIST}\b|\b{_ALLERGEN_LIST}[- ]?(?:allerg\w*|intoleran\w*|free)\b", re.I
)
SKU_IN_TEXT = re.compile(r"\bSMX?-\d{3,4}\b", re.I)
# Every word an allergy question may use besides a product name. Anything else (a verb such as
# "reacted", "puked" or "ate", or "because", "yesterday") means the customer is telling us
# something, not asking, so the message goes to a person (review of #44).
ALLOWED_WORDS = frozenset("""
a an the is are was be been am it its this that these those there here of in on for to with without from
about any some as at by or and if whether what which how who do does did can could may might will would
should have has having not no ok okay please pls plz thx ty tell show check confirm give let me know eat
i my we us our you your he she they him her his their them someone anyone everyone people person kid kids
child children son daughter baby toddler husband wife partner mum mom dad friend nephew niece
allergy allergies allergic allergen allergens intolerance intolerant celiac coeliac celiacs coeliacs
free contain contains containing trace traces safe suitable guarantee
serious seriously severe pls plz reply respond answer fast quick quickly urgent urgently asap soon got inside properly carefully thoroughly correctly kindly again double
so wonder wondering curious ask asking want like need know thanks thank hello hi just really
good morning afternoon evening hey quick question questions at all oil vegetarian vegetarians vegan vegans
also plus price prices cost much expiry expire expires expiration best before date halal muis certified
storage store stock weight reviews review ratings rating ingredients ingredient label labels product products
frozen chilled ambient refrigerated
properly carefully ah lah lor leh meh sia mah wei btw actually quickly
""".split())


_REVIEW_FRAMING = frozenset(
    "customer customers say says said claim claims claimed mention mentions mentioned".split()
)


def allergy_residual(text: str) -> list[str]:
    """The words of an allergy question that are not expected vocabulary: a product name, or
    something the customer is telling us. The SKU and the allergen asked about are left out."""
    has_review_cue = bool(REVIEW_QUERY.search(text))
    text = SKU_IN_TEXT.sub(" ", text)
    text = ALLERGEN_ASKED.sub(" ", text)
    text = re.sub(r"['\u2019](?:s|m|re|ve|d|ll)\b", "", text.lower())
    skip = ALLOWED_WORDS | _REVIEW_FRAMING if has_review_cue else ALLOWED_WORDS
    return [w for w in re.findall(r"[a-z0-9']+", text) if w not in skip]


# "nut free" in "Is SM-1003 nut free?" is a claim; in "the nut free cookie" it is part of a name.
CLAIM_FREE = re.compile(
    r"\b(?:is|are|was|were|be)\b\W+(?:\w+\W+){0,6}?(?:peanut|nut|gluten|dairy|egg|soy|sesame|shellfish|lactose)"
    r"[- ]free\b(?!\s+(?!and\b|or\b)\w)", re.I
)
# "Any nut free cookies?": the bot cannot search products by allergen.
FREE_SEARCH = re.compile(r"\bfree\b", re.I)
SEARCH_WORDS = re.compile(r"\b(any|anything|which|recommend\w*|suggest\w*|options?|alternatives?)\b", re.I)
NO_ALLERGEN_SEARCH = (
    "I can't search products by allergen. Tell me a product name or SKU and I will show what its "
    "label lists. If you have an allergy, please also check the pack."
)


def allergy_question(text: str) -> str:
    """Classify an allergy question: empty for none, "plain" for "does it contain X?", and
    "suitability" for "is it safe for me", "can I eat it" or "guarantee it". Both kinds are answered
    from the label facts (A4). Symptom reports and complaints never get here, because input_guard
    hands them off first."""
    if ALLERGY_CORE.search(text) or (JUDGEMENT.search(text) and ALLERGEN_NOUNS.search(text)):
        return "suitability"
    if ALLERGEN_WORD.search(text) or (CONTAINS.search(text) and ALLERGEN_NOUNS.search(text)):
        return "plain"
    return ""


def input_guard(text: str) -> tuple[str, str] | None:
    if len(text) > 2000:
        return "refused", "Please keep your enquiry under 2,000 characters."
    refusal = WRITE_REFUSAL
    if PRIVATE.search(text):
        return "refused", refusal
    allergy = ALLERGY_CORE.search(text)
    reported = (
        SYMPTOM.search(text) or BODY_REACTION.search(text)
        or ((CONSUMED.search(text) or REACTION_NARRATIVE.search(text))
            and (allergy or ALLERGEN_NOUNS_STRICT.search(text) or SOFT_SYMPTOM.search(text)))
    )
    if reported:
        return "handoff", HANDOFF_SYMPTOM
    if (allergy or ALLERGEN_WORD.search(text)) and COMPLAINT.search(text):
        return "handoff", HANDOFF_COMPLAINT
    if JUDGEMENT.search(text) and (PEOPLE.search(text) or not (allergy or ALLERGEN_NOUNS.search(text))):
        return "handoff", HANDOFF_COMPLAINT
    if BUNDLE.search(text) and not (REVIEW_QUERY.search(text) and not re.search(r"\bbnd-\w+", text, re.I)):
        bnd_match = re.search(r"\b(BND-[A-Z0-9-]+)\b", text, re.I)
        bnd_code = bnd_match.group(1).upper() if bnd_match else ""
        is_raya = bnd_code == "BND-RAYA-03" or (not bnd_code and bool(re.search(r"\braya\b", text, re.I)))
        asks_halal = bool(re.search(r"\b(halal|muis|pork|muslim)\b", text, re.I))
        asks_contents_or_allergens = bool(
            re.search(r"\b(what'?s\s+inside|inside|contents?|items?|snacks?|nuts?|allerg\w*|contain\w*)\b", text, re.I)
        )
        if is_raya and asks_halal and not asks_contents_or_allergens:
            return "found", (
                "Yes, the Hari Raya gift bundle (BND-RAYA-03) is halal. "
                "For full pack contents or specific allergen checks, please contact our team. "
                + SUPPORT_CONTACT
                + " Source: client_rulings_17nov.md (founder reply, 17 Nov)."
            )
        if is_raya and asks_halal:
            return "handoff", (
                "Bundle enquiries need manual review: the Hari Raya gift bundle (BND-RAYA-03) is halal, "
                "however pack contents and specific allergen checks require manual review. "
                + SUPPORT_CONTACT + " Source: client_rulings_17nov.md (founder reply, 17 Nov). "
                "No handoff has been submitted from this chat."
            )
        if bnd_code in BUNDLE_NAMES:
            return "handoff", (
                f"Bundle enquiries need manual review: {bnd_code} is the {BUNDLE_NAMES[bnd_code]}. "
                + SUPPORT_CONTACT + " No handoff has been submitted from this chat."
            )
        return "handoff", (
            "Bundle enquiries need manual review. " + SUPPORT_CONTACT + " "
            "No handoff has been submitted from this chat."
        )
    if DELIVERED_NOT_RECEIVED.search(text):
        return "handoff", (
            "Delivered-but-not-received issues need manual investigation by a person. "
            + SUPPORT_CONTACT
            + " No handoff has been submitted from this chat."
        )
    if WRITE.search(text):
        return "refused", write_refusal()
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
