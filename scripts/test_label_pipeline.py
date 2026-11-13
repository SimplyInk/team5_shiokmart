"""Tests for the label pipeline: SKU check, SQLite store, budget, and the extract run.

Uses invented image bytes and a fake OpenAI client. No API calls, no client data.
Run from the repository root:
    python -m unittest scripts/test_label_pipeline.py
"""

import base64
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "ocr"))  # extract_labels moved to scripts/ocr/
sys.path.insert(0, str(Path(__file__).resolve().parent / "stage1"))  # flatfiles
import extract_labels as ex  # noqa: E402
import flatfiles  # noqa: E402
import vlm_one  # noqa: E402
import label_store as ls  # noqa: E402
import spend_log  # noqa: E402


def good_row(sku, best_before="06/2027", allergens="gluten, milk"):
    return {"product_name": "Test Noodles", "net_weight": "340g", "ingredients": "wheat, egg",
            "allergens_contains": allergens, "allergens_may_contain": None, "halal_status": "CERTIFIED",
            "best_before": best_before, "batch": "B1", "sku": sku, "storage": "Cool dry place"}


class FakeClient:
    """Returns a scripted reply per image. A value that is an Exception is raised instead."""

    def __init__(self, replies_by_bytes):
        self.replies = replies_by_bytes
        self.calls = 0

    def _create(self, **kwargs):
        self.calls += 1
        url = kwargs["messages"][0]["content"][1]["image_url"]["url"]
        raw = base64.b64decode(url.split(",", 1)[1])
        reply = self.replies[raw]
        if isinstance(reply, Exception):
            raise reply
        content = json.dumps(reply)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
            usage=SimpleNamespace(prompt_tokens=25000, completion_tokens=130),
        )

    @property
    def chat(self):
        return SimpleNamespace(completions=SimpleNamespace(create=self._create))


class SkuCheckTests(unittest.TestCase):
    def test_whole_token_only(self):
        self.assertEqual(ex.sku_check("SM-12", "label_SM-123"), "not_in_filename")
        self.assertEqual(ex.sku_check("SM-123", "label_SM-123"), "ok")
        self.assertEqual(ex.sku_check("SM-1001", "label_SM-10011"), "not_in_filename")

    def test_any_prefix_is_allowed(self):
        self.assertEqual(ex.sku_check("SM-1001", "pdtlbl_SM-1001"), "ok")
        self.assertEqual(ex.sku_check("SMX-1001", "SMX-1001"), "ok")

    def test_missing_or_null_sku_does_not_raise(self):
        self.assertEqual(ex.sku_check(None, "label_SM-1001"), "missing")
        self.assertEqual(ex.sku_check("  ", "label_SM-1001"), "missing")
        self.assertEqual(ex.sku_check(12345, "label_SM-1001"), "missing")


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "store.db"
        self.conn = ls.connect(self.db)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def count(self, sql, args=()):
        return self.conn.execute(sql, args).fetchone()[0]

    def test_changed_hash_supersedes_old_ok_scan(self):
        ls.record_vlm(self.conn, "a.jpg", "h1", model="m", row=good_row("SM-1"))
        ls.record_vlm(self.conn, "a.jpg", "h2", model="m", row=good_row("SM-1"))
        self.assertEqual(self.count("SELECT COUNT(*) FROM vlm_scans WHERE status='superseded'"), 1)
        self.assertEqual(self.count("SELECT COUNT(*) FROM vlm_scans WHERE status='ok' AND file_hash='h2'"), 1)

    def test_unchanged_file_is_not_pending_and_keeps_verified(self):
        sid = ls.record_vlm(self.conn, "a.jpg", "h1", model="m", row=good_row("SM-1"))
        self.conn.execute("UPDATE vlm_scans SET verified=1 WHERE id=?", (sid,))
        self.conn.commit()
        self.assertEqual(ls.pending(self.conn, {"a.jpg": "h1"}), [])
        self.assertEqual(ls.pending(self.conn, {"a.jpg": "h2"}), ["a.jpg"])
        self.assertEqual(self.count("SELECT verified FROM vlm_scans WHERE id=?", (sid,)), 1)

    def test_failed_scan_is_retried(self):
        ls.record_vlm(self.conn, "a.jpg", "h1", model="m", error_type="APIError")
        self.assertEqual(ls.pending(self.conn, {"a.jpg": "h1"}), ["a.jpg"])

    def test_missing_file_is_marked_not_deleted(self):
        ls.record_vlm(self.conn, "a.jpg", "h1", model="m", row=good_row("SM-1"))
        ls.record_vlm(self.conn, "b.jpg", "h2", model="m", row=good_row("SM-2"))
        gone = ls.mark_missing(self.conn, {"b.jpg"})
        self.assertEqual(gone, ["a.jpg"])
        self.assertEqual(self.count("SELECT COUNT(*) FROM images WHERE status='missing'"), 1)
        self.assertEqual(self.count("SELECT COUNT(*) FROM vlm_scans"), 2)

    def test_problems_are_stored_as_rows(self):
        row = good_row("SM-1", best_before=None)
        row["problems"] = ["best_before is missing or in an unknown format"]
        sid = ls.record_vlm(self.conn, "a.jpg", "h1", model="m", row=row)
        self.assertEqual(self.count("SELECT COUNT(*) FROM vlm_problems WHERE scan_id=?", (sid,)), 1)

    def test_ocr_row_and_status_check(self):
        ls.record_ocr(self.conn, "a.jpg", "h1", status="ok", summary={"words": 10}, text="x", psm=6, lang="eng")
        with self.assertRaises(ValueError):
            ls.record_ocr(self.conn, "a.jpg", "h1", status="maybe")
        self.assertEqual(self.count("SELECT COUNT(*) FROM ocr_scans WHERE status='ok'"), 1)

    def test_record_vlm_needs_exactly_one_of_row_or_error(self):
        with self.assertRaises(ValueError):
            ls.record_vlm(self.conn, "a.jpg", "h1", model="m")


class SpendTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "spend"
        self.patch = mock.patch.object(spend_log, "SPEND_DIR", self.dir)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def test_cost_formula(self):
        self.assertEqual(spend_log.cost_usd(1_000_000, 0), Decimal("0.15"))
        self.assertEqual(spend_log.cost_usd(0, 1_000_000), Decimal("0.60"))

    def test_record_and_total(self):
        with mock.patch.dict("os.environ", {"SPEND_MEMBER": "Test Person"}):
            spend_log.record("x.py", 2, 100, 10, Decimal("0.02"))
        self.assertTrue((self.dir / "test-person.jsonl").exists())
        self.assertEqual(spend_log.total_usd(), Decimal("0.0200"))

    def test_member_cap_refuses(self):
        with mock.patch.dict("os.environ", {"SPEND_MEMBER": "t", "API_BUDGET_USD": "4.00"}):
            spend_log.record("x.py", 1, None, None, Decimal("3.99"), estimated=True)
            spend_log.check_budget(Decimal("0.01"))  # exactly at the share is allowed
            with self.assertRaises(spend_log.BudgetError):
                spend_log.check_budget(Decimal("0.02"))  # over the share

    def test_share_above_team_maximum_refused(self):
        with mock.patch.dict("os.environ", {"SPEND_MEMBER": "t", "API_BUDGET_USD": "9.00"}):
            with self.assertRaises(spend_log.BudgetError):
                spend_log.check_budget(Decimal("0.01"))

    def test_missing_share_refused(self):
        with mock.patch.dict("os.environ", {"SPEND_MEMBER": "t"}, clear=False):
            import os
            os.environ.pop("API_BUDGET_USD", None)
            with self.assertRaises(spend_log.BudgetError):
                spend_log.check_budget(Decimal("0.01"))

    def test_team_pool_refuses_when_full(self):
        budget = spend_log.load_budget()
        self.assertEqual(spend_log.team_limit(budget), Decimal("40"))  # team pool
        self.assertEqual(spend_log.per_member_max(budget), Decimal("8"))  # 40 / 5
        for m in range(5):  # five members each use their US$8 maximum: exactly the pool
            with mock.patch.dict("os.environ", {"SPEND_MEMBER": f"m{m}", "API_BUDGET_USD": "8.00"}):
                spend_log.record("x.py", 1, None, None, Decimal("8"), estimated=True)
        with mock.patch.dict("os.environ", {"SPEND_MEMBER": "m0", "API_BUDGET_USD": "8.00"}):
            with self.assertRaises(spend_log.BudgetError):
                spend_log.check_budget(Decimal("0.01"))  # pool is full; nothing beyond it

    def test_budget_file_is_validated(self):
        fd, name = tempfile.mkstemp(suffix=".yaml")
        os.close(fd)  # close the handle, or Windows will not delete the file
        bad = Path(name)
        bad.write_text("team_cap_usd: 50\n", encoding="utf-8")
        with self.assertRaises(spend_log.BudgetError):
            spend_log.load_budget(bad)
        bad.unlink()

    def test_report_mentions_total(self):
        with mock.patch.dict("os.environ", {"SPEND_MEMBER": "t"}):
            spend_log.record("x.py", 1, 1, 1, Decimal("0.5"))
        self.assertIn("Total so far: US$0.5000", spend_log.report())


class ExtractRunTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.labels = root / "labels"
        self.labels.mkdir()
        self.root = root / "flat"  # flat result files (outputs/stage1/ in real use)
        self.spend_dir = root / "spend"
        self.patches = [
            mock.patch.object(spend_log, "SPEND_DIR", self.spend_dir),
            mock.patch.dict("os.environ", {"SPEND_MEMBER": "tester", "API_BUDGET_USD": "4.00"}),
        ]
        for p in self.patches:
            p.start()
        self.bytes = {"label_SM-1001.jpg": b"img-1", "label_SM-1002.jpg": b"img-2", "label_SM-1003.jpg": b"img-3"}
        for name, data in self.bytes.items():
            (self.labels / name).write_bytes(data)

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def client(self, sku_for_third=None):
        return FakeClient({
            b"img-1": good_row("SM-1001"),
            b"img-2": ConnectionError("network down"),
            b"img-3": good_row(sku_for_third),
        })

    def test_batch_survives_failure_and_writes_each_result(self):
        client = self.client(sku_for_third=None)
        counts = ex.run(client, self.labels, limit=0, root=self.root)
        self.assertEqual(counts, {"ok": 2, "failed": 1, "skipped": 0})
        results = {name: flatfiles.read_result("vlm", hashlib.sha256(data).hexdigest(), vlm_one.config_root(self.root))
                   for name, data in self.bytes.items()}
        self.assertEqual(results["label_SM-1002.jpg"]["status"], "failed")
        self.assertIn("sku is missing", results["label_SM-1003.jpg"]["row"]["problems"])
        # every paid call, including the failed one, is in the spend log
        spend = (self.spend_dir / "tester.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(spend), 3)

    def test_second_run_makes_no_calls_and_leaves_failure_for_a_person(self):
        ex.run(self.client(), self.labels, limit=0, root=self.root)
        client = self.client()
        counts = ex.run(client, self.labels, limit=0, root=self.root)
        self.assertEqual(client.calls, 0)  # finished photos are skipped; the failure is not retried by accident
        self.assertEqual(counts["skipped"], 1)

    def test_budget_stops_before_any_call(self):
        spend_log.record("x.py", 1, None, None, Decimal("44.995"), estimated=True)
        client = self.client()
        ex.run(client, self.labels, limit=0, root=self.root)
        self.assertEqual(client.calls, 0)

    def test_finished_file_survives_when_photo_is_removed(self):
        ex.run(self.client(), self.labels, limit=0, root=self.root)
        digest = hashlib.sha256(self.bytes["label_SM-1003.jpg"]).hexdigest()
        (self.labels / "label_SM-1003.jpg").unlink()
        ex.run(FakeClient({}), self.labels, limit=0, root=self.root)
        self.assertIsNotNone(flatfiles.read_result("vlm", digest, vlm_one.config_root(self.root)))


class OcrDedupeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.conn = ls.connect(Path(self.tmp.name) / "store.db")

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def test_same_content_is_done_changed_content_is_not(self):
        self.assertFalse(ls.ocr_done(self.conn, "label_SM-1.jpg", "h1"))
        ls.record_ocr(self.conn, "label_SM-1.jpg", "h1", status="ok", summary={"words": 5}, text="x")
        self.assertTrue(ls.ocr_done(self.conn, "label_SM-1.jpg", "h1"))
        self.assertFalse(ls.ocr_done(self.conn, "label_SM-1.jpg", "h2"))

    def test_failed_row_does_not_count_as_done(self):
        ls.record_ocr(self.conn, "label_SM-1.jpg", "h1", status="failed")
        self.assertFalse(ls.ocr_done(self.conn, "label_SM-1.jpg", "h1"))


class ListImagesTests(unittest.TestCase):
    def test_all_image_types_by_extension_not_name(self):
        import ocr_labels
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            for name in ["label_SM-1.jpg", "pdtlbl_SM-2.JPEG", "scan-3.png", "notes.txt", "INDEX.md"]:
                (folder / name).write_bytes(b"x")
            (folder / "subdir.jpg").mkdir()  # a folder is not an image
            names = [p.name for p in ocr_labels.list_images(folder)]
        self.assertEqual(names, ["label_SM-1.jpg", "pdtlbl_SM-2.JPEG", "scan-3.png"])


class StoreOpenTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "db" / "product_labels.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_missing_file_is_created(self):
        conn = ls.connect(self.db)
        self.assertTrue(self.db.exists())
        conn.close()

    def test_existing_store_is_opened_and_rows_kept(self):
        conn = ls.connect(self.db)
        ls.record_vlm(conn, "a.jpg", "h1", model="m", row=good_row("SM-1"))
        conn.close()
        conn = ls.connect(self.db)  # second open must not wipe anything
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM vlm_scans").fetchone()[0], 1)
        conn.close()

    def test_foreign_file_is_refused_and_untouched(self):
        self.db.parent.mkdir(parents=True)
        other = sqlite3.connect(self.db)
        other.execute("CREATE TABLE notes (x TEXT)")
        other.execute("INSERT INTO notes VALUES ('keep me')")
        other.commit()
        other.close()
        before = self.db.read_bytes()
        with self.assertRaises(ls.StoreError):
            ls.connect(self.db)
        self.assertEqual(self.db.read_bytes(), before)

    def test_non_sqlite_file_is_refused_and_untouched(self):
        self.db.parent.mkdir(parents=True)
        self.db.write_bytes(b"this is not a database" * 10)
        before = self.db.read_bytes()
        with self.assertRaises(ls.StoreError):
            ls.connect(self.db)
        self.assertEqual(self.db.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
