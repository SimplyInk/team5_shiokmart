"""Tests for the stage 1 split: flat files, one-photo producers, and the ingester.

No test calls a paid API, writes the real spend log, or writes the real store or outputs/.
Each test uses temporary folders, and the VLM client and spend log are replaced.
"""

import json
import os
import shutil
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "stage1"))
sys.path.insert(0, str(HERE / "ocr"))
import flatfiles  # noqa: E402
import vlm_one  # noqa: E402
import ingest  # noqa: E402
import label_store  # noqa: E402
import extract_labels as ex  # noqa: E402
import spend_log  # noqa: E402

GOOD_ROW = {"product_name": "Laksa Instant Noodles", "net_weight": "340g", "ingredients": "noodles",
            "allergens_contains": "gluten", "allergens_may_contain": None, "halal_status": "Certified",
            "best_before": "06/2027", "batch": "A3579", "sku": "SM-1001", "storage": "cool dry place"}


class FakeClient:
    """Stands in for the OpenAI client. Returns the same parsed label, or raises."""

    def __init__(self, fail=False):
        self.fail = fail
        self.calls = 0
        self.chat = self
        self.completions = self

    def create(self, **kwargs):
        self.calls += 1
        if self.fail:
            raise RuntimeError("simulated outage")
        content = json.dumps(GOOD_ROW)
        msg = mock.Mock(content=content)
        reply = mock.Mock(usage=mock.Mock(prompt_tokens=100, completion_tokens=20))
        reply.choices = [mock.Mock(message=msg)]
        return reply


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.photos = self.tmp / "photos"
        self.photos.mkdir()
        self.root = self.tmp / "out"
        self.db = self.tmp / "store.db"
        # Spend is recorded and budget checked in memory only, never in the real spend log.
        patches = [mock.patch.object(spend_log, "record", return_value={}),
                   mock.patch.object(spend_log, "check_budget", return_value=None)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def photo(self, name="label_SM-1001.jpg", content=b"fake-jpeg-bytes-1"):
        path = self.photos / name
        path.write_bytes(content)
        return path


class FlatFileTests(Base):
    def test_rejects_bad_digest_and_kind(self):
        with self.assertRaises(ValueError):
            flatfiles.flat_path("vlm", "not-a-hash", self.root)
        with self.assertRaises(ValueError):
            flatfiles.flat_path("other", "a" * 64, self.root)

    def test_round_trip_and_no_leftover_temp_file(self):
        digest = "a" * 64
        flatfiles.write_result("vlm", digest, {"filename": "x.jpg", "status": "ok"}, self.root)
        self.assertEqual(flatfiles.read_result("vlm", digest, self.root)["filename"], "x.jpg")
        self.assertFalse(list((self.root / "vlm").glob("*.tmp")))

    def test_mismatched_hash_inside_file_is_refused(self):
        digest = "b" * 64
        path = flatfiles.flat_path("vlm", digest, self.root)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"schema": 1, "file_hash": "c" * 64, "status": "ok"}))
        with self.assertRaises(ValueError):
            flatfiles.read_result("vlm", digest, self.root)


class VlmProducerTests(Base):
    def test_one_call_writes_flat_file_keyed_by_hash(self):
        p = self.photo()
        client = FakeClient()
        self.assertEqual(ex.produce(client, p, self.root), "ok")
        digest = flatfiles.sha256_of(p)
        result = flatfiles.read_result("vlm", digest, vlm_one.config_root(self.root))
        self.assertEqual(result["row"]["sku_check"], "ok")
        self.assertIs(result["row"]["verified"], False)
        self.assertEqual(client.calls, 1)

    def test_finished_result_is_never_called_again(self):
        p = self.photo()
        client = FakeClient()
        ex.produce(client, p, self.root)
        self.assertEqual(ex.produce(client, p, self.root), "skipped")
        self.assertEqual(client.calls, 1)

    def test_failed_call_is_recorded_and_not_retried_without_flag(self):
        p = self.photo()
        self.assertEqual(ex.produce(FakeClient(fail=True), p, self.root), "failed")
        digest = flatfiles.sha256_of(p)
        self.assertEqual(flatfiles.read_result("vlm", digest, vlm_one.config_root(self.root))["error_type"], "RuntimeError")
        client = FakeClient()
        self.assertEqual(ex.produce(client, p, self.root), "skipped")
        self.assertEqual(ex.produce(client, p, self.root, retry_failed=True), "ok")
        self.assertEqual(client.calls, 1)

    def test_budget_refusal_happens_before_any_call(self):
        p = self.photo()
        client = FakeClient()
        with mock.patch.object(spend_log, "check_budget", side_effect=spend_log.BudgetError("over")):
            with self.assertRaises(spend_log.BudgetError):
                ex.produce(client, p, self.root)
        self.assertEqual(client.calls, 0)

    def test_replaced_photo_has_no_result_and_is_pending(self):
        p = self.photo(content=b"version-1")
        ex.produce(FakeClient(), p, self.root)
        p.write_bytes(b"version-2")
        self.assertEqual([x.name for x in ex.pending(self.photos, self.root)], [p.name])

    def test_importing_extract_labels_makes_no_call(self):
        # Importing must not run the batch; the module only has functions and constants.
        self.assertTrue(callable(ex.produce))
        self.assertEqual(ex.MODEL, "gpt-4o-mini")


class IngestTests(Base):
    def setUp(self):
        super().setUp()
        self.conn = label_store.connect(self.db)

    def tearDown(self):
        self.conn.close()
        super().tearDown()

    def test_ingest_loads_vlm_and_is_idempotent(self):
        self.photo()
        ex.produce(FakeClient(), self.photos / "label_SM-1001.jpg", self.root)
        first = ingest.ingest(self.conn, self.photos, self.root)
        second = ingest.ingest(self.conn, self.photos, self.root)
        self.assertEqual(first["vlm_ok"], 1)
        self.assertEqual(second["vlm_ok"], 1)
        n = self.conn.execute("SELECT COUNT(*) FROM vlm_scans WHERE status='ok'").fetchone()[0]
        self.assertEqual(n, 1)  # the second ingest added nothing

    def test_ingest_ignores_result_for_an_old_photo(self):
        p = self.photo(content=b"version-1")
        ex.produce(FakeClient(), p, self.root)
        p.write_bytes(b"version-2")
        counts = ingest.ingest(self.conn, self.photos, self.root)
        self.assertEqual(counts["vlm_pending"], 1)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM vlm_scans").fetchone()[0], 0)

    def test_failed_result_is_loaded_once_and_flagged(self):
        p = self.photo()
        ex.produce(FakeClient(fail=True), p, self.root)
        ingest.ingest(self.conn, self.photos, self.root)
        ingest.ingest(self.conn, self.photos, self.root)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM vlm_scans WHERE status='failed'").fetchone()[0], 1)
        flag = self.conn.execute("SELECT flag FROM manifest WHERE filename=?", (p.name,)).fetchone()[0]
        self.assertEqual(flag, "vlm failed")

    def test_ocr_flat_file_loads_lines_and_threshold(self):
        p = self.photo()
        digest = flatfiles.sha256_of(p)
        flatfiles.write_result("ocr", digest, {
            "filename": p.name, "status": "ok", "engine": "tesseract", "psm": 6, "lang": "eng",
            "threshold": 60, "text": "BEST BEFORE: 06/2027",
            "summary": {"words": 3, "mean_confidence": 90.0, "min_word_confidence": 42.0,
                        "words_below_threshold": 1},
            "lines": [{"block": 1, "par": 1, "line": 1, "text": "BEST BEFORE: 06/2027",
                       "min_conf": 42.0, "mean_conf": 90.0, "words": []}]}, self.root)
        counts = ingest.ingest(self.conn, self.photos, self.root)
        self.assertEqual(counts["ocr_ok"], 1)
        row = self.conn.execute("SELECT low_conf_threshold, words_below_threshold FROM ocr_scans").fetchone()
        self.assertEqual(row, (60, 1))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM ocr_lines").fetchone()[0], 1)


class LegacyImportTests(Base):
    def setUp(self):
        super().setUp()
        self.conn = label_store.connect(self.db)

    def tearDown(self):
        self.conn.close()
        super().tearDown()

    def legacy_file(self, rows, when_offset=100):
        path = self.tmp / "label_extract.json"
        path.write_text(json.dumps(rows))
        mtime = self.photos.joinpath("label_SM-1001.jpg").stat().st_mtime + when_offset
        os.utime(path, (mtime, mtime))
        return path

    def test_imports_photo_not_modified_after_legacy_file(self):
        p = self.photo()
        row = dict(GOOD_ROW, source_file=p.name, problems=[], verified=False)
        counts = ingest.import_legacy(self.conn, self.legacy_file([row]), self.photos, self.root)
        self.assertEqual(counts["imported"], 1)
        ingest.ingest(self.conn, self.photos, self.root)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM vlm_scans WHERE status='ok'").fetchone()[0], 1)

    def test_refuses_photo_modified_after_legacy_file(self):
        p = self.photo()
        row = dict(GOOD_ROW, source_file=p.name, problems=[], verified=False)
        legacy = self.legacy_file([row], when_offset=-100)  # legacy file written before the photo changed
        counts = ingest.import_legacy(self.conn, legacy, self.photos, self.root)
        self.assertEqual(counts["modified_after"], 1)
        self.assertEqual(counts["imported"], 0)


if __name__ == "__main__":
    unittest.main()
