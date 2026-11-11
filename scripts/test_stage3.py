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
    """One Human cell (11 Nov 2026): empty = unclear; a value is recorded as typed, or as a confirmed
    suggestion when it equals the pre-fill."""

    def test_empty_cell_is_unclear(self):
        self.assertEqual(D.decide_field(ai("unchecked", vlm="gluten, milk"), "")["verdict"], "unclear")
        self.assertEqual(D.decide_field(ai("conflict", vlm="x"), None)["verdict"], "unclear")

    def test_value_equal_to_the_suggestion_is_a_confirmed_suggestion(self):
        d = D.decide_field({"field": "allergens_contains", "cls": "safety", "status": "unchecked", "clean": True,
                            "lowest_conf": 90.0, "vlm_value": "gluten, milk", "ocr_value": "gluten, milk"},
                           "gluten, milk")
        self.assertEqual(d, {"verdict": "confirmed", "corrected_value": "gluten, milk",
                             "source": "human_confirmed_suggestion"})

    def test_value_equal_to_the_ai_value_is_confirmed(self):
        # The pre-fill is the AI value with its label removed, so a value equal to it counts as the suggestion.
        d = D.decide_field(ai("conflict", vlm="Keep refrigerated 0-4C"), "keep refrigerated 0-4c")
        self.assertEqual((d["verdict"], d["source"]), ("confirmed", "human_confirmed_suggestion"))

    def test_value_differing_from_the_ai_is_corrected(self):
        d = D.decide_field(ai("conflict", vlm="Keep refrigerated 0-4C"), "Keep frozen")
        self.assertEqual((d["verdict"], d["source"]), ("corrected", "human_typed"))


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

    def test_empty_save_records_open_fields_as_unclear(self):
        v = self.views()[0]
        ids = D.save_photo(self.conn, v, "Shanli", {}, self.folder)
        rows = dict(self.conn.execute(
            "SELECT field, verdict FROM manual_checks WHERE id IN (%s)" % ",".join("?" * len(ids)), ids).fetchall())
        # passed fields are not recorded; every open field is unclear
        self.assertNotIn("halal", rows)
        self.assertEqual(rows.get("storage"), "unclear")
        self.assertEqual(rows.get("allergens_contains"), "unclear")
        after = self.views()[0]
        self.assertEqual(after["fields"]["storage"]["state"], "open")  # unclear stays in the queue

    def test_empty_save_does_not_overwrite_an_earlier_unclear(self):
        v = self.views()[0]
        D.save_photo(self.conn, v, "Shanli", {}, self.folder)
        v = self.views()[0]
        self.assertEqual(D.save_photo(self.conn, v, "Shanli", {}, self.folder), [])

    def test_typed_values_are_recorded_and_the_rest_stay_unclear(self):
        v = self.views()[0]
        inputs = {"allergens_contains": "Crustacean", "allergens_may_contain": "",
                  "ingredients": "Prawn, salt", "best_before": "08/2026", "storage": "Keep refrigerated 0-4C"}
        D.save_photo(self.conn, v, "Shanli", inputs, self.folder)
        remaining = self.views()
        self.assertEqual(len(remaining), 1)  # the empty field is unclear, so the photo stays in the queue
        self.assertEqual(remaining[0]["fields"]["allergens_may_contain"]["decided"]["verdict"], "unclear")

    def test_typed_storage_is_recorded_with_its_ai_status(self):
        v = self.views()[0]
        ids = D.save_photo(self.conn, v, "Shanli", {"storage": "Keep refrigerated 0-4C"}, self.folder)
        rows = self.conn.execute("SELECT field, verdict, source, ai_status FROM manual_checks WHERE id IN (%s) "
                                 "AND field='storage' ORDER BY id" % ",".join("?" * len(ids)), ids).fetchall()
        self.assertEqual(rows, [("storage", "corrected", "human_typed", "conflict")])

    def storage_rows(self, ids):
        return self.conn.execute("SELECT COUNT(*) FROM manual_checks WHERE id IN (%s) AND field='storage'"
                                 % ",".join("?" * len(ids)), ids).fetchone()[0] if ids else 0

    def test_latest_decision_wins_and_resaving_unchanged_writes_nothing(self):
        v = self.views()[0]
        first = D.save_photo(self.conn, v, "Shanli", {"storage": "Ambient"}, self.folder)
        self.assertEqual(self.storage_rows(first), 1)
        v = self.views()[0]
        self.assertEqual(v["fields"]["storage"]["state"], "decided")
        self.assertEqual(v["fields"]["storage"]["decided"]["corrected_value"], "Ambient")
        # the same value again: nothing new is recorded for storage
        self.assertEqual(self.storage_rows(D.save_photo(self.conn, v, "Shanli", {"storage": "Ambient"}, self.folder)), 0)
        # a revised value is a new row, and it becomes the current decision
        second = D.save_photo(self.conn, v, "Shanli", {"storage": "Keep refrigerated 0-4C"}, self.folder)
        self.assertEqual(self.storage_rows(second), 1)
        v = self.views()[0]
        self.assertEqual(v["fields"]["storage"]["decided"]["corrected_value"], "Keep refrigerated 0-4C")
        # clearing the cell records unclear: the cell shows what was saved, so emptying it is a change
        third = D.save_photo(self.conn, v, "Shanli", {"storage": ""}, self.folder)
        self.assertEqual(self.storage_rows(third), 1)
        self.assertEqual(self.views()[0]["fields"]["storage"]["decided"]["verdict"], "unclear")
        rows = self.conn.execute("SELECT COUNT(*) FROM manual_checks WHERE file_hash=? AND field='storage'",
                                 (self.digest,)).fetchone()[0]
        self.assertEqual(rows, 3)

    def test_legacy_check_without_value_reopens_the_field(self):
        self.conn.execute("INSERT INTO manual_checks (sku, filename, file_hash, field, verdict, reviewer, decided_at, "
                          "source, ai_status) VALUES ('SM-1014', ?, ?, 'storage', 'confirmed', 'Shanli', "
                          "'2026-11-09T04:00:00+00:00', NULL, 'conflict')", (self.photo.name, self.digest))
        self.conn.commit()
        self.assertEqual(self.views()[0]["fields"]["storage"]["state"], "open")

    def test_each_field_shows_its_latest_result_across_rule_versions(self):
        self.conn.execute("INSERT INTO verification (file_hash, filename, field, class, status, reason, ocr_value, "
                          "vlm_value, lowest_conf, evidence_line_id, check_date, rule_version, checked_at) "
                          "VALUES (?, ?, 'ingredients', 'safety', 'conflict', 'newer', 'x', 'y', NULL, NULL, "
                          "'2026-11-10', '2026-11-11.9', '2026-11-11T12:00:00+00:00')", (self.digest, self.photo.name))
        self.conn.commit()
        v = self.views()[0]
        self.assertEqual(v["fields"]["ingredients"]["status"], "conflict")
        self.assertEqual(v["fields"]["ingredients"]["rule_version"], "2026-11-11.9")
        self.assertEqual(v["fields"]["storage"]["rule_version"], R.RULE_VERSION)

    def test_history_keeps_every_change_newest_first(self):
        v = self.views()[0]
        D.save_photo(self.conn, v, "Shanli", {"storage": "Ambient"}, self.folder)
        v = self.views()[0]
        D.save_photo(self.conn, v, "Shanli", {"storage": "Keep refrigerated 0-4C"}, self.folder)
        history = self.views()[0]["history"]["storage"]
        self.assertEqual([h["corrected_value"] for h in history], ["Keep refrigerated 0-4C", "Ambient"])
        self.assertTrue(all(h["decided_at"] for h in history))

    def test_decision_records_its_rule_version_and_readings_fingerprint(self):
        v = self.views()[0]
        ids = D.save_photo(self.conn, v, "Shanli", {"storage": "Keep refrigerated 0-4C"}, self.folder)
        row = self.conn.execute("SELECT rule_version, readings_hash FROM manual_checks WHERE id=?", (ids[0],)).fetchone()
        self.assertEqual(row[0], R.RULE_VERSION)
        self.assertTrue(row[1] and len(row[1]) == 16)

    def test_same_readings_keep_the_decision(self):
        v = self.views()[0]
        D.save_photo(self.conn, v, "Shanli", {"storage": "Keep refrigerated 0-4C"}, self.folder)
        self.assertEqual(self.views()[0]["fields"]["storage"]["state"], "decided")

    def test_changed_readings_reopen_the_decision_even_when_the_status_is_the_same(self):
        v = self.views()[0]
        D.save_photo(self.conn, v, "Shanli", {"storage": "Keep refrigerated 0-4C"}, self.folder)
        self.conn.execute("UPDATE verification SET ocr_value='Keep frozen -18C' WHERE file_hash=? AND field='storage' "
                          "AND rule_version=?", (self.digest, R.RULE_VERSION))
        self.conn.commit()
        after = self.views()[0]["fields"]["storage"]
        self.assertEqual(after["status"], "conflict")  # same status as at decision time
        self.assertEqual(after["state"], "open")

    def test_check_without_a_fingerprint_keeps_the_status_rule(self):
        self.conn.execute("INSERT INTO manual_checks (sku, filename, file_hash, field, verdict, corrected_value, "
                          "reviewer, decided_at, source, ai_status) VALUES ('SM-1014', ?, ?, 'storage', 'corrected', "
                          "'Keep refrigerated 0-4C', 'Shanli', '2026-11-09T04:00:00+00:00', 'human_typed', 'conflict')",
                          (self.photo.name, self.digest))
        self.conn.commit()
        self.conn.execute("UPDATE verification SET ocr_value='changed text' WHERE file_hash=? AND field='storage' "
                          "AND rule_version=?", (self.digest, R.RULE_VERSION))
        self.conn.commit()
        self.assertEqual(self.views()[0]["fields"]["storage"]["state"], "decided")

    def test_changed_photo_is_refused(self):
        v = self.views()[0]
        self.photo.write_bytes(b"changed bytes")
        with self.assertRaises(ValueError):
            D.save_photo(self.conn, v, "Shanli", {"storage": "x"}, self.folder)

    def test_no_reviewer_is_refused(self):
        v = self.views()[0]
        with self.assertRaises(ValueError):
            D.save_photo(self.conn, v, "  ", {"storage": "x"}, self.folder)

    def test_manual_checks_stay_append_only(self):
        v = self.views()[0]
        ids = D.save_photo(self.conn, v, "Shanli", {"storage": "x"}, self.folder)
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
        D.save_photo(self.conn, v, "Shanli", {"storage": "Keep refrigerated 0-4C"}, self.folder)
        # the same photo, re-analysed under a new rule version, where storage now reads as 'ai_read'
        self.conn.execute("UPDATE verification SET status='ai_read' WHERE file_hash=? AND field='storage'",
                          (self.digest,))
        self.conn.commit()
        states = {f: s["state"] for f, s in self.views()[0]["fields"].items()}
        self.assertEqual(states["storage"], "open")



class Suggestion(unittest.TestCase):
    """Best-effort pre-fill for every field (11 Nov 2026). Every safety field needs a tick; a standard
    field is recorded on Save only when untouched and exact."""

    def ai(self, field="allergens_contains", cls="safety", **kw):
        base = {"field": field, "cls": cls, "status": "unchecked", "clean": True, "lowest_conf": 87.0,
                "vlm_value": "gluten, milk", "ocr_value": "gluten, milk"}
        base.update(kw)
        return base

    def test_agreeing_confident_value_is_suggested_and_exact(self):
        info = D.suggestion_info(self.ai())
        self.assertEqual(info["value"], "gluten, milk")
        self.assertTrue(info["exact"])

    def test_below_80_is_suggested_but_not_exact(self):
        info = D.suggestion_info(self.ai(lowest_conf=79.0))
        self.assertEqual(info["value"], "gluten, milk")
        self.assertFalse(info["exact"])

    def test_disagreeing_readings_are_suggested_but_not_exact(self):
        self.assertFalse(D.suggestion_info(self.ai(clean=False))["exact"])

    def test_vlm_word_missing_from_ocr_is_listed(self):
        info = D.suggestion_info(self.ai(vlm_value="gluten, milk, egg", ocr_value="gluten, milk"))
        self.assertEqual(info["missing"], ["egg"])
        self.assertFalse(info["exact"])

    def test_list_pre_fill_keeps_the_bigger_set_and_flags_the_extra_item(self):
        info = D.suggestion_info(self.ai(field="ingredients", vlm_value="Wheat flour, sugar",
                                         ocr_value="Ingredients: Wheat flour, sugar, egg"))
        self.assertEqual(info["value"], "Wheat flour, sugar, egg")
        self.assertIn("egg", info["missing"])
        self.assertFalse(info["exact"])

    def test_list_item_only_the_vlm_has_is_kept_and_flagged(self):
        info = D.suggestion_info(self.ai(vlm_value="gluten, milk, egg", ocr_value="gluten, milk"))
        self.assertEqual(info["value"], "gluten, milk, egg")
        self.assertIn("egg", info["missing"])

    def test_label_words_are_not_differences(self):
        for field, vlm, ocr in [("batch", "A5196", "BATCH: A5196 | SKU ‘SM-1004"),
                                ("storage", "Storage: Keep refrigerated 0-4°C", "Keep refrigerated 0-4°C"),
                                ("net_weight", "NET WEIGHT: 350g", "NET WEIGHT: 350g")]:
            info = D.suggestion_info(self.ai(field=field, cls="standard", vlm_value=vlm, ocr_value=ocr))
            self.assertEqual(info["missing"], [], field)
        self.assertEqual(D.suggestion_info(self.ai(field="batch", cls="standard", vlm_value="A5196",
                                                   ocr_value="BATCH: A5196 | SKU ‘SM-1004"))["value"], "A5196")

    def test_single_value_keeps_vlm_wording(self):
        info = D.suggestion_info(self.ai(field="net_weight", cls="standard", vlm_value="350g", ocr_value="350 g"))
        self.assertEqual(info["value"], "350g")
        self.assertEqual(info["missing"], [])

    def test_misread_allergen_spelling_is_flagged_not_pre_filled(self):
        info = D.suggestion_info(self.ai(field="allergens_may_contain", clean=False,
                                         vlm_value="May contain traces of nuts, sesame and gluten.",
                                         ocr_value="traces of nuts, sesarne and gluten"))
        self.assertNotIn("sesarne", info["value"])
        self.assertIn("sesarne", info["missing"])
        self.assertFalse(info["exact"])

    def test_a_different_allergen_is_still_added_to_the_list(self):
        info = D.suggestion_info(self.ai(field="allergens_contains", clean=False,
                                         vlm_value="gluten, milk", ocr_value="gluten, milk, egg"))
        self.assertEqual(info["value"], "gluten, milk, egg")

    def test_qualifier_is_not_a_second_allergen(self):
        info = D.suggestion_info(self.ai(field="allergens_may_contain", clean=True,
                                         vlm_value="nuts, sesame, and gluten",
                                         ocr_value="traces of nuts, sesame and gluten"))
        self.assertEqual(info["value"], "traces of nuts, sesame, gluten")
        self.assertEqual(info["missing"], [])
        self.assertTrue(info["exact"])

    def test_no_halal_mark_is_suggested_as_no_certification_and_never_exact(self):
        info = D.suggestion_info({"field": "halal", "cls": "safety", "status": "missing", "clean": False,
                                  "vlm_value": None, "ocr_value": None, "lowest_conf": None})
        self.assertEqual(info["value"], "No halal certification on label")
        self.assertFalse(info["exact"])

    def test_halal_and_best_before_are_pre_filled_too(self):
        self.assertEqual(D.suggestion(self.ai(field="halal", vlm_value="Certified — MUIS")), "Certified — MUIS")
        self.assertEqual(D.suggestion(self.ai(field="best_before", vlm_value="BEST BEFORE: 04/2027")), "04/2027")

    def test_label_word_is_stripped_before_suggesting(self):
        self.assertEqual(D.suggestion(self.ai(field="storage", vlm_value="Storage: Keep refrigerated 0-4°C")),
                         "Keep refrigerated 0-4°C")

    def test_may_contain_is_not_read_as_contains(self):
        self.assertEqual(D.strip_label("allergens_contains", "May contain: milk"), "May contain: milk")
        self.assertEqual(D.strip_label("allergens_may_contain", "May contain traces of nuts, sesame and gluten."),
                         "traces of nuts, sesame and gluten.")

    def test_label_stripped_whatever_the_case_spacing_or_punctuation(self):
        for raw in ["NET WEIGHT: 350g", "net  weight: 350g", "Net-Weight: 350g", "NET\nWEIGHT: 350g",
                    "net_weight 350g", "Net weight 350g"]:
            self.assertEqual(D.strip_label("net_weight", raw), "350g", raw)
        self.assertEqual(D.strip_label("best_before", "BEST-BEFORE: 04/2027"), "04/2027")
        self.assertEqual(D.strip_label("storage", "STORAGE: Keep refrigerated"), "Keep refrigerated")

    def test_batch_label_variants_are_stripped(self):
        for raw in ["batch no. A5196", "BATCH NO: A5196", "Batch Number A5196", "batch: A5196", "LOT NO A5196"]:
            self.assertEqual(D.strip_label("batch", raw), "A5196", raw)

    def test_label_word_inside_the_value_is_not_removed(self):
        self.assertEqual(D.strip_label("storage", "Keep refrigerated, store in fridge"),
                         "Keep refrigerated, store in fridge")

    def test_bare_label_word_is_left_alone(self):
        self.assertEqual(D.strip_label("batch", "BATCH:"), "BATCH:")


