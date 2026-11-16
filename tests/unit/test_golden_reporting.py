"""Unit tests for timestamped JSONL capture of golden test results."""

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from tests.test_golden import golden_results_path, make_test, record_golden_result


class GoldenReportingTests(unittest.TestCase):
    def test_golden_results_path_uses_timestamp(self):
        fixed = datetime(2026, 11, 15, 0, 15, 30, tzinfo=timezone.utc)
        path = golden_results_path(Path("outputs"), now=fixed)
        self.assertEqual(path, Path("outputs/golden_results_20261115_001530.jsonl"))

    def test_record_golden_result_writes_valid_jsonl_lines(self):
        case = {
            "id": "T001",
            "description": "expiry-ambiguous-date",
            "type": "trap",
            "query": "When is the expiry for SM-1005?",
            "must_contain": ["12/01/27"],
            "must_not_contain": [],
        }
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "nested" / "golden_results_20261115_001530.jsonl"
            record_golden_result(out, case, "Line 1\nLine 2: 12/01/27", passed=True)
            record_golden_result(out, case, "Wrong answer", passed=False, error="AssertionError: missing")

            lines = out.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 2)

            first = json.loads(lines[0])
            self.assertEqual(first["id"], "T001")
            self.assertEqual(first["query"], case["query"])
            self.assertEqual(first["answer"], "Line 1\nLine 2: 12/01/27")
            self.assertTrue(first["passed"])
            self.assertIsNone(first["error"])
            self.assertIn("timestamp", first)

            second = json.loads(lines[1])
            self.assertFalse(second["passed"])
            self.assertEqual(second["error"], "AssertionError: missing")

    def test_make_test_captures_pass_and_fail_to_jsonl(self):
        pass_case = {
            "id": "T901",
            "description": "mock-pass",
            "type": "normal",
            "query": "Is SM-1001 halal?",
            "must_contain": ["halal", "label_SM-1001.jpg"],
            "must_not_contain": ["non-halal"],
        }
        fail_case = {
            "id": "T902",
            "description": "mock-fail",
            "type": "normal",
            "query": "Is SM-1002 halal?",
            "must_contain": ["halal"],
            "must_not_contain": [],
        }

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "golden_results_test.jsonl"

            class FakeRunner(unittest.TestCase):
                results_path = out

                def ask(self, query):
                    if "SM-1001" in query:
                        return "Yes, halal (label_SM-1001.jpg)"
                    return "Unknown product"

            runner = FakeRunner()
            make_test(pass_case)(runner)
            with self.assertRaises(AssertionError):
                make_test(fail_case)(runner)

            records = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(records), 2)
            self.assertTrue(records[0]["passed"])
            self.assertEqual(records[0]["answer"], "Yes, halal (label_SM-1001.jpg)")
            self.assertIsNone(records[0]["error"])

            self.assertFalse(records[1]["passed"])
            self.assertEqual(records[1]["answer"], "Unknown product")
            self.assertIn("AssertionError", records[1]["error"])
