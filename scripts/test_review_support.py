"""Evidence matching for the stage 2 review page: which OCR lines back each field."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import review_labels_app as app  # noqa: E402

# SM-1001 OCR lines as shown in the review page (line_no, text, min_conf).
SM1001 = [
    (1, "SHIOK SNACKS", 91.0), (2, "Laksa Instant Noodles (4-pack)", 88.0),
    (3, "NET WEIGHT: 340g", 90.0), (4, "INGREDIENTS:", 93.0),
    (5, "Noodles (wheat), laksa paste (dried shrimp, coconut", 85.0),
    (6, "milk, chilli), oi", 42.0), (7, "ALLERGEN INFO: Contains gluten, crustacean", 89.0),
    (8, "May contain traces of nuts, sesame and gluten.", 87.0),
    (9, "BEST BEFORE: 06/2027", 95.0), (10, "BATCH: A3579 | SKU SM-1001", 90.0),
    (11, "Storage: Store in cool dry place", 88.0),
    (12, "Manufactured for: ShiokMart Pte Ltd, 71 Ubi Rd 1, Singapore 408732", 86.0),
]


class SupportLineTests(unittest.TestCase):
    def nums(self, field):
        return [n for n, _, _ in app.support_lines(field, SM1001)]

    def test_ingredients_run_until_next_section(self):
        self.assertEqual(self.nums("ingredients"), [4, 5, 6])

    def test_low_confidence_word_shows_in_lowest_conf(self):
        self.assertEqual(app.lowest_conf(app.support_lines("ingredients", SM1001)), 42.0)

    def test_expiry_points_at_best_before_line(self):
        self.assertEqual(self.nums("expiry"), [9])

    def test_allergens_point_at_allergen_lines(self):
        self.assertEqual(self.nums("allergens"), [7, 8])

    def test_storage_points_at_storage_line(self):
        self.assertEqual(self.nums("storage"), [11])

    def test_halal_has_no_text_support_on_this_photo(self):
        self.assertEqual(self.nums("halal"), [])
        self.assertIsNone(app.lowest_conf([]))


if __name__ == "__main__":
    unittest.main()
