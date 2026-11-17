"""Option A: each label claim must cite a source from its own section (shiokmart/fact_checker.py).

Offline. Payloads use the shape the agent's tools return. Section headings match tools.py LABEL_FACTS.
"""

import unittest

from shiokmart.fact_checker import check_facts

HALAL = {
    "tool": "get_label_fact", "sku": "SM-1001", "outcome": "found",
    "answer": "Shiok Snacks Laksa (SM-1001)\nHalal:\n- batch A3579: Halal certified (MUIS mark on the label)",
    "sources": ["label_SM-1001.jpg · decision 67 · 2026-11-11"],
}
STORAGE = {
    "tool": "get_label_fact", "sku": "SM-1001", "outcome": "found",
    "answer": "Shiok Snacks Laksa (SM-1001)\nStorage:\n- batch A3579: Store in cool dry place",
    "sources": ["label_SM-1001.jpg · decision 72 · 2026-11-11"],
}
ALLERGENS = {
    "tool": "get_label_fact", "sku": "SM-1001", "outcome": "found",
    "answer": ("Shiok Snacks Laksa (SM-1001)\nContains:\n- batch A3579: gluten crustacean\n"
               "May contain:\n- batch A3579: traces of nuts sesame and gluten\n"
               "Allergen details come from the label photo."),
    "sources": ["label_SM-1001.jpg · decision 68 · 2026-11-11", "label_SM-1001.jpg · decision 69 · 2026-11-11"],
}
CATALOG = {
    "tool": "product_enquiry", "sku": "SM-1001", "outcome": "found",
    "answer": "Shiok Snacks Laksa (SM-1001)\nStorage type: ambient, from the catalog",
    "sources": ["shiokmart.catalog"],
}


class ClaimCitations(unittest.TestCase):
    def test_storage_claim_with_its_own_citation_passes(self):
        draft = "Store SM-1001 in a cool dry place.\n\nSources: label_SM-1001.jpg · decision 72 · 2026-11-11"
        self.assertTrue(check_facts(draft, [HALAL, STORAGE]).passed)

    def test_halal_and_storage_each_cited_passes(self):
        draft = ("Halal: certified (SM-1001).\nStorage: store in a cool dry place.\n\n"
                 "Sources: label_SM-1001.jpg · decision 67 · 2026-11-11; "
                 "label_SM-1001.jpg · decision 72 · 2026-11-11")
        self.assertTrue(check_facts(draft, [HALAL, STORAGE]).passed)

    def test_allergen_claim_cited_to_halal_fact_is_rejected(self):
        draft = "SM-1001 may contain sesame.\n\nSources: label_SM-1001.jpg · decision 67 · 2026-11-11"
        result = check_facts(draft, [HALAL, ALLERGENS])
        self.assertFalse(result.passed)
        self.assertIn("allergens claim not cited to a source for allergens", result.unsupported)

    def test_allergen_claim_with_allergen_citation_passes(self):
        draft = ("Sesame is listed under may contain (SM-1001). Check the pack.\n\n"
                 "Sources: label_SM-1001.jpg · decision 69 · 2026-11-11")
        self.assertTrue(check_facts(draft, [HALAL, ALLERGENS]).passed)

    def test_storage_claim_from_catalog_only_is_not_blocked(self):
        # No label section this turn, so the label-citation rule does not apply; the catalog source still does.
        draft = "SM-1001 is stored at ambient temperature.\n\nSources: shiokmart.catalog"
        self.assertTrue(check_facts(draft, [CATALOG]).passed)

    def test_storage_claim_cited_to_catalog_when_label_storage_exists_is_rejected(self):
        draft = "Store SM-1001 at room temperature.\n\nSources: shiokmart.catalog"
        result = check_facts(draft, [HALAL, STORAGE, CATALOG])
        self.assertFalse(result.passed)
        self.assertIn("storage claim not cited to a source for storage", result.unsupported)


if __name__ == "__main__":
    unittest.main()
