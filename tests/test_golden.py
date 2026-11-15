"""Golden cases: real MySQL + real verified labels. Follows .env: set
ENABLE_LLM_ROUTING=false to keep the model (and API spend) out of the run.

Run: python -m unittest tests.test_golden -v   (needs the MySQL container up)
Add a case by adding a row to tests/golden_cases.json with the next free id (T024...).
"""

import json
import re
import sqlite3
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from langgraph.checkpoint.sqlite import SqliteSaver

from shiokmart.backend import build_chatbot, safe_message
from shiokmart.data import SourceError
from shiokmart.verified_facts import VerifiedFactsReader

CASES = json.loads((Path(__file__).parent / "golden_cases.json").read_text(encoding="utf-8"))


def require_label_file(path: Path) -> None:
    """Fail, never skip, when the verified-label file is missing: a skip looks like a pass."""
    if not Path(path).exists():
        raise FileNotFoundError(
            f"Golden cases need the verified labels file {path}, but it is missing. "
            "It is git-ignored, so copy it from a teammate."
        )


class GoldenPreconditions(unittest.TestCase):
    def test_missing_label_file_fails_loudly_and_names_the_file(self):
        """Regression: a missing label file was skipped, and a skip looks like a pass."""
        with self.assertRaises(FileNotFoundError) as caught:
            require_label_file(Path("outputs/not_there_label_checked.json"))
        self.assertIn("not_there_label_checked.json", str(caught.exception))
        self.assertNotIsInstance(caught.exception, unittest.SkipTest)


class GoldenCases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            VerifiedFactsReader().lookup("SM-1001", "halal")  # the label facts come from MySQL
        except SourceError as exc:
            # Fail loudly, like the label-file check: a skip looks like a pass.
            raise RuntimeError(f"verified facts database not reachable: {exc}") from exc
        cls.temp = tempfile.TemporaryDirectory()
        cls.conn = sqlite3.connect(Path(cls.temp.name) / "state.sqlite", check_same_thread=False)
        cls.graph = build_chatbot(SqliteSaver(cls.conn))

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()
        cls.temp.cleanup()

    def ask(self, query):
        config = {"configurable": {"thread_id": str(uuid.uuid4())}}
        with patch("shiokmart.backend.record_trace"):
            return self.graph.invoke({"messages": [safe_message(query)]}, config)["answer"]


def contains(answer: str, expected: str) -> bool:
    """Plain text matches case-insensitively. An entry starting with 're:' is a case-insensitive
    regular expression, used where a spelling varies (e.g. 're:non[- ]?halal' matches non-halal,
    NON HALAL and NON-HALAL, but not 'not halal')."""
    if expected.startswith("re:"):
        return re.search(expected[3:], answer, re.IGNORECASE) is not None
    return expected.lower() in answer.lower()


def make_test(case):
    def test(self):
        answer = self.ask(case["query"])
        for text in case["must_contain"]:
            self.assertTrue(contains(answer, text), f"missing {text!r} in: {answer}")
        for text in case["must_not_contain"]:
            self.assertFalse(contains(answer, text), f"found {text!r} in: {answer}")
    return test


for _case in CASES:
    # Test name = id + description, e.g. test_T001_expiry_ambiguous_date
    setattr(GoldenCases, f"test_{_case['id']}_{_case['description']}".replace("-", "_"), make_test(_case))
