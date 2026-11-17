"""Step 3: the agent's fact checker must reject a claim cited to the wrong fact.

Offline. Uses the payload shape the agent's tools return (answer, sources, sku, outcome).
A halal claim cited to a storage fact is a wrong citation, even when the same SKU also has a
real halal fact in this turn's results.
"""

import unittest

from shiokmart.fact_checker import check_facts

HALAL_FACT = {
    "tool": "get_label_fact", "sku": "SM-1001", "outcome": "found",
    "answer": "Shiok Snacks Laksa (SM-1001)\nHalal:\n- batch A3579: Halal certified (MUIS mark on the label)",
    "sources": ["label_SM-1001.jpg · decision 67 · 2026-11-11"],
}
STORAGE_FACT = {
    "tool": "get_label_fact", "sku": "SM-1001", "outcome": "found",
    "answer": "Shiok Snacks Laksa (SM-1001)\nStorage:\n- batch A3579: Store in cool dry place",
    "sources": ["label_SM-1001.jpg · decision 72 · 2026-11-11"],
}


class WrongCitation(unittest.TestCase):
    def test_halal_claim_cited_to_storage_fact_is_rejected(self):
        draft = ("Shiok Snacks Laksa (SM-1001) is halal certified.\n\n"
                 "Sources: label_SM-1001.jpg · decision 72 · 2026-11-11")
        result = check_facts(draft, [HALAL_FACT, STORAGE_FACT])
        self.assertFalse(result.passed, f"halal claim cited to a storage fact passed: {result.unsupported}")

    def test_halal_claim_with_its_own_citation_passes(self):
        draft = ("Shiok Snacks Laksa (SM-1001) is halal certified.\n\n"
                 "Sources: label_SM-1001.jpg · decision 67 · 2026-11-11")
        result = check_facts(draft, [HALAL_FACT, STORAGE_FACT])
        self.assertTrue(result.passed, f"correct halal citation was rejected: {result.unsupported}")

    def test_storage_claim_cited_to_halal_fact_is_rejected(self):
        draft = ("Store SM-1001 in a cool dry place.\n\n"
                 "Sources: label_SM-1001.jpg · decision 67 · 2026-11-11")
        result = check_facts(draft, [HALAL_FACT, STORAGE_FACT])
        self.assertFalse(result.passed, f"storage claim cited to a halal fact passed: {result.unsupported}")


if __name__ == "__main__":
    unittest.main()
