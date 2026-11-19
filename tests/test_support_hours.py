"""Support hours and the outside-hours reply (founder reply, 17 Nov, point 5).

Open Monday to Saturday 09:00 to 18:00 Singapore time, closed on public holidays. Outside those hours the
reply says when support is back. The clock is fixed in each test.
"""

import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from shiokmart.support_hours import covered_years, is_open, next_open, suitability_note

SGT = ZoneInfo("Asia/Singapore")


def at(y, m, d, hh, mm=0):
    return datetime(y, m, d, hh, mm, tzinfo=SGT)


class OpeningHours(unittest.TestCase):
    def test_weekday_morning_is_open_and_gives_no_back_date(self):
        self.assertTrue(is_open(at(2026, 11, 19, 10)))
        self.assertNotIn("back on", suitability_note(at(2026, 11, 19, 10)))

    def test_saturday_evening_is_closed_and_says_back_on_monday(self):
        self.assertFalse(is_open(at(2026, 11, 21, 19)))
        self.assertIn("We are back on Monday 23 November at 9:00am.", suitability_note(at(2026, 11, 21, 19)))

    def test_sunday_is_closed(self):
        self.assertFalse(is_open(at(2026, 11, 22, 10)))

    def test_closes_at_six_pm(self):
        self.assertTrue(is_open(at(2026, 11, 19, 17, 59)))
        self.assertFalse(is_open(at(2026, 11, 19, 18, 0)))


class PublicHolidays(unittest.TestCase):
    def test_2027_holiday_is_closed_even_on_a_weekday(self):
        self.assertFalse(is_open(at(2027, 2, 8, 10)))   # conditional substitute, treated as a holiday
        self.assertFalse(is_open(at(2027, 8, 9, 10)))   # National Day

    def test_next_open_skips_christmas_and_sunday(self):
        self.assertEqual(next_open(at(2027, 12, 25, 19)).date().isoformat(), "2027-12-27")

    def test_2026_and_2027_are_covered(self):
        self.assertTrue({2026, 2027} <= covered_years())


if __name__ == "__main__":
    unittest.main()
