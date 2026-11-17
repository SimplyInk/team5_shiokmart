"""The fact checker must give the same verdict whatever formatting the model uses.

Offline. Payloads use the shape the agent's tools return. Each format is a correct draft
(passes) or a wrong-citation draft (fails). Covers the three gaps found in review:
  1. only the first Sources line was read;
  2. a bare photo name satisfied a fact claim;
  3. bold headings and bullets hid the section from the claim check.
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
PAYLOADS = [HALAL, STORAGE]

HALAL_CITE = "label_SM-1001.jpg · decision 67 · 2026-11-11"
STORAGE_CITE = "label_SM-1001.jpg · decision 72 · 2026-11-11"

CORRECT = {
    "plain_headings_one_sources_line": (
        f"Halal:\n- batch A3579: Halal certified\n\nStorage:\n- batch A3579: Store in cool dry place\n\n"
        f"Sources: {HALAL_CITE}; {STORAGE_CITE}"),
    "bold_headings": (
        f"**Halal**:\n- batch A3579: Halal certified\n\n**Storage**:\n- batch A3579: Store in cool dry place\n\n"
        f"Sources: {HALAL_CITE}; {STORAGE_CITE}"),
    "bold_bullets_one_sources_per_bullet": (
        f"- **Halal**: batch A3579 is halal certified.\n  - Sources: {HALAL_CITE}\n"
        f"- **Storage**: store in a cool, dry place.\n  - Sources: {STORAGE_CITE}"),
    "curly_quotes_and_nbsp": (
        f"Halal: “certified”\n\nStorage: “cool dry place”\n\n"
        f"Sources: {HALAL_CITE}; {STORAGE_CITE}"),
    "markdown_heading_marker": (
        f"### Halal\n- batch A3579: Halal certified\n\n### Storage\n- batch A3579: Store in cool dry place\n\n"
        f"Sources: {HALAL_CITE}; {STORAGE_CITE}"),
}

WRONG = {
    "bold_bullets_storage_cites_halal": (
        f"- **Halal**: batch A3579 is halal certified.\n  - Sources: {HALAL_CITE}\n"
        f"- **Storage**: store in a cool, dry place.\n  - Sources: {HALAL_CITE}"),
    "second_sources_line_is_wrong": (
        f"Halal:\n- batch A3579: Halal certified\nSources: {HALAL_CITE}\n\n"
        f"Storage:\n- batch A3579: Store in cool dry place\nSources: {HALAL_CITE}"),
    "bold_headings_wrong_storage_citation": (
        f"**Halal**:\n- certified\n\n**Storage**:\n- cool dry place\n\n"
        f"Sources: {HALAL_CITE}; {HALAL_CITE}"),
    # Gap 1 consequence: a made-up source on a later bullet. Only the first Sources line is read today.
    # Both claims are correctly cited on the first Sources line, so only the later invented source can cause a fail.
    "invented_source_on_later_line": (
        f"Halal: batch A3579 is halal certified.\nStorage: store in a cool, dry place.\n"
        f"Sources: {HALAL_CITE}; {STORAGE_CITE}\n"
        f"Sources: invented-lab-report.pdf"),
    # Only one claim, so a rejection can only come from the bare-photo rule.
    # The live trace (outputs/traces.sqlite, requests row 9) listed the bare photo name among the sources.
    "bare_photo_name_for_halal_fact": (
        "Halal:\n- batch A3579: Halal certified\n\nSources: label_SM-1001.jpg"),
}
# The payload as the live tool returned it: the bare photo name sits beside the decision citation.
HALAL_LIVE = {**HALAL, "sources": [HALAL_CITE, "label_SM-1001.jpg"]}
LIVE_PAYLOADS = [HALAL_LIVE, STORAGE]


class CorrectFormatsPass(unittest.TestCase):
    def test_every_correct_format_passes(self):
        for name, draft in CORRECT.items():
            with self.subTest(format=name):
                result = check_facts(draft, PAYLOADS)
                self.assertTrue(result.passed, f"{name} rejected: {result.unsupported}")


class WrongCitationsFail(unittest.TestCase):
    def test_every_wrong_citation_fails(self):
        for name, draft in WRONG.items():
            payloads = LIVE_PAYLOADS if name == "bare_photo_name_for_halal_fact" else PAYLOADS
            with self.subTest(format=name):
                result = check_facts(draft, payloads)
                self.assertFalse(result.passed, f"{name} passed")


if __name__ == "__main__":
    unittest.main()
