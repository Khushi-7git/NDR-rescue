from datetime import date, datetime, timedelta

import pytest

from app.agent.engine import IST, desk_state, handle, initial, parse_address, parse_slot, reminder
from app.tms.client import TmsError


class FakeTms:
    def __init__(self):
        self.calls = []
        self.fail = False
        self.scheduled = False
        self.serviceable = True

    def shipment(self, awb):
        if self.fail:
            raise TmsError()
        return {"status": "NDR", "opted_out": False,
                "next_attempt": {"date": "existing"} if self.scheduled else None}

    def serviceability(self, pin):
        return {"valid": True, "serviceable": self.serviceable}

    def reattempt(self, awb, **kwargs):
        self.calls.append(("reattempt", kwargs))
        if self.fail:
            raise TmsError()

    def address(self, awb, payload, op):
        self.calls.append(("address", payload, op))

    def prepaid(self, awb, op):
        self.calls.append(("prepaid", op))

    def rto(self, awb, reason, op):
        self.calls.append(("rto", reason, op))

    def opt_out(self, awb, op):
        self.calls.append(("opt_out", op))
        if self.fail:
            raise TmsError()


def start():
    return {"status": "active", "step": "start", "language": "en"}


def available_slot():
    day = datetime.now(IST).date()
    if day.weekday() == 6:
        day += timedelta(days=1)
    return f"{day.isoformat()} morning"


@pytest.mark.parametrize("text,valid", [
    ("2026-12-24 morning", True), ("2026-12-27 evening", False),
    ("2026-12-28 morning", False), ("2026-12-22 afternoon", False),
    ("2026-12-25 afternoon", True), ("2026-12-26", False),
])
def test_dates(text, valid):
    assert bool(parse_slot(text, date(2026, 12, 24))) == valid


def test_address_shape():
    assert parse_address("12 Main | Gate | City | 123456")["pincode"] == "123456"
    assert parse_address("12 Main | City | 123") is None


def test_stop_suppresses_even_desk_and_retries_tms():
    tms = FakeTms()
    tms.fail = True
    state, reply = handle({"status": "desk"}, "STOP", "test-awb", tms)
    assert state["status"] == "stopped" and state["pending_optout"] and reply is None
    assert handle(state, "hello", "test-awb", tms)[1] is None


def test_prepaid_requires_confirmation():
    tms = FakeTms()
    state, reply = handle(start(), "pay online", "test-awb", tms)
    assert state["step"] == "confirm" and not tms.calls
    state, reply = handle(state, "YES", "test-awb", tms)
    assert state["status"] == "resolved" and state["outcome"] == "prepaid"
    assert tms.calls[0][0] == "prepaid" and "confirmed" in reply


def test_lost_write_response_goes_to_desk_after_shipment_read():
    class LostResponse(FakeTms):
        def __init__(self):
            super().__init__()
            self.reads = 0

        def shipment(self, awb):
            self.reads += 1
            return super().shipment(awb)

        def prepaid(self, awb, op):
            super().prepaid(awb, op)
            raise TmsError()

    tms = LostResponse()
    state, _ = handle(start(), "pay online", "test-awb", tms)
    state, reply = handle(state, "YES", "test-awb", tms)
    assert state["status"] == "desk"
    assert state["reconciliation_required"]
    assert tms.reads == 2 and len(tms.calls) == 1
    assert "confirmed your request" not in reply


def test_ending_chat_does_not_write_an_rto():
    tms = FakeTms()
    state, reply = handle(start(), "I don't want to chat", "test-awb", tms)
    assert state["status"] == "ended" and reply
    assert not tms.calls


def test_no_write_for_invalid_pin():
    tms = FakeTms()
    tms.serviceable = False
    state, _ = handle(start(), "wrong address", "test-awb", tms)
    state, reply = handle(state, "12 Main | Gate | City | 123456", "test-awb", tms)
    assert state["step"] == "address" and not tms.calls
    assert "not serviceable" in reply


def test_address_confirmed_and_checked_again():
    tms = FakeTms()
    state, _ = handle(start(), "address", "test-awb", tms)
    state, _ = handle(state, "12 Main | Gate | City | 123456", "test-awb", tms)
    assert not tms.calls
    state, _ = handle(state, "YES", "test-awb", tms)
    assert state["outcome"] == "address" and tms.calls[0][0] == "address"


def test_existing_appointment_is_not_rebooked():
    tms = FakeTms()
    tms.scheduled = True
    state, _ = handle(start(), available_slot(), "test-awb", tms)
    state, _ = handle(state, "YES", "test-awb", tms)
    assert state["status"] == "desk" and not tms.calls


def test_failed_lookup_does_not_bypass_booking_check():
    tms = FakeTms()
    state, _ = handle(start(), available_slot(), "test-awb", tms)
    tms.fail = True
    state, _ = handle(state, "YES", "test-awb", tms)
    assert state["step"] == "retry" and not state.get("write_started")
    tms.fail = False
    tms.scheduled = True
    state, _ = handle(state, "RETRY", "test-awb", tms)
    assert state["status"] == "desk" and not tms.calls


def test_decline_and_cancel():
    tms = FakeTms()
    state, _ = handle(start(), "I never ordered this", "test-awb", tms)
    assert state["action"] == "rto"
    state, _ = handle(state, "NO", "test-awb", tms)
    assert state["step"] == "start" and not tms.calls


def test_language_reminder_and_desk():
    assert initial("Tamil")[0] == "ta"
    state, _ = handle(start(), "पता", "test-awb", FakeTms())
    assert state["language"] == "hi" and state["step"] == "address"
    state, _ = reminder(state, True)
    assert state["status"] == "desk"
    assert desk_state({"status": "stopped"}, False) is None


def test_day_after_tomorrow_is_not_tomorrow():
    assert parse_slot("day after tomorrow evening", date(2026, 12, 21))["date"] == "2026-12-23"
    assert parse_slot("parso subah", date(2026, 12, 21))["date"] == "2026-12-23"


def test_short_pin_is_rejected_and_corrected():
    tms = FakeTms()
    state = {**start(), "city": "Test City"}
    state, _ = handle(state, "House 12, Test Street, landmark Test Gate, 12345", "test-awb", tms)
    assert state["step"] == "address" and state["pin_rejected"]
    state, _ = handle(state, "123456", "test-awb", tms)
    assert state["step"] == "confirm" and state["payload"]["pincode"] == "123456"
    assert not tms.calls
