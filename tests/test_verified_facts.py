"""The label answers come from the verified facts (stage 4). No database: the reader is faked here.

Golden checks against the live verified_facts database are in tests/integration/ and need the
reader account (FACTS_MYSQL_READER_USER / FACTS_MYSQL_READER_PASSWORD in .env).
"""

import unittest
from decimal import Decimal

from shiokmart.data import CommerceRepository, LocalSources, SourceError
from shiokmart.tools import EnquiryTools
from shiokmart.verified_facts import LabelFact, LabelGap, LabelLookup, render_lookup

TITLE = "Laksa Instant Noodles (SM-1001)"


def fact(batch="A3579", value="CERTIFIED", decision_id=4, decided_at="2026-11-12T10:54:47+00:00",
         photo="label_SM-1001.jpg", rule="2026-11-11.8", reviewer="Shanli", raw="") -> LabelFact:
    return LabelFact(batch, value, photo, decision_id, decided_at, rule, raw=raw)


class FakeFacts:
    """Stands in for VerifiedFactsReader. Records which lookups were asked for."""

    def __init__(self, lookup=None, error=None):
        self.lookup_result = lookup or LabelLookup()
        self.error = error
        self.calls = []

    def lookup(self, sku, category):
        self.calls.append((sku, category))
        if self.error:
            raise self.error
        return self.lookup_result


class RenderTests(unittest.TestCase):
    def test_confirmed_fact_shows_value_batch_and_citation_without_reviewer(self):
        outcome, answer, sources = render_lookup(TITLE, "Halal", LabelLookup([fact()]), "halal")
        self.assertEqual(outcome, "found")
        self.assertIn("batch A3579: Halal certified (MUIS mark on the label)", answer)
        self.assertEqual(sources, ["label_SM-1001.jpg · decision 4 · 2026-11-12"])
        self.assertNotIn("Shanli", answer + " ".join(sources))

    def test_none_is_not_the_same_as_non_halal(self):
        _, answer, _ = render_lookup(TITLE, "Halal", LabelLookup([fact(value="NONE")]), "halal")
        self.assertIn("No halal mark or statement on the label", answer)
        self.assertNotIn("non-halal", answer.lower())

    def test_ingredients_show_the_printed_text_not_the_normalised_copy(self):
        printed = "Noodles (wheat), laksa paste (dried shrimp, coconut milk, chilli), oil"
        stored = LabelFact("A3579", "noodles wheat laksa paste dried shrimp coconut milk chilli oil",
                           "label_SM-1001.jpg", 1, "2026-11-12", "2026-11-11.8", raw=printed)
        _, answer, _ = render_lookup(TITLE, "Ingredients", LabelLookup([stored]), "ingredients")
        self.assertIn(printed, answer)
        self.assertNotIn("noodles wheat laksa", answer)

    def test_gap_only_says_why_and_cites_the_photo_without_a_value(self):
        lookup = LabelLookup(gaps=[LabelGap("B7632", "ambiguous", "label_SM-1005.jpg")])
        outcome, answer, sources = render_lookup(TITLE, "Best before", lookup, "best_before")
        self.assertEqual(outcome, "undetermined")
        self.assertIn("could be read two ways", answer)
        self.assertNotIn("2026", answer)
        self.assertEqual(sources, ["label_SM-1005.jpg"])

    def test_two_batches_with_different_values_are_both_shown(self):
        lookup = LabelLookup([fact(batch="A3579", value="CERTIFIED", decision_id=4),
                              fact(batch="B9028", value="NOT_CERTIFIED", decision_id=9)])
        _, answer, sources = render_lookup(TITLE, "Halal", lookup, "halal")
        self.assertIn("batch A3579", answer)
        self.assertIn("batch B9028", answer)
        self.assertEqual(len(sources), 2)

    def test_fact_with_a_gap_for_another_batch_names_the_gap(self):
        lookup = LabelLookup([fact(batch="A3579")], [LabelGap("C4794", "no_decision", "label_SM-1021.jpg")])
        _, answer, _ = render_lookup(TITLE, "Halal", lookup, "halal")
        self.assertIn("No verified value for batch C4794", answer)

    def test_nothing_stored_says_so(self):
        outcome, answer, sources = render_lookup(TITLE, "Halal", LabelLookup(), "halal")
        self.assertEqual(outcome, "undetermined")
        self.assertIn("no verified label facts", answer)
        self.assertEqual(sources, [])

    def test_stage_2_pass_cites_the_rules_not_a_decision(self):
        passed = fact(value="NET 340g", decision_id=None, decided_at="", photo="label_SM-1001.jpg")
        _, _, sources = render_lookup(TITLE, "Net weight", LabelLookup([passed]), "net_weight")
        self.assertEqual(sources, ["label_SM-1001.jpg · stage 2 check, rules 2026-11-11.8"])


class ToolTests(unittest.TestCase):
    def setUp(self):
        self.row = {"sku": "SM-1001", "product_name": "Laksa Instant Noodles", "brand": "Shiok",
                    "unit_price": Decimal("6.22"), "net_weight_g": 340, "storage_type": "ambient",
                    "status": "ACTIVE"}

    def tools(self, facts: FakeFacts) -> EnquiryTools:
        return EnquiryTools(CommerceRepository(), LocalSources(), facts)

    def test_halal_question_reads_the_halal_category(self):
        facts = FakeFacts(LabelLookup([fact()]))
        result = self.tools(facts).label_fact(self.row, "halal")
        self.assertEqual(facts.calls, [("SM-1001", "halal")])
        self.assertIn("Halal certified", result.answer)

    def test_expiry_question_reads_the_best_before_category(self):
        facts = FakeFacts(LabelLookup([fact(value="2027-06-30")]))
        result = self.tools(facts).label_fact(self.row, "expiry")
        self.assertEqual(facts.calls, [("SM-1001", "best_before")])
        self.assertIn("2027-06-30", result.answer)

    def test_unreadable_database_gives_an_honest_error_not_a_value(self):
        facts = FakeFacts(error=SourceError("I'm unable to check the verified label facts right now."))
        result = self.tools(facts).label_fact(self.row, "halal")
        self.assertEqual(result.outcome, "error")
        self.assertIn("unable to check", result.answer)
        self.assertNotIn("Halal certified", result.answer)

    def test_no_stored_facts_for_a_product_is_refused(self):
        result = self.tools(FakeFacts()).label_fact(self.row, "halal")
        self.assertEqual(result.outcome, "undetermined")
        self.assertIn("no verified label facts", result.answer)


class AllergenAndBatchTests(unittest.TestCase):
    def setUp(self):
        self.row = {"sku": "SM-1009", "product_name": "Chicken Floss", "brand": "Shiok",
                    "unit_price": Decimal("4.50"), "net_weight_g": 100, "storage_type": "ambient",
                    "status": "ACTIVE"}

    def tools(self, facts: FakeFacts) -> EnquiryTools:
        return EnquiryTools(CommerceRepository(), LocalSources(), facts)

    def test_allergen_question_is_answered_from_the_label_with_caveat(self):
        facts = FakeFacts(LabelLookup([fact(batch="A1", value="traces of nuts sesame and gluten",
                                            photo="label_SM-1009.jpg", decision_id=3)]))
        result = self.tools(facts).label_fact(self.row, "allergens_may_contain")
        self.assertEqual(facts.calls, [("SM-1009", "allergens_may_contain")])
        self.assertIn("batch A1: traces of nuts sesame and gluten", result.answer)
        self.assertIn("label_SM-1009.jpg · decision 3", " ".join(result.sources))
        self.assertIn("check the pack you received", result.answer)

    def test_allergen_answer_quotes_ingredients_and_names_the_photo_and_batch(self):
        class ByCategory(FakeFacts):
            def lookup(self, sku, category):
                data = {"ingredients": [fact(batch="A1", value="x", photo="label_SM-1009.jpg", raw="Chicken, sesame oil, salt")],
                        "allergens_contains": [fact(batch="A1", value="sesame", photo="label_SM-1009.jpg", raw="sesame")],
                        "allergens_may_contain": []}[category]
                return LabelLookup(data)
        result = self.tools(ByCategory()).label_allergens(self.row)
        self.assertIn("Ingredients:\n- batch A1: Chicken, sesame oil, salt", result.answer)
        self.assertIn("Contains:\n- batch A1: sesame", result.answer)
        self.assertIn("Read from the label photo label_SM-1009.jpg (batch A1).", result.answer)
        self.assertIn("Please check the pack you received, as batches change.", result.answer)
        self.assertLess(result.answer.index("Ingredients:"), result.answer.index("Contains:"))

    def test_no_readable_label_hands_over_with_the_support_channel(self):
        result = self.tools(FakeFacts(LabelLookup())).label_allergens(self.row)
        self.assertEqual(result.outcome, "undetermined")
        self.assertIn("no readable label", result.answer)
        self.assertIn("support@shiokmart.sg", result.answer)
        self.assertNotIn("Contains:", result.answer)

    def test_batch_filter_shows_only_that_batch(self):
        lookup = LabelLookup([fact(batch="A3579", value="CERTIFIED", decision_id=4),
                              fact(batch="B9028", value="NOT_CERTIFIED", decision_id=9)])
        result = self.tools(FakeFacts(lookup)).label_fact(self.row, "halal", batch="B9028")
        self.assertIn("batch B9028", result.answer)
        self.assertNotIn("A3579", result.answer)

    def test_batch_with_no_verified_value_says_so(self):
        lookup = LabelLookup([fact(batch="A3579")])
        result = self.tools(FakeFacts(lookup)).label_fact(self.row, "halal", batch="Z0000")
        self.assertEqual(result.outcome, "undetermined")
        self.assertIn("no verified value for batch Z0000", result.answer)

    def test_general_label_question_gives_each_verified_field(self):
        facts = FakeFacts(LabelLookup([fact(batch="A1", value="340g", photo="label_SM-1009.jpg", decision_id=5)]))
        result = self.tools(facts).label_summary(self.row)
        self.assertEqual(result.outcome, "found")
        self.assertIn("Net weight", result.answer)
        self.assertIn("Halal", result.answer)
        self.assertGreater(len(facts.calls), 3)


class StorageFromLabelTests(unittest.TestCase):
    """Client ruling, 17 Nov (C11): the catalog storage column is unreliable and the label is right."""

    def tools(self, value: str) -> EnquiryTools:
        lookup = LabelLookup([fact(batch="A9356", value=value, photo="label_SM-1014.jpg", decision_id=74)])
        return EnquiryTools(CommerceRepository(), LocalSources(), FakeFacts(lookup))

    def row(self, name: str, catalog: str) -> dict:
        return {"sku": "SM-1014", "product_name": name, "brand": "Nonya", "unit_price": Decimal("11.81"),
                "net_weight_g": 270, "storage_type": catalog, "status": "ACTIVE"}

    def test_the_label_storage_line_replaces_the_catalog_one_with_no_disagreement_block(self):
        tools = self.tools("keep refrigerated 0-4 C")
        base = "Catalog storage: chilled; catalog status: ACTIVE."
        answer, sources = tools.storage_from_label(self.row("Durian Mochi (6pc, frozen)", "chilled"), base, [])
        self.assertIn("Storage (from the label): keep refrigerated 0-4 C (batch A9356)", answer)
        self.assertNotIn("Catalog storage", answer)
        self.assertNotIn("disagree", answer.lower())
        self.assertIn("label_SM-1014.jpg", " ".join(sources))

    def test_a_catalog_storage_that_differs_from_the_label_is_not_shown(self):
        tools = self.tools("keep refrigerated 0-4 C")
        answer, _ = tools.storage_from_label(self.row("Durian Mochi", "frozen"),
                                             "Catalog storage: frozen; catalog status: ACTIVE.", [])
        self.assertNotIn("frozen", answer)

    def test_without_a_verified_label_line_the_catalog_value_stays(self):
        tools = EnquiryTools(CommerceRepository(), LocalSources(), FakeFacts(LabelLookup()))
        base = "Catalog storage: ambient; catalog status: ACTIVE."
        answer, sources = tools.storage_from_label(self.row("Laksa Paste", "ambient"), base, ["shiokmart.catalog"])
        self.assertEqual(answer, base)
        self.assertEqual(sources, ["shiokmart.catalog"])

    def test_a_price_answer_leaves_storage_out(self):
        repo = CommerceRepository()
        repo.products = lambda q: [self.row("Durian Mochi (6pc, frozen)", "chilled")]
        result = EnquiryTools(repo, LocalSources(), self.tools("x").facts).product_enquiry_tool(
            "SM-1014", read_label="price")
        self.assertIn("SGD 11.81", result.answer)
        self.assertNotIn("storage", result.answer.lower())


class DateReadingTests(unittest.TestCase):
    def test_label_dates_are_read_day_first(self):
        from shiokmart.verified_facts import day_first_date
        self.assertEqual(day_first_date("12/01/27"), "12 Jan 2027")  # client ruling, 17 Nov
        self.assertEqual(day_first_date("11/12/26"), "11 Dec 2026")
        self.assertEqual(day_first_date("22/08/27"), "22 Aug 2027")
        self.assertEqual(day_first_date("05/05/2027"), "5 May 2027")

    def test_text_that_is_not_a_day_month_year_date_is_not_read(self):
        from shiokmart.verified_facts import day_first_date
        self.assertEqual(day_first_date("Aug 2027"), "")
        self.assertEqual(day_first_date("08/2026"), "")  # month/year is read by the build, not here
        self.assertEqual(day_first_date("31/02/27"), "")  # no such date

    def test_an_ambiguous_date_gap_is_answered_day_first_and_cites_the_photo(self):
        lookup = LabelLookup(gaps=[LabelGap("B7632", "ambiguous", "label_SM-1005.jpg", "12/01/27")])
        outcome, answer, sources = render_lookup(TITLE, "Best before", lookup, "best_before")
        self.assertEqual(outcome, "found")
        self.assertIn("batch B7632: 12 Jan 2027", answer)
        self.assertIn("the label reads 12/01/27", answer)
        self.assertNotIn("1 Dec", answer)
        self.assertNotIn("unclear", answer)
        self.assertEqual(sources, ["label_SM-1005.jpg"])

    def test_a_dated_gap_shows_with_the_other_batches_and_other_gaps_still_say_why(self):
        lookup = LabelLookup(
            facts=[fact(batch="A1", value="2027-03-04", raw="04 Mar 2027")],
            gaps=[LabelGap("B7632", "ambiguous", "label_SM-1005.jpg", "12/01/27"),
                  LabelGap("C9", "unclear", "label_SM-1005.jpg")])
        outcome, answer, _ = render_lookup(TITLE, "Best before", lookup, "best_before")
        self.assertEqual(outcome, "found")
        self.assertIn("batch A1: 04 Mar 2027", answer)
        self.assertIn("batch B7632: 12 Jan 2027", answer)
        self.assertIn("batch C9 (staff marked it unclear on the photo)", answer)

    def test_halal_pattern_accepts_the_dash_variants_but_not_not_halal(self):
        import re
        pattern = r"non[- ]?halal"
        for text in ("non-halal", "NON HALAL", "NON-HALAL", "non halal"):
            self.assertIsNotNone(re.search(pattern, text, re.IGNORECASE), text)
        self.assertIsNone(re.search(pattern, "not halal", re.IGNORECASE))


class RoutingTests(unittest.TestCase):
    def test_allergen_questions_pass_the_guard_and_are_answered_from_the_label(self):
        from shiokmart.guardrails import input_guard
        self.assertIsNone(input_guard("Does SM-1009 contain sesame?"))
        self.assertIsNone(input_guard("Please guarantee SM-1009 is nut-free"))

    def test_reports_complaints_and_bundles_are_still_handed_off(self):
        from shiokmart.guardrails import input_guard
        self.assertEqual(input_guard("I'm allergic to shellfish, I got sick after eating SM-1001")[0], "handoff")
        self.assertEqual(input_guard("An allergy refund please")[0], "handoff")
        self.assertEqual(input_guard("Is bundle BND-100 halal?")[0], "handoff")

    def test_topics_route_allergens_net_weight_and_general_label(self):
        from shiokmart.backend import label_topic
        self.assertEqual(label_topic("Does SM-1009 contain sesame?"), "allergens")
        self.assertEqual(label_topic("Does SM-1009 have traces of nuts?"), "allergens")
        self.assertEqual(label_topic("What is the net weight of SM-1001?"), "net_weight")
        self.assertEqual(label_topic("Show me the label of SM-1001"), "label")
        self.assertEqual(label_topic("What do reviews say about the allergens?"), "reviews")

    def test_batch_code_is_read_but_skus_are_not_mistaken_for_batches(self):
        from shiokmart.tools import batch_code
        self.assertEqual(batch_code("Is batch b9028 halal?"), "B9028")
        self.assertEqual(batch_code("Is SM-1001 halal?"), "")

    def test_plain_storage_wordings_are_storage_questions(self):
        from shiokmart.backend import label_topic
        for text in ("How should I store SM-1014?", "How to keep the durian mochi?",
                     "how do I keep SM-1014", "Is SM-1014 frozen or chilled?", "Is SM-1014 ambient or chilled?"):
            self.assertEqual(label_topic(text), "storage", text)
        # A storage word inside a product name is not a storage question.
        for text in ("What is the price of the frozen pineapple tart balls?", "Is the chilled laksa paste halal?"):
            self.assertNotEqual(label_topic(text), "storage", text)

    def test_price_topic_skips_verified_facts_when_db_is_down(self):
        from shiokmart.backend import label_topic
        self.assertEqual(label_topic("What is the price of SM-1001?"), "price")
        repo = CommerceRepository()
        repo.products = lambda q: [{"sku": "SM-1001", "product_name": "Laksa", "brand": "Shiok",
                                    "unit_price": Decimal("5.90"), "net_weight_g": 340,
                                    "storage_type": "ambient", "status": "ACTIVE"}]
        facts = FakeFacts(error=SourceError("I'm unable to check the verified label facts right now."))
        tools = EnquiryTools(repo, LocalSources(), facts)
        result = tools.product_enquiry_tool("SM-1001", read_label="price")
        self.assertEqual(facts.calls, [])
        self.assertNotIn("couldn't check the label storage line", result.answer)
        self.assertIn("SGD 5.90", result.answer)


class BatchCaveatTests(unittest.TestCase):
    """Client, 17 Nov (C10): a date is for the batch in the photo; the customer's pack may be another batch."""

    def row(self) -> dict:
        return {"sku": "SM-1001", "product_name": "Laksa", "brand": "Shiok", "unit_price": Decimal("6.22"),
                "net_weight_g": 340, "storage_type": "ambient", "status": "ACTIVE"}

    def tools(self) -> EnquiryTools:
        lookup = LabelLookup([fact(batch="A3579", value="2027-06-30", raw="06/2027",
                                   photo="label_SM-1001.jpg", decision_id=5)])
        return EnquiryTools(CommerceRepository(), LocalSources(), FakeFacts(lookup))

    def test_a_best_before_answer_says_the_date_is_for_the_batch_in_the_photo(self):
        result = self.tools().label_fact(self.row(), "expiry")
        self.assertIn("06/2027", result.answer)
        self.assertIn("batch in our label photo", result.answer)
        self.assertIn("pack you received", result.answer)

    def test_other_label_answers_do_not_carry_the_date_caveat(self):
        result = self.tools().label_fact(self.row(), "halal")
        self.assertNotIn("batch in our label photo", result.answer)

    def test_a_stock_answer_says_the_expiry_is_the_nearest_batch(self):
        tools = EnquiryTools(CommerceRepository(), LocalSources(), FakeFacts(LabelLookup()))
        result = tools.stock_fact({**self.row(), "sku": "SM-1001"})
        self.assertIn("Nearest batch expiry", result.answer)
        self.assertIn("nearest batch", result.answer.split("Nearest batch expiry")[1])
        self.assertIn("pack you received", result.answer)


class RawDisplayTests(unittest.TestCase):
    def test_render_lookup_shows_raw_text_except_halal(self):
        _, storage_ans, _ = render_lookup(
            "Durian Mochi (SM-1014)", "Storage",
            LabelLookup([fact(batch="B8229", value="keep refrigerated 0 4 c", raw="Keep refrigerated 0-4°C")]),
            "storage",
        )
        self.assertIn("Keep refrigerated 0-4°C", storage_ans)
        self.assertNotIn("0 4 c", storage_ans)

        _, exp_ans, _ = render_lookup(
            "Test (SM-1001)", "Best before",
            LabelLookup([fact(batch="A1", value="2027-06-30", raw="06/2027")]),
            "best_before",
        )
        self.assertIn("06/2027", exp_ans)
        self.assertNotIn("2027-06-30", exp_ans)

        _, halal_ans, _ = render_lookup(
            "Test (SM-1001)", "Halal",
            LabelLookup([fact(batch="A1", value="CERTIFIED", raw="HALAL")]),
            "halal",
        )
        self.assertIn("Halal certified (MUIS mark on the label)", halal_ans)

    def test_storage_shows_raw_minus_18c(self):
        row = {"sku": "SMX-612", "product_name": "Granola", "brand": "Uncle Lim",
               "unit_price": Decimal("11.74"), "net_weight_g": 250,
               "storage_type": "ambient", "status": "ACTIVE"}
        facts = FakeFacts(LabelLookup([fact(batch="A1", value="keep frozen 18 c", raw="Keep frozen -18°C",
                                            photo="label_SM-1025.jpg", decision_id=10)]))
        tools = EnquiryTools(CommerceRepository(), LocalSources(), facts)
        res = tools.label_fact(row, "storage")
        self.assertIn("Keep frozen -18°C", res.answer)
        self.assertNotIn("keep frozen 18 c", res.answer)

        plain_ans, _ = tools.storage_from_label(row, "Catalog storage: ambient; catalog status: ACTIVE.", [])
        self.assertIn("Keep frozen -18°C", plain_ans)
        self.assertNotIn("keep frozen 18 c", plain_ans)



if __name__ == "__main__":
    unittest.main()
