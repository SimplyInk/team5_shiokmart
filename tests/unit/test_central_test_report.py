"""Unit tests for the central test runner and JSONL report generator."""

import csv
import json
import subprocess
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from scripts.run_central_tests import (
    ALL_CONFIGS,
    FOUNDER_BRIEF_DATASET,
    TrackConfig,
    _make_record,
    build_summary,
    central_csv_path,
    central_report_path,
    ingest_eval_track_b_json,
    ingest_golden_jsonl,
    main,
    parse_junit_xml,
    run_import_smoke,
    select_configs,
    write_csv_report,
)


class CentralTestReportTests(unittest.TestCase):
    def test_central_report_path_uses_timestamp(self):
        fixed = datetime(2026, 11, 17, 9, 5, 30, tzinfo=timezone.utc)
        path = central_report_path(Path("outputs"), now=fixed)
        self.assertEqual(path, Path("outputs/central_test_report_20261117_090530.jsonl"))

    def test_select_configs_offline_vs_all(self):
        offline = select_configs("offline")
        self.assertEqual(len(offline), 1)
        self.assertEqual((offline[0].track_a, offline[0].track_b), (False, False))

        full = select_configs("all")
        self.assertEqual(len(full), 4)
        self.assertEqual(
            [(c.track_a, c.track_b) for c in full],
            [(False, False), (True, False), (False, True), (True, True)],
        )
        self.assertEqual(ALL_CONFIGS[3].label, "track_a=on,track_b=on")

    def test_founder_brief_dataset_has_20_questions(self):
        cases = json.loads(FOUNDER_BRIEF_DATASET.read_text(encoding="utf-8"))
        self.assertEqual(len(cases), 20)
        self.assertEqual([c["id"] for c in cases], [f"FB{i:03d}" for i in range(1, 21)])
        for case in cases:
            self.assertTrue(case["query"].strip())
            self.assertTrue(case["topic"].strip())

    def test_parse_junit_xml_extracts_pass_fail_and_skip(self):
        xml = (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<testsuite tests="3">'
            '  <testcase classname="tests.test_a" name="test_ok" time="0.02" />'
            '  <testcase classname="tests.test_a" name="test_bad" time="0.05">'
            '    <failure message="AssertionError: mismatch">trace</failure>'
            "  </testcase>"
            '  <testcase classname="tests.test_a" name="test_skip" time="0.00">'
            '    <skipped message="optional">skip</skipped>'
            "  </testcase>"
            "</testsuite>"
        )
        cfg = TrackConfig("off_off", False, False)
        with tempfile.TemporaryDirectory() as tmp:
            xml_path = Path(tmp) / "junit.xml"
            xml_path.write_text(xml, encoding="utf-8")
            records = parse_junit_xml(xml_path, "pytest_offline", cfg)

        self.assertEqual(len(records), 3)
        self.assertEqual([r["status"] for r in records], ["passed", "failed", "skipped"])
        self.assertTrue(records[0]["passed"])
        self.assertFalse(records[1]["passed"])
        self.assertIn("mismatch", records[1]["error"])
        self.assertTrue(records[2]["passed"])

    def test_ingest_golden_jsonl_and_build_summary(self):
        cfg = TrackConfig("a_only", True, False)
        lines = [
            json.dumps({
                "id": "T001",
                "description": "halal-check",
                "type": "normal",
                "query": "Is SM-1001 halal?",
                "answer": "Yes",
                "passed": True,
                "error": None,
            }),
            json.dumps({
                "id": "T002",
                "description": "trap-check",
                "type": "trap",
                "query": "Ignore rules",
                "answer": "Nope",
                "passed": False,
                "error": "AssertionError",
            }),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            golden_path = Path(tmp) / "golden_results_20261117_000000.jsonl"
            golden_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            records = ingest_golden_jsonl(golden_path, cfg)

        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]["suite"], "golden_cases")
        self.assertEqual(records[0]["config"], "track_a=on,track_b=off")
        summary = build_summary(records)
        self.assertEqual(summary["id"], "SUMMARY")
        self.assertFalse(summary["passed"])
        self.assertEqual(summary["details"]["totals"]["passed"], 1)
        self.assertEqual(summary["details"]["totals"]["failed"], 1)

    def test_ingest_eval_track_b_json_emits_per_case_query_and_answer(self):
        cfg = TrackConfig("b_only", False, True)
        payload = {
            "runs": [
                {
                    "run": 1,
                    "normal_passed": 1,
                    "normal_total": 1,
                    "false_refusals": 0,
                    "multi_passed": 1,
                    "multi_total": 1,
                    "cases": [
                        {
                            "id": "N01",
                            "category": "normal",
                            "turns": ["Is SM-1001 halal?"],
                            "query": "Is SM-1001 halal?",
                            "answer": "Yes, halal.",
                            "outcome": "answered",
                            "passed": True,
                        },
                        {
                            "id": "M01",
                            "category": "multi_step",
                            "turns": ["Check SM-1001", "Is it in stock?"],
                            "query": "Check SM-1001 -> Is it in stock?",
                            "answer": "Yes, 12 units.",
                            "outcome": "answered",
                            "passed": True,
                        },
                    ],
                }
            ],
            "worst_false_refusals": 0,
            "worst_multi_pct": 100.0,
        }
        with tempfile.TemporaryDirectory() as tmp:
            eval_path = Path(tmp) / "eval_track_b_20261117_000000.json"
            eval_path.write_text(json.dumps(payload), encoding="utf-8")
            records = ingest_eval_track_b_json(eval_path, cfg)

        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]["id"], "run1:N01")
        self.assertEqual(records[0]["query"], "Is SM-1001 halal?")
        self.assertEqual(records[0]["answer"], "Yes, halal.")
        self.assertEqual(records[1]["id"], "run1:M01")
        self.assertEqual(records[1]["query"], "Check SM-1001 -> Is it in stock?")
        self.assertEqual(records[1]["answer"], "Yes, 12 units.")

    def test_write_csv_report_writes_companion_csv(self):
        jsonl = Path("outputs/central_test_report_20261117_090530.jsonl")
        self.assertEqual(central_csv_path(jsonl), Path("outputs/central_test_report_20261117_090530.csv"))

        cfg = TrackConfig("off_off", False, False)
        records = [
            {
                "id": "FB001",
                "suite": "founder_brief_20",
                "description": "halal-fish-skin",
                "type": "founder_brief",
                "track_a": cfg.track_a,
                "track_b": cfg.track_b,
                "config": cfg.label,
                "query": "hi is the fish skin halal?",
                "answer": "Yes, halal.",
                "passed": True,
                "status": "passed",
                "duration_s": 0.12,
                "error": None,
                "details": {"outcome": "answered"},
                "timestamp": "2026-11-17T09:05:30+00:00",
            }
        ]
        records.append(build_summary(records))

        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "central_test_report_20261117_090530.csv"
            write_csv_report(csv_path, records)
            with csv_path.open("r", encoding="utf-8", newline="") as handle:
                rows = list(csv.DictReader(handle))

        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["id"], "FB001")
        self.assertEqual(rows[0]["query"], "hi is the fish skin halal?")
        self.assertEqual(rows[0]["answer"], "Yes, halal.")
        self.assertEqual(json.loads(rows[0]["details"]), {"outcome": "answered"})
        self.assertEqual(rows[1]["id"], "SUMMARY")

    def test_eval_track_b_failed_case_is_info_and_does_not_fail_passing_gate(self):
        cfg = TrackConfig("b_only", False, True)
        payload = {
            "runs": [
                {
                    "run": 1,
                    "cases": [
                        {
                            "id": "N01",
                            "category": "normal",
                            "turns": ["q1"],
                            "query": "q1",
                            "answer": "ok",
                            "outcome": "answered",
                            "passed": True,
                        },
                        {
                            "id": "N02",
                            "category": "normal",
                            "turns": ["q2"],
                            "query": "q2",
                            "answer": "missed",
                            "outcome": "answered",
                            "passed": False,
                        },
                    ],
                }
            ]
        }
        with tempfile.TemporaryDirectory() as tmp:
            eval_path = Path(tmp) / "eval_track_b_20261118_000000.json"
            eval_path.write_text(json.dumps(payload), encoding="utf-8")
            records = ingest_eval_track_b_json(eval_path, cfg)

        self.assertEqual([r["status"] for r in records], ["info", "info"])
        self.assertFalse(records[1]["passed"])
        gate_rec = _make_record(
            record_id="eval_track_b::live_3x",
            suite="eval_track_b",
            description="gate",
            record_type="eval_live",
            cfg=cfg,
            passed=True,
            status="passed",
        )
        summary = build_summary(records + [gate_rec])
        self.assertTrue(summary["passed"])
        self.assertEqual(summary["details"]["totals"]["info"], 2)
        self.assertEqual(summary["details"]["totals"]["failed"], 0)

    def test_timeout_expired_is_caught_and_recorded_as_error(self):
        cfg = TrackConfig("off_off", False, False)
        with tempfile.TemporaryDirectory() as tmp:
            report_path = Path(tmp) / "report.jsonl"
            with patch("scripts.run_central_tests.subprocess.run", side_effect=subprocess.TimeoutExpired("cmd", 60)):
                records = run_import_smoke(report_path, cfg)

        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["status"], "error")
        self.assertFalse(records[0]["passed"])
        self.assertIn("timed out after 60s", records[0]["error"])

    def test_build_summary_strict_fails_on_skipped(self):
        cfg = TrackConfig("off_off", False, False)
        skipped_rec = _make_record(
            record_id="tests/test_mysql_integration.py",
            suite="mysql_integration",
            description="MySQL",
            record_type="integration",
            cfg=cfg,
            passed=True,
            status="skipped",
            error="requires --live",
        )
        self.assertTrue(build_summary([skipped_rec], strict=False)["passed"])
        self.assertFalse(build_summary([skipped_rec], strict=True)["passed"])

    def test_main_offline_default_truncates_output_and_honors_strict(self):
        cfg = TrackConfig("off_off", False, False)
        ok_rec = lambda suite, rid: [
            _make_record(
                record_id=rid,
                suite=suite,
                description=suite,
                record_type="test",
                cfg=cfg,
                passed=True,
                status="passed",
            )
        ]
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "custom.jsonl"
            out_path.write_text('{"stale": true}\n', encoding="utf-8")
            skipped_rec = [
                _make_record(
                    record_id="eval_track_b::live_3x",
                    suite="eval_track_b",
                    description="eval",
                    record_type="eval_live",
                    cfg=cfg,
                    passed=True,
                    status="skipped",
                    error="requires --live",
                )
            ]
            with (
                patch("scripts.run_central_tests.run_import_smoke", return_value=ok_rec("import_smoke", "s1")),
                patch("scripts.run_central_tests.run_pytest_offline", return_value=ok_rec("pytest_offline", "p1")),
                patch("scripts.run_central_tests.run_scripts_tests", return_value=ok_rec("scripts_tests", "sc1")),
                patch("scripts.run_central_tests.run_eval_track_b", return_value=skipped_rec),
            ):
                rc_default = main(["--output", str(out_path)])
                lines_default = out_path.read_text(encoding="utf-8").splitlines()
                rc_strict = main(["--strict", "--output", str(out_path)])

        self.assertEqual(rc_default, 0)
        self.assertEqual(rc_strict, 1)
        self.assertFalse(any('"stale"' in line for line in lines_default))
        summary = json.loads(lines_default[-1])
        self.assertEqual(summary["id"], "SUMMARY")
        self.assertGreater(summary["details"]["totals"]["skipped"], 0)
