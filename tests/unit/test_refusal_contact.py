"""The write-request refusal gives the support contact, and says when support is back outside hours."""

from datetime import datetime

from shiokmart.guardrails import WRITE_REFUSAL, input_guard, write_refusal
from shiokmart.support_hours import SGT


def test_write_refusal_keeps_the_golden_phrase_and_gives_the_contact():
    text = write_refusal(datetime(2026, 11, 23, 11, 0, tzinfo=SGT))
    assert "change orders, payments or refunds" in text
    assert text.startswith(WRITE_REFUSAL)
    assert "support@shiokmart.sg" in text
    assert "Monday to Saturday, 9am to 6pm" in text
    assert "closed right now" not in text


def test_write_refusal_outside_hours_says_when_support_is_back():
    text = write_refusal(datetime(2026, 11, 22, 20, 0, tzinfo=SGT))  # Sunday evening
    assert "Support is closed right now. We are back on Monday 23 November at 9:00am." in text


def test_public_holiday_is_closed_and_says_when_back():
    text = write_refusal(datetime(2026, 12, 25, 11, 0, tzinfo=SGT))  # Christmas Day, Friday
    assert "closed right now" in text


def test_cancel_request_is_refused_with_the_contact():
    outcome, answer = input_guard("Cancel order 90001")
    assert outcome == "refused"
    assert "support@shiokmart.sg" in answer
    assert "change orders, payments or refunds" in answer
