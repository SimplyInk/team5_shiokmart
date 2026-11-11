"""Word checks for allergen and ingredient text (stage 2, added 11 Nov 2026).

Flags only. A word the vocabulary does not know is reported; nothing is corrected, and no value is
decided here. Two vocabularies:
  - ALLERGEN_TERMS: closed. Allergen names as printed on labels (common allergen terms from the Wikipedia
    'List of allergens', checked against our labels). An allergen word not in it is a flag.
  - ingredient vocabulary: open. FOOD_SEED plus the words of the model's ingredient and product-name values
    in the store (build_vocab). Words the model read are cleaner than raw OCR, so they seed it.

A flagged word is either a PROBABLE MISREAD (close in spelling to a known word, e.g. 'sesarne' near
'sesame') or UNRECOGNISED (no known word close to it). Spelling distance is used only to describe a
flag, never to decide a value.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from pathlib import Path

# Where each vocabulary list comes from. Cite these in any report that uses the flags.
SOURCES = {
    "ALLERGEN_TERMS": {
        "title": "Allergen taxonomy: scripts/stage2/taxonomy/allergens.yaml (per-category sources are in the file)",
        "url": "https://en.wikipedia.org/wiki/List_of_allergens (other_common); EU Regulation 1169/2011 Annex II (categories, to check)",
        "retrieved": "2026-11-11",
        "use": "closed, controlled list of allergen words for the allergen check, with categories (seafood covers fish, "
               "crustaceans, molluscs). Not the labelling authority until the EU and Singapore texts are checked",
    },
    "WARREN_NASH_SEED": {
        "title": "A-Z list of ingredients (Warren Nash, UK recipe site)",
        "url": "https://www.warrennash.co.uk/recipesbyatozlistofingredients",
        "retrieved": "2026-11-11",
        "use": "generic food words for the ingredient check; brands and junk entries removed",
    },
    "FOOD_SEED": {
        "title": "Team seed of food and label words",
        "url": "",
        "retrieved": "2026-11-11",
        "use": "Singapore product words (pandan, gula melaka) and label words, written by the team",
    },
}
# Read but not yet used in the vocabulary (pending a decision):
SOURCES_PENDING = {
    "SFA Food Ingredients' Record of Views (as at 9 Sep 2025)":
        "https://www.sfa.gov.sg/docs/default-source/regulatory-standards-frameworks-and-guidelines/sfa-food-ingredients-record-of-views4fb7b957-503a-401d-be2b-cb938c83a0e4.pdf",
    "SFA Food Additives Permitted under the Singapore Food Regulations (as at 31 May 2024)":
        "https://www.sfa.gov.sg/docs/default-source/tools-and-resources/list-of-food-additives-permitted-under-food-regulations673e4fa37bb7440d9c23905a343796fe.pdf",
}

TAXONOMY_FILE = Path(__file__).resolve().parent / "taxonomy" / "allergens.yaml"


def _norm_term(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def load_taxonomy(path: Path = TAXONOMY_FILE) -> dict:
    """The allergen taxonomy: {category: {'terms': set, 'children': [...], 'source': str}}.

    Raises if a category has no source, because every entry must cite where it came from."""
    import yaml
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    cats = {}
    for name, body in (data.get("categories") or {}).items():
        if not body or not body.get("source"):
            raise ValueError(f"taxonomy category {name!r} has no source")
        cats[name] = {"terms": {_norm_term(t) for t in body.get("terms") or []},
                      "children": list(body.get("children") or []),
                      "source": body["source"]}
    for name, body in cats.items():
        for child in body["children"]:
            if child not in cats:
                raise ValueError(f"taxonomy category {name!r} lists unknown child {child!r}")
    return cats


def expand(category: str, cats: dict | None = None, _seen: tuple = ()) -> set[str]:
    """Every term under a category, including the terms of its children (for example seafood -> fish).
    Refuses a cycle (a category that is its own ancestor)."""
    cats = cats if cats is not None else ALLERGEN_TAXONOMY
    if category in _seen:
        raise ValueError(f"taxonomy cycle: {' -> '.join(_seen + (category,))}")
    out = set(cats[category]["terms"])
    for child in cats[category]["children"]:
        out |= expand(child, cats, _seen + (category,))
    return out


ALLERGEN_TAXONOMY = load_taxonomy()
ALLERGEN_TERMS = frozenset(t for name in ALLERGEN_TAXONOMY for t in expand(name) | {_norm_term(name)})
# Which top-level category each term belongs to, for flag text.
# The most specific category that lists the term itself: 'salmon' -> 'fish' (not 'seafood'), 'seafood' -> 'seafood'.
ALLERGEN_CATEGORY = {}
for _name, _body in ALLERGEN_TAXONOMY.items():
    for _t in _body["terms"]:
        ALLERGEN_CATEGORY.setdefault(_t, _name)
for _name in ALLERGEN_TAXONOMY:
    for _child in ALLERGEN_TAXONOMY[_name]["children"]:
        for _t in ALLERGEN_TAXONOMY[_child]["terms"]:
            ALLERGEN_CATEGORY.setdefault(_t, _child)

# Common ingredient and label words for food products. A seed, not a complete list.
FOOD_SEED = frozenset({
    "flour", "sugar", "salt", "water", "oil", "palm", "coconut", "powder", "butter", "cream", "condensed",
    "glucose", "starch", "pandan", "gula", "melaka", "bits", "chilli", "chili", "ginger", "onion", "sauce",
    "vinegar", "spice", "spices", "flavour", "flavouring", "flavor", "colouring", "color", "emulsifier",
    "preservative", "acidity", "regulator", "antioxidant", "extract", "fat", "lecithin", "yeast", "cocoa",
    "malt", "tea", "instant", "non", "dairy", "creamer", "syrup", "honey", "vanilla", "cheese", "yogurt",
    "fish", "sea", "shallot", "shallots", "lemongrass", "turmeric", "cumin", "coriander", "cinnamon",
    "pepper", "soy", "sesame", "seaweed", "rice", "noodle", "noodles", "dried", "fresh", "seasoning",
    "chicken", "beef", "pork", "prawn", "egg", "milk", "wheat", "gluten", "peanut", "nut", "almond",
    "contains", "contain", "traces", "may", "and", "or", "of", "with", "from", "the", "a", "in", "to",
    "none", "per", "g", "ml", "kg", "mg", "pcs", "as", "no", "added", "natural", "artificial",
})

# Generic food words from the Warren Nash A-Z ingredient index (UK recipe site, 11 Nov 2026). Brands
# (Oxo, Warburtons, Ritz, Nutella, Oreo, Guinness, Tuc, Smarties, Rice Krispies, Baileys, Oxo), junk
# entries (n/a, undefined) and sweets were left out. Used for flags only.
WARREN_NASH_SEED = frozenset({
    "allspice", "almond", "amaretto", "anchovy", "apple", "asafoetida", "aubergine", "avocado", "baby", "corn",
    "bacon", "baguette", "baked", "beans", "baking", "powder", "balsamic", "glaze", "vinegar", "banana", "basil",
    "bay", "leaf", "bbq", "seasoning", "beansprout", "beef", "beetroot", "bicarbonate", "soda", "biscuit",
    "black", "olive", "pudding", "blueberries", "bouquet", "garni", "brandy", "bread", "flour", "breadcrumbs",
    "broccoli", "brown", "sugar", "brussel", "sprout", "butter", "buttermilk", "butternut", "squash", "cabbage",
    "cajun", "spice", "cannellini", "capers", "caramel", "cardamom", "pod", "carrot", "cashew", "caster",
    "cauliflower", "cavolo", "nero", "cheese", "cherries", "cherry", "tomato", "chia", "seed", "chicken",
    "drumstick", "thigh", "chickpeas", "chilli", "flake", "chipotle", "paste", "chives", "chocolate", "chips",
    "chorizo", "cider", "cinnamon", "cloves", "cocoa", "coconut", "cream", "water", "cod", "coffee", "condensed",
    "milk", "coriander", "corn", "cornflour", "cous", "cranberries", "cranberry", "juice", "sauce", "date",
    "demerara", "desiccated", "dried", "digestive", "dijon", "mustard", "egg", "white", "yolk", "eggplant",
    "espresso", "fennel", "fenugreek", "feta", "fish", "flour", "food", "colouring", "french", "stick", "gammon",
    "garam", "masala", "garlic", "gelatine", "gin", "ginger", "goats", "cheese", "golden", "syrup", "goose", "fat",
    "granola", "grape", "greek", "yogurt", "green", "guacamole", "ham", "hazelnuts", "hollandaise", "honey",
    "horseradish", "hot", "chocolate", "powder", "hundreds", "thousands", "ice", "cubes", "icing", "sugar",
    "jalapeno", "pepper", "jam", "kale", "kidney", "lamb", "leek", "lemon", "curd", "lentils", "lettuce", "lime",
    "lobster", "tail", "macaroni", "mackerel", "mangetout", "mango", "maple", "marjoram", "marshmallow",
    "mascarpone", "mayonnaise", "meatballs", "melon", "meringue", "minced", "meat", "turkey", "mincemeat", "mint",
    "bean", "mixed", "italian", "herbs", "mixed", "spice", "mozzarella", "muffin", "muscovado", "mushroom", "soup",
    "mussels", "nectarine", "noodle", "nutmeg", "nuts", "oats", "oil", "olive", "onion", "orange", "zest",
    "oregano", "oyster", "pancetta", "paprika", "parma", "ham", "parmesan", "parsley", "parsnip", "passata",
    "pasta", "pastry", "peach", "peanut", "pear", "peas", "pecan", "peppercorn", "pesto", "pine", "nut",
    "pineapple", "pistachio", "pizza", "base", "plain", "plum", "pomegranate", "seed", "pork", "porridge",
    "potato", "prawns", "prosecco", "protein", "pumpkin", "puree", "quark", "raisins", "raspberries", "red",
    "onion", "snapper", "wine", "redcurrants", "refried", "ribs", "rice", "noodle", "ricotta", "risotto",
    "rocket", "rosemary", "rum", "saffron", "sage", "salad", "salmon", "salsa", "salt", "sausage", "semolina",
    "sesame", "shallot", "shortcrust", "sour", "cream", "soy", "spaghetti", "spinach", "sparkling", "sponge",
    "fingers", "spring", "sprinkles", "star", "anise", "stilton", "stock", "strawberry", "stuffing", "suet",
    "snap", "sultanas", "summer", "fruit", "sun", "dried", "tomato", "sundried", "sunflower", "swede",
    "sweet", "potato", "sweetcorn", "tagliatelle", "tarragon", "tartar", "tea", "thyme", "toast", "tortilla",
    "chips", "wrap", "treacle", "turmeric", "vanilla", "essence", "extract", "pod", "vegetable", "vodka",
    "walnut", "watercress", "whisky", "chocolate", "worcester", "worcestershire", "yeast", "zucchini",
    "wholemeal", "self", "raising", "shallots", "lemongrass", "dried", "cumin", "kiwi", "tomato",
})

_STOP = frozenset({"and", "or", "of", "with", "from", "the", "a", "an", "in", "to", "is", "are", "by",
                   "contains", "contain", "traces", "may", "none", "as", "for", "on"})
_CLOSE = 0.7  # spelling similarity that makes a word a probable misread of a known one


def _words(text: str | None) -> list[str]:
    """Lower-case word tokens, without numbers, units and stop words."""
    out = []
    for t in re.findall(r"[a-z]+", (text or "").lower().replace("—", " ")):
        if len(t) < 2 or t in _STOP or t in ("g", "ml", "kg", "mg", "pcs"):
            continue
        out.append(t)
    return out


# Common OCR confusions (a letter pair read for one letter, or the reverse). A word that matches a known
# word after one swap is a probable misread with a named cause. Flags only (added 11 Nov 2026).
OCR_CONFUSIONS = (("rn", "m"), ("cl", "d"), ("vv", "w"), ("ii", "n"), ("li", "h"), ("0", "o"), ("1", "l"),
                  ("gg", "99"), ("9", "g"), ("5", "s"), ("8", "b"))


def _confusion(word: str, vocab) -> tuple[str, str] | None:
    """(known word, cause) when one OCR confusion turns word into a known word, else None."""
    known = set(vocab)
    for a, b in OCR_CONFUSIONS:
        for src, dst in ((a, b), (b, a)):
            if src in word:
                candidate = word.replace(src, dst)
                if candidate in known:
                    return candidate, f"{src} read for {dst}"
    return None


def _closest(word: str, vocab) -> tuple[str, float]:
    best, score = "", 0.0
    for known in vocab:
        r = SequenceMatcher(None, word, known).ratio()
        if r > score:
            best, score = known, r
    return best, score


# Halal words share a line with the allergen list on some labels ('CONTAINS: NONE  NON HALAL'); they are
# another field's words, so the allergen check ignores them.
HALAL_WORDS = frozenset({"non", "halal", "certified", "muis", "mui", "not"})


def _numbers(text: str | None) -> list[str]:
    """Bare numbers in a word list (2 or more digits). Ingredient and allergen lists have none, so one is
    a probable misread: OCR reads letters as digits ('gg' as '99', 'g' as '9') (added 11 Nov 2026)."""
    return re.findall(r"(?<![A-Za-z0-9])\d{2,}(?![A-Za-z0-9])", text or "")


def check_words(text: str | None, vocab, ignore=frozenset()) -> list[str]:
    """Flags for the words in text that the vocabulary does not know. Each flag names the word."""
    flags = []
    known = set(vocab) | set(ignore)
    for n in _numbers(text):
        flags.append(f"probable misread: {n} (a number in a word list; OCR often reads letters as digits)")
    for w in _words(text):
        if w in known:
            continue
        cause = _confusion(w, vocab)
        if cause:
            flags.append(f"probable misread: {w} (reads as {cause[0]}: OCR {cause[1]})")
            continue
        near, score = _closest(w, vocab)
        if len(w) >= 4 and score >= _CLOSE:
            flags.append(f"probable misread: {w} (close to {near})")
        else:
            flags.append(f"unrecognised word: {w}")
    return list(dict.fromkeys(flags))


def _base() -> set[str]:
    """Every word we know: the food seed, the generic food index, and each word of the allergen terms
    (so 'tree nut' knows 'tree')."""
    words = set(FOOD_SEED) | set(WARREN_NASH_SEED)
    for term in ALLERGEN_TERMS:
        words.update(_words(term))
    return words


BASE_VOCAB = frozenset(_base())


def build_vocab(extra_texts) -> frozenset:
    """BASE_VOCAB plus the words of the given model values (ingredients, product names)."""
    words = set(BASE_VOCAB)
    for t in extra_texts:
        words.update(_words(t))
    return frozenset(words)
