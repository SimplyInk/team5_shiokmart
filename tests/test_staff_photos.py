"""Staff preview shows every matched label photo, and the Sources footer lists each photo once."""

import unittest

from shiokmart.data import SourceError
from shiokmart.tools import EnquiryTools, ToolResult


class StaffPhotos(unittest.TestCase):
    def test_grouped_answer_carries_every_matched_photo(self):
        try:
            res = EnquiryTools().product_enquiry_tool("Otah Fish Crackers", True, "allergens")
        except SourceError as exc:
            self.skipTest(f"facts database not reachable: {exc}")
        self.assertEqual(res.outcome, "found")
        self.assertEqual(set(res.image_skus), {"SM-1003", "SM-1012", "SM-1051"})

    def test_footer_lists_each_source_once(self):
        res = ToolResult("found", "x", ["label_SM-1032.jpg", "label_SM-1032.jpg", "label_SM-1056.jpg"])
        self.assertEqual(res.render().count("label_SM-1032.jpg"), 1)


class AgentPhotos(unittest.TestCase):
    def test_every_label_read_in_an_agent_turn_is_listed(self):
        from shiokmart.agent_loop import _photo_skus
        calls = [
            {"tool": "get_label_fact", "result": ToolResult("found", "a", image_sku="SM-1032"), "payload": {}},
            {"tool": "get_label_fact", "result": ToolResult("found", "b", image_sku="SM-1056"), "payload": {}},
            {"tool": "get_label_fact", "result": ToolResult("found", "c", image_sku="SM-1032"), "payload": {}},
        ]
        self.assertEqual(_photo_skus(calls), ["SM-1032", "SM-1056"])


if __name__ == "__main__":
    unittest.main()
