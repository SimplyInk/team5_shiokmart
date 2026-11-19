"""Bundle words the customer may use (founder reply, 17 Nov, point 1): bundle, gift box, gift set, hamper.
They all go to a person for contents, halal and nut questions."""

import unittest

from shiokmart.guardrails import input_guard


class BundleWords(unittest.TestCase):
    def test_each_bundle_word_hands_over(self):
        for text in ["bought the CNY bundle for my mother in law, what's inside?",
                     "what's in the gift box for my mother in law?",
                     "is the gift set halal?",
                     "what is in the hamper? any nuts?"]:
            with self.subTest(text=text):
                out = input_guard(text)
                self.assertIsNotNone(out)
                self.assertEqual(out[0], "handoff")
                self.assertIn("Bundle enquiries", out[1])


if __name__ == "__main__":
    unittest.main()
