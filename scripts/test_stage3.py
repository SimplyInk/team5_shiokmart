"""Stage 3 review rules and store behaviour. Temporary stores and folders only.

Run from the repository root:  python -m unittest scripts.test_stage3
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "stage1"))
sys.path.insert(0, str(HERE / "stage2"))
sys.path.insert(0, str(HERE / "stage3"))
import label_store  # noqa: E402
import rules as R  # noqa: E402
import decide as D  # noqa: E402
import flatfiles  # noqa: E402


def ai(status, vlm=None, ocr=None):
    return {"status": status, "vlm_value": vlm, "ocr_value": ocr}


class DecideField(unittest.TestCase):
    def test_empty_cell_accepts_pass_and_ai_read(self):
        for status in ("pass", "ai_read"):
            d = D.decide_field(ai(status, vlm="Fried Prawn 200g"), None, False)
            self.assertEqual(d, {"verdict": "confirmed", "corrected_value": "Fried Prawn 200g",
                                 "source": "ai_accepted"}, status)

    def test_empty_cell_stays_unresolved_for_other_statuses(self):
        for status in ("conflict", "ambiguous", "missing", "expired", "low_conf", "unchecked"):
            self.assertIsNone(D.decide_field(ai(status, vlm="x", ocr="x"), "", False), status)
            self.assertIsNone(D.decide_field(ai(status, vlm="x"), None, False), status)

    def test_empty_cell_accepts_unchecked_only_when_readings_agreed(self):
        agreed = {"status": "unchecked", "clean": True, "vlm_value": "Salt, garlic", "ocr_value": "Salt, garlic"}
        d = D.decide_field(agreed, "", False)
        self.assertEqual(d, {"verdict": "confirmed", "corrected_value": "Salt, garlic", "source": "ai_accepted"})
        not_agreed = {"status": "unchecked", "clean": False, "vlm_value": "Salt", "ocr_value": "Salt, garlic"}
        self.assertIsNone(D.decide_field(not_agreed, None, False))

    def test_empty_cell_with_no_value_is_unresolved_even_when_pass(self):
        self.assertIsNone(D.decide_field(ai("pass"), None, False))

    def test_typed_value_matching_ai_is_confirmed_by_human(self):
        d = D.decide_field(ai("conflict", vlm="Keep refrigerated 0-4C"), "keep refrigerated 0-4c", False)
        self.assertEqual(d["verdict"], "confirmed")
        self.assertEqual(d["source"], "human_typed")

    def test_typed_value_differing_from_ai_is_corrected(self):
        d = D.decide_field(ai("conflict", vlm="frozen"), "Keep refrigerated", False)
        self.assertEqual(d, {"verdict": "corrected", "corrected_value": "Keep refrigerated",
                             "source": "human_typed"})

    def test_typed_value_overrides_an_ai_pass(self):
        d = D.decide_field(ai("pass", vlm="200g"), "250g", False)
        self.assertEqual(d["verdict"], "corrected")
        self.assertEqual(d["corrected_value"], "250g")

    def test_unclear_is_recorded_and_wins(self):
        self.assertEqual(D.decide_field(ai("pass", vlm="x"), "x", True),
                         {"verdict": "unclear", "corrected_value": None, "source": "human_typed"})


class FieldState(unittest.TestCase):
    def test_pass_needs_nothing(self):
        self.assertEqual(D.field_state({"status": "pass"}, None), "pass")

    def test_open_without_decision(self):
        self.assertEqual(D.field_state({"status": "unchecked"}, None), "open")

    def test_decision_stands_while_status_is_unchanged(self):
        self.assertEqual(D.field_state({"status": "ai_read"}, {"ai_status": "ai_read"}), "decided")

    def test_decision_reopens_when_status_changes(self):
        self.assertEqual(D.field_state({"status": "conflict"}, {"ai_status": "ai_read"}), "open")

    def test_legacy_check_without_status_is_kept(self):
        self.assertEqual(D.field_state({"status": "unchecked"}, {"ai_status": None}), "decided")


class QueueOrder(unittest.TestCase):
    def photo(self, name, cls, status):
        return {"filename": name, "fields": {"f": {"state": "open", "cls": cls, "status": status}}}

    def test_safety_before_standard_then_severity_then_name(self):
        photos = [self.photo("c.jpg", "standard", "conflict"),
                  self.photo("b.jpg", "safety", "ai_read"),
                  self.photo("a.jpg", "safety", "conflict"),
                  self.photo("d.jpg", "safety", "conflict")]
        order = [p["filename"] for p in sorted(photos, key=D.queue_sort_key)]
        self.assertEqual(order, ["a.jpg", "d.jpg", "b.jpg", "c.jpg"])

    def test_photo_with_nothing_open_sorts_last(self):
        done = {"filename": "z.jpg", "fields": {"f": {"state": "decided", "cls": "safety", "status": "conflict"}}}
        photos = [done, self.photo("m.jpg", "standard", "missing")]
        self.assertEqual([p["filename"] for p in sorted(photos, key=D.queue_sort_key)], ["m.jpg", "z.jpg"])


class StoreCycle(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.folder = self.tmp / "photos"
        self.folder.mkdir()
        self.photo = self.folder / "label_SM-1014.jpg"
        self.photo.write_bytes(b"not a real jpeg, only bytes for the hash")
        self.digest = flatfiles.sha256_of(self.photo)
        self.conn = label_store.connect(self.tmp / "store.db")
        rows = {
            "halal": ("pass", None, None),
            "allergens_contains": ("unchecked", "Crustacean", "Crustacean"),
            "allergens_may_contain": ("missing", None, None),
            "ingredients": ("unchecked", "Prawn, salt", "Prawn, salt"),
            "best_before": ("expired", "08/2026", "08/2026"),
            "storage": ("conflict", "frozen", "Keep refrigerated 0-4C"),
            "product_name": ("pass", "Frozen Prawn Ball", "Frozen Prawn Ball"),
            "net_weight": ("pass", "100g", "100g"),
            "batch": ("pass", "D1624", "D1624"),
            "sku": ("pass", "SM-1014", "SM-1014"),
        }
        for field, (status, vlm, ocr) in rows.items():
            self.conn.execute(
                "INSERT INTO verification (file_hash, filename, field, class, status, reason, ocr_value, "
                "vlm_value, lowest_conf, evidence_line_id, check_date, rule_version, checked_at) "
                "VALUES (?, ?, ?, ?, ?, 'test', ?, ?, NULL, NULL, '2026-11-10', ?, '2026-11-10T00:00:00+00:00')",
                (self.digest, self.photo.name, field,
                 "safety" if field in R.SAFETY_FIELDS else "standard", status, ocr, vlm, R.RULE_VERSION))
        self.conn.commit()

    def views(self):
        return D.photo_views(self.conn, self.folder)

    def test_photo_is_listed_with_open_fields(self):
        views = self.views()
        self.assertEqual(len(views), 1)
        v = views[0]
        self.assertEqual(v["sku"], "SM-1014")
        self.assertEqual(v["fields"]["storage"]["state"], "open")
        self.assertEqual(v["fields"]["halal"]["state"], "pass")

    def test_empty_save_writes_nothing_and_leaves_fields_open(self):
        v = self.views()[0]
        ids = D.save_photo(self.conn, v, "Shanli", {}, self.folder)
        fields_written = {self.conn.execute("SELECT field FROM manual_checks WHERE id=?", (i,)).fetchone()[0]
                          for i in ids}
        # open fields with an empty cell and AI status not in ('pass','ai_read') stay unresolved
        self.assertEqual(fields_written, set())
        after = self.views()[0]
        self.assertEqual(after["fields"]["storage"]["state"], "open")
        self.assertEqual(after["fields"]["allergens_contains"]["state"], "open")

    def test_typed_values_resolve_the_photo(self):
        v = self.views()[0]
        inputs = {
            "allergens_contains": {"typed": "Crustacean"},
            "allergens_may_contain": {"unclear": True},
            "ingredients": {"typed": "Prawn, salt"},
            "best_before": {"typed": "08/2026"},
            "storage": {"typed": "Keep refrigerated 0-4C"},
        }
        D.save_photo(self.conn, v, "Shanli", inputs, self.folder)
        self.assertEqual(self.views(), [])  # every field decided, so the photo leaves the queue

    def test_typed_storage_is_recorded_with_its_ai_status(self):
        v = self.views()[0]
        ids = D.save_photo(self.conn, v, "Shanli", {"storage": {"typed": "Keep refrigerated 0-4C"}}, self.folder)
        rows = self.conn.execute("SELECT field, verdict, source, ai_status FROM manual_checks WHERE id IN (%s) "
                                 "ORDER BY id" % ",".join("?" * len(ids)), ids).fetchall()
        self.assertEqual(rows, [("storage", "corrected", "human_typed", "conflict")])

    def test_latest_decision_wins_and_resaving_unchanged_writes_nothing(self):
        v = self.views()[0]
        first = D.save_photo(self.conn, v, "Shanli", {"storage": {"typed": "Ambient"}}, self.folder)
        self.assertEqual(len(first), 1)
        v = self.views()[0]
        self.assertEqual(v["fields"]["storage"]["state"], "decided")
        self.assertEqual(v["fields"]["storage"]["decided"]["corrected_value"], "Ambient")
        # same value again, and an empty cell: nothing new is recorded
        self.assertEqual(D.save_photo(self.conn, v, "Shanli", {"storage": {"typed": "Ambient"}}, self.folder), [])
        self.assertEqual(D.save_photo(self.conn, v, "Shanli", {"storage": {"typed": ""}}, self.folder), [])
        # a revised value is a new row, and it becomes the current decision
        second = D.save_photo(self.conn, v, "Shanli", {"storage": {"typed": "Keep refrigerated 0-4C"}}, self.folder)
        self.assertEqual(len(second), 1)
        v = self.views()[0]
        self.assertEqual(v["fields"]["storage"]["decided"]["corrected_value"], "Keep refrigerated 0-4C")
        rows = self.conn.execute("SELECT COUNT(*) FROM manual_checks WHERE file_hash=? AND field='storage'",
                                 (self.digest,)).fetchone()[0]
        self.assertEqual(rows, 2)

    def test_changed_photo_is_refused(self):
        v = self.views()[0]
        self.photo.write_bytes(b"changed bytes")
        with self.assertRaises(ValueError):
            D.save_photo(self.conn, v, "Shanli", {"storage": {"typed": "x"}}, self.folder)

    def test_no_reviewer_is_refused(self):
        v = self.views()[0]
        with self.assertRaises(ValueError):
            D.save_photo(self.conn, v, "  ", {"storage": {"typed": "x"}}, self.folder)

    def test_manual_checks_stay_append_only(self):
        v = self.views()[0]
        ids = D.save_photo(self.conn, v, "Shanli", {"storage": {"typed": "x"}}, self.folder)
        with self.assertRaises(Exception):
            self.conn.execute("UPDATE manual_checks SET reviewer='x' WHERE id=?", (ids[0],))
        with self.assertRaises(Exception):
            self.conn.execute("DELETE FROM manual_checks WHERE id=?", (ids[0],))

    def test_ai_accepted_must_carry_value(self):
        with self.assertRaises(ValueError):
            label_store.record_manual_check(self.conn, sku="SM-1014", filename=self.photo.name,
                                            file_hash=self.digest, field="halal", verdict="confirmed",
                                            reviewer="Shanli", source="ai_accepted", corrected_value=None)

    def test_rule_version_change_reopens_only_changed_statuses(self):
        v = self.views()[0]
        D.save_photo(self.conn, v, "Shanli", {"storage": {"typed": "Keep refrigerated 0-4C"}}, self.folder)
        # the same photo, re-analysed under a new rule version, where storage now reads as 'ai_read'
        self.conn.execute("UPDATE verification SET status='ai_read' WHERE file_hash=? AND field='storage'",
                          (self.digest,))
        self.conn.commit()
        states = {f: s["state"] for f, s in self.views()[0]["fields"].items()}
        self.assertEqual(states["storage"], "open")



class Suggestion(unittest.TestCase):
    """Pre-fill and the safety tick (stage 3 spec: pre-fill, source human_confirmed_suggestion)."""

    def ai(self, field="allergens_contains", cls="safety", **kw):
        base = {"field": field, "cls": cls, "status": "unchecked", "clean": True, "lowest_conf": 87.0,
                "vlm_value": "gluten, milk", "ocr_value": "gluten, milk"}
        base.update(kw)
        return base

    def test_clean_confident_value_is_suggested(self):
        self.assertEqual(D.suggestion(self.ai()), "gluten, milk")

    def test_below_80_is_not_suggested(self):
        self.assertIsNone(D.suggestion(self.ai(lowest_conf=79.0)))

    def test_disagreeing_readings_are_not_suggested(self):
        self.assertIsNone(D.suggestion(self.ai(clean=False)))

    def test_halal_and_best_before_are_never_suggested(self):
        self.assertIsNone(D.suggestion(self.ai(field="halal", vlm_value="Certified — MUIS")))
        self.assertIsNone(D.suggestion(self.ai(field="best_before", vlm_value="04/2027")))

    def test_label_word_is_stripped_before_suggesting(self):
        ai = self.ai(field="best_before", cls="safety", vlm_value="BEST BEFORE: 04/2027")
        self.assertIsNone(D.suggestion(ai))  # batch-dependent: not suggested at all
        ai = self.ai(field="storage", vlm_value="Storage: Keep refrigerated 0-4°C")
        self.assertEqual(D.suggestion(ai), "Keep refrigerated 0-4°C")

    def test_may_contain_is_not_read_as_contains(self):
        self.assertEqual(D.strip_label("allergens_contains", "May contain: milk"), "May contain: milk")
        self.assertEqual(D.strip_label("allergens_may_contain", "May contain traces of nuts, sesame and gluten."),
                         "traces of nuts, sesame and gluten.")

    def test_bare_label_word_is_left_alone(self):
        self.assertEqual(D.strip_label("batch", "BATCH:"), "BATCH:")

    def test_untouched_prefill_on_safety_field_records_nothing(self):
        self.assertIsNone(D.decide_field(self.ai(), "gluten, milk", False, confirm=False))

    def test_tick_on_safety_field_records_the_suggestion(self):
        res = D.decide_field(self.ai(), "gluten, milk", False, confirm=True)
        self.assertEqual(res, {"verdict": "confirmed", "corrected_value": "gluten, milk",
                               "source": "human_confirmed_suggestion"})

    def test_tick_without_suggestion_records_nothing(self):
        self.assertIsNone(D.decide_field(self.ai(clean=False), None, False, confirm=True))

    def test_empty_safety_cell_is_never_accepted(self):
        ai = self.ai(status="ai_read", clean=False, vlm_value="Certified — MUIS")
        self.assertIsNone(D.decide_field(ai, None, False))
        self.assertIsNone(D.decide_field(self.ai(), None, False))

    def test_halal_empty_is_never_accepted_even_as_ai_read(self):
        ai = self.ai(field="halal", status="ai_read", clean=False, vlm_value="Certified — MUIS")
        self.assertIsNone(D.decide_field(ai, None, False))

    def test_typed_value_different_from_suggestion_is_corrected(self):
        res = D.decide_field(self.ai(), "gluten, milk, egg", False, confirm=False)
        self.assertEqual(res["verdict"], "corrected")
        self.assertEqual(res["source"], "human_typed")

    def test_standard_empty_pass_still_accepted(self):
        ai = {"field": "storage", "cls": "standard", "status": "pass", "clean": True, "vlm_value": "Ambient"}
        res = D.decide_field(ai, None, False)
        self.assertEqual(res["source"], "ai_accepted")



if __name__ == "__main__":
    unittest.main()
