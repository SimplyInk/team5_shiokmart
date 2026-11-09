"""Rerun rule for stage 1 (OCR and VLM): offline, with fake steps and a temporary store."""

import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "stage1"))
import label_pipeline as lp  # noqa: E402
import label_store as ls  # noqa: E402


class Calls:
    def __init__(self, vlm_ok=True):
        self.ocr, self.vlm, self.vlm_ok = [], [], vlm_ok

    def ocr_fn(self, path):
        self.ocr.append(path.name)
        return {"ok": True, "summary": {"mean_confidence": 90.0, "min_word_confidence": 70.0,
                                        "words_below_threshold": 0, "words": 10}, "text": "x",
                "threshold": 60,
                "lines": [{"block": 1, "par": 1, "line": 1, "text": "NET WEIGHT: 340g",
                           "min_conf": 70.0, "mean_conf": 90.0,
                           "words": [{"text": "NET", "conf": 90.0}, {"text": "340g", "conf": 70.0}]}]}

    def vlm_fn(self, path):
        self.vlm.append(path.name)
        if not self.vlm_ok:
            return {"ok": False, "model": "gpt-4o-mini", "error_type": "TimeoutError"}
        return {"ok": True, "model": "gpt-4o-mini", "row": {"sku_vision": path.stem.removeprefix("label_")},
                "input_tokens": 10, "output_tokens": 2, "est_cost_usd": "0.0000"}


class RerunTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.photos = self.root / "photos"
        self.photos.mkdir()
        self.db = self.root / "store.db"
        self.conn = ls.connect(self.db)
        self.write("label_SM-1001.jpg", b"photo-1")
        self.write("label_SM-1002.jpg", b"photo-2")

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def write(self, name, data):
        (self.photos / name).write_bytes(data)

    def run_once(self, calls=None, **kw):
        calls = calls or Calls()
        res = lp.run(self.conn, self.photos, ocr_fn=calls.ocr_fn, vlm_fn=calls.vlm_fn, **kw)
        return calls, res

    def count(self, table):
        return self.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def test_new_files_run_both_stages(self):
        calls, res = self.run_once()
        self.assertEqual(sorted(calls.ocr), ["label_SM-1001.jpg", "label_SM-1002.jpg"])
        self.assertEqual(sorted(calls.vlm), ["label_SM-1001.jpg", "label_SM-1002.jpg"])
        self.assertEqual(res.ocr_ok, 2)
        self.assertEqual(self.count("ocr_scans"), 2)
        self.assertEqual(self.count("vlm_scans"), 2)

    def test_unchanged_rerun_makes_no_calls(self):
        self.run_once()
        calls, res = self.run_once()
        self.assertEqual(calls.ocr, [])
        self.assertEqual(calls.vlm, [])
        self.assertEqual(self.count("vlm_scans"), 2)

    def test_changed_photo_reruns_and_keeps_history(self):
        self.run_once()
        self.write("label_SM-1001.jpg", b"photo-1-new")
        calls, _ = self.run_once()
        self.assertEqual(calls.ocr, ["label_SM-1001.jpg"])
        self.assertEqual(calls.vlm, ["label_SM-1001.jpg"])
        self.assertEqual(self.count("vlm_scans"), 3)   # two old rows kept, one new
        m = ls.load_manifest(self.conn)
        self.assertEqual(m["label_SM-1001.jpg"]["file_hash"],
                         lp.hash_files(self.photos)["label_SM-1001.jpg"])

    def test_failed_vlm_is_flagged_not_retried(self):
        self.run_once(calls=Calls(vlm_ok=False))
        calls, res = self.run_once()
        self.assertEqual(calls.vlm, [])                       # no automatic retry
        self.assertIn(("label_SM-1001.jpg", "vlm"), res.flagged)
        self.assertEqual(ls.load_manifest(self.conn)["label_SM-1001.jpg"]["vlm_state"], "failed")

    def test_deliberate_retry_runs_the_failed_stage(self):
        self.run_once(calls=Calls(vlm_ok=False))
        calls, _ = self.run_once(retry_failed=True)
        self.assertEqual(sorted(calls.vlm), ["label_SM-1001.jpg", "label_SM-1002.jpg"])

    def test_removed_file_is_marked_absent_and_costs_nothing(self):
        self.run_once()
        (self.photos / "label_SM-1002.jpg").unlink()
        calls, res = self.run_once()
        self.assertEqual(calls.ocr, [])
        self.assertEqual(calls.vlm, [])
        self.assertEqual(res.missing, ["label_SM-1002.jpg"])
        m = ls.load_manifest(self.conn)["label_SM-1002.jpg"]
        self.assertEqual(m["present"], 0)
        self.assertEqual(self.count("vlm_scans"), 2)          # history untouched

    def test_budget_refusal_stops_before_the_call(self):
        def refuse():
            raise RuntimeError("budget reached")
        calls = Calls()
        with self.assertRaises(RuntimeError):
            lp.run(self.conn, self.photos, ocr_fn=calls.ocr_fn, vlm_fn=calls.vlm_fn, budget_check=refuse)
        self.assertEqual(calls.vlm, [])

    def test_vlm_only_records_no_ocr(self):
        calls = Calls()
        lp.run(self.conn, self.photos, ocr_fn=calls.ocr_fn, vlm_fn=calls.vlm_fn, do_ocr=False)
        self.assertEqual(calls.ocr, [])
        self.assertEqual(self.count("ocr_scans"), 0)
        self.assertEqual(self.count("vlm_scans"), 2)
        m = ls.load_manifest(self.conn)["label_SM-1001.jpg"]
        self.assertEqual((m["ocr_state"], m["vlm_state"]), ("pending", "ok"))

    def test_changed_photo_resets_both_stages_to_pending(self):
        self.run_once()
        self.write("label_SM-1001.jpg", b"changed")
        calls = Calls()
        lp.run(self.conn, self.photos, ocr_fn=calls.ocr_fn, vlm_fn=calls.vlm_fn, do_vlm=False)
        m = ls.load_manifest(self.conn)["label_SM-1001.jpg"]
        self.assertEqual(m["ocr_state"], "ok")       # OCR ran on the new photo
        self.assertEqual(m["vlm_state"], "pending")  # VLM not run, so not claimed as done

    def test_ocr_lines_and_threshold_are_stored(self):
        self.run_once()
        row = self.conn.execute("SELECT id, low_conf_threshold FROM ocr_scans WHERE status='ok' LIMIT 1").fetchone()
        self.assertEqual(row[1], 60)
        lines = self.conn.execute("SELECT line_no, text, min_conf, words_json FROM ocr_lines WHERE scan_id=?",
                                  (row[0],)).fetchall()
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0][1], "NET WEIGHT: 340g")
        self.assertEqual(lines[0][2], 70.0)
        self.assertIn('"conf": 70.0', lines[0][3])

    def test_old_store_gets_the_threshold_column(self):
        import sqlite3 as sq
        old = self.root / "old.db"
        c = sq.connect(old)
        c.executescript("CREATE TABLE images (filename TEXT PRIMARY KEY, file_hash TEXT NOT NULL, "
                        "status TEXT NOT NULL, last_seen TEXT NOT NULL);"
                        "CREATE TABLE vlm_scans (id INTEGER PRIMARY KEY, filename TEXT, file_hash TEXT, "
                        "scanned_at TEXT, model TEXT, status TEXT, error_type TEXT, sku_vision TEXT, "
                        "sku_check TEXT, product_name TEXT, net_weight TEXT, ingredients TEXT, "
                        "allergens_contains TEXT, allergens_may_contain TEXT, halal_status TEXT, "
                        "best_before TEXT, batch TEXT, storage TEXT, verified INTEGER, input_tokens INTEGER, "
                        "output_tokens INTEGER, est_cost_usd TEXT);"
                        "CREATE TABLE vlm_problems (scan_id INTEGER, problem TEXT);"
                        "CREATE TABLE ocr_scans (id INTEGER PRIMARY KEY, filename TEXT, file_hash TEXT, "
                        "scanned_at TEXT, engine TEXT, psm INTEGER, lang TEXT, status TEXT, mean_conf REAL, "
                        "min_word_conf REAL, words_below_threshold INTEGER, word_count INTEGER, text TEXT);")
        c.close()
        conn = ls.connect(old)
        cols = [r[1] for r in conn.execute("PRAGMA table_info(ocr_scans)")]
        self.assertIn("low_conf_threshold", cols)
        self.assertIn("ocr_lines", [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")])
        conn.close()

    def test_export_writes_current_results_and_skips_failures(self):
        import json as js
        import export as ex
        self.run_once()
        self.write("label_SM-1002.jpg", b"changed-after-ocr")   # its scan no longer matches the photo
        out = self.root / "outputs"
        counts = ex.export(self.conn, out, lp.hash_files(self.photos))
        self.assertEqual(counts["ocr"], 1)                           # only SM-1001 is current
        self.assertEqual((out / "ocr-tesseract" / "label_SM-1001.txt").read_text(encoding="utf-8"), "x")
        lines = js.loads((out / "ocr-tesseract" / "label_SM-1001.lines.json").read_text(encoding="utf-8"))
        self.assertEqual(lines["sku"], "SM-1001")
        self.assertEqual(lines["lines"][0]["text"], "NET WEIGHT: 340g")
        index = js.loads((out / "ocr-tesseract" / "index.json").read_text(encoding="utf-8"))
        self.assertIn("label_SM-1001", index)
        extract = js.loads((out / "label_extract.json").read_text(encoding="utf-8"))
        self.assertEqual([r["source_file"] for r in extract], ["label_SM-1001.jpg"])  # SM-1002 changed: excluded

    def test_plan_is_pure(self):
        files = {"label_SM-1001.jpg": "h1", "label_SM-1002.jpg": "h2"}
        manifest = {"label_SM-1001.jpg": {"file_hash": "h1", "present": 1, "ocr_state": "ok",
                                          "vlm_state": "ok", "flag": None}}
        p = lp.plan(files, manifest)
        self.assertEqual(p.ocr, ["label_SM-1002.jpg"])
        self.assertEqual(p.vlm, ["label_SM-1002.jpg"])


if __name__ == "__main__":
    unittest.main()
