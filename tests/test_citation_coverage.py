"""Step 2 of grounded citations: every stored label fact is cited, by its own row, when the tools answer.

Live check against the verified facts database (needs the MySQL container up). It walks every row
in the ``fact`` table and asks the label tool for that row's SKU, topic and batch. The citation the
tool returns must be the citation built from that row. Nothing here hard-codes a decision ID: the
expected citation is rebuilt from the row itself, so it still holds after the review store is
rebuilt. The rule version is checked the same way (it appears in the citation when a row has no decision).

Run: python -m unittest tests.test_citation_coverage -v
"""

import unittest
from collections import Counter

import pymysql

from shiokmart.config import settings
from shiokmart.data import CommerceRepository, LocalSources, SourceError
from shiokmart.tools import LABEL_CATEGORY, EnquiryTools
from shiokmart.verified_facts import VerifiedFactsReader

# Fact categories the label tool answers, mapped back to the topic name the tool takes.
CATEGORY_TO_TOPIC = {category: topic for topic, category in LABEL_CATEGORY.items()}
# Categories stored in the fact table but not answered by any label topic yet. Listed on purpose:
# if a new category appears, this test fails until someone decides how it is cited.
UNANSWERED_CATEGORIES = {"product_name"}


def expected_citation(photo_file: str, decision_id, decided_at: str, rule_version: str) -> str:
    """Same format as shiokmart/verified_facts.py _citation(): decision rows and stage 2 rows differ."""
    if decision_id is None:
        return f"{photo_file} · stage 2 check, rules {rule_version}"
    return f"{photo_file} · decision {decision_id} · {decided_at[:10]}"


def load_fact_rows() -> list[tuple]:
    with pymysql.connect(
        host=settings.mysql_host, port=settings.mysql_port, user=settings.facts_reader_user,
        password=settings.facts_reader_password, database=settings.facts_database, charset="utf8mb4",
    ) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT sku, category, batch, photo_file, decision_id, decided_at, rule_version "
            "FROM fact ORDER BY sku, category, batch"
        )
        return list(cur.fetchall())


class CitationCoverage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.rows = load_fact_rows()
        except pymysql.MySQLError as exc:
            # Fail loudly, like the golden tests: a skip looks like a pass.
            raise RuntimeError(f"verified facts database not reachable: {exc}") from exc
        cls.tools = EnquiryTools(CommerceRepository(), LocalSources(), VerifiedFactsReader())
        cls.repo = CommerceRepository()

    def test_database_has_facts_to_check(self):
        # Guard against a vacuous pass: an empty table would check nothing.
        self.assertGreater(len(self.rows), 0)

    def test_every_fact_category_is_answered_or_listed_as_unanswered(self):
        categories = {row[1] for row in self.rows}
        unknown = categories - set(CATEGORY_TO_TOPIC) - UNANSWERED_CATEGORIES
        self.assertEqual(unknown, set(), "new fact categories need a citation decision")

    def test_each_fact_is_cited_by_its_own_row(self):
        checked = Counter()
        failures = []
        for sku, category, batch, photo, decision_id, decided_at, rule_version in self.rows:
            if category not in CATEGORY_TO_TOPIC:
                checked["unanswered"] += 1
                continue
            products = [p for p in self.repo.products(sku) if p.get("sku") == sku]
            if not products:
                failures.append(f"{sku} {category} {batch}: SKU not in catalog")
                continue
            topic = CATEGORY_TO_TOPIC[category]
            try:
                result = self.tools.label_fact(products[0], topic, batch)
            except SourceError as exc:
                failures.append(f"{sku} {category} {batch}: {exc}")
                continue
            want = expected_citation(photo, decision_id, decided_at, rule_version)
            if result.outcome != "found" or want not in result.sources:
                failures.append(f"{sku} {category} {batch}: want {want!r}, got outcome "
                                f"{result.outcome!r} sources {result.sources!r}")
            else:
                checked["cited"] += 1
        self.assertEqual(failures, [], f"{len(failures)} fact(s) not cited by their own row")
        self.assertGreater(checked["cited"], 0)



if __name__ == "__main__":
    unittest.main()
