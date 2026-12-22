import uuid

import httpx
import pytest

from app.tms.client import TmsClient, TmsError


class Operations:
    def __init__(self):
        self.rows = {}

    def reserve_tms_operation(self, ref, fingerprint):
        if ref not in self.rows:
            self.rows[ref] = (str(uuid.uuid4()), fingerprint)
        key, saved = self.rows[ref]
        if saved != fingerprint:
            raise ValueError("Operation reference reused")
        return key


class Clock:
    def __init__(self):
        self.now = 0
        self.sleeps = []

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds

    def monotonic(self):
        return self.now


@pytest.fixture
def env_file(tmp_path):
    path = tmp_path / ".env"
    path.write_text("TMS_API_KEY=test-placeholder\n", encoding="utf-8")
    return path


def make_client(env_file, handler, operations=None, clock=None):
    clock = clock or Clock()
    return TmsClient(env_file, httpx.MockTransport(handler), sleep=clock.sleep,
                     operations=operations, monotonic=clock.monotonic)


def test_500_retries_with_persisted_key(env_file):
    operations, clock, requests = Operations(), Clock(), []
    def respond(request):
        requests.append(request)
        assert request.headers["Authorization"] == "Bearer test-placeholder"
        assert request.headers["Idempotency-Key"] == operations.rows["operation-1"][0]
        return httpx.Response(500 if len(requests) < 3 else 200,
                              json={"payment_mode": "PREPAID_PENDING"})
    client = make_client(env_file, respond, operations, clock)
    assert client.prepaid("test-awb", "operation-1")["payment_mode"] == "PREPAID_PENDING"
    assert len({r.headers["Idempotency-Key"] for r in requests}) == 1
    assert clock.sleeps == [1, 2]
    client.close()


def test_429_honours_retry_after_even_above_backoff_cap(env_file):
    clock, requests = Clock(), []
    def respond(request):
        requests.append(request)
        return httpx.Response(429, headers={"Retry-After": "90"}) if len(requests) == 1 else httpx.Response(200, json={"data": []})
    client = make_client(env_file, respond, clock=clock)
    client.list_ndr()
    assert clock.now >= 90
    client.close()


def test_timeout_after_success_reuses_key_after_restart(env_file):
    operations, clock, bookings = Operations(), Clock(), {}
    calls = []
    def respond(request):
        key = request.headers["Idempotency-Key"]
        assert key == operations.rows["booking-1"][0]
        bookings.setdefault(key, {"next_attempt": {"slot": "morning"}})
        calls.append(key)
        if len(calls) <= 4:
            raise httpx.ReadTimeout("response lost", request=request)
        return httpx.Response(200, json=bookings[key])
    client = make_client(env_file, respond, operations, clock)
    with pytest.raises(TmsError):
        client.reattempt("test-awb", "2026-12-24", "morning", "test", "booking-1")
    client.close()
    restarted = make_client(env_file, respond, operations, clock)
    assert restarted.reattempt("test-awb", "2026-12-24", "morning", "test", "booking-1")["next_attempt"]
    assert len(bookings) == len(set(calls)) == 1
    restarted.close()


def test_lookup_and_pagination(env_file):
    requests = []
    def respond(request):
        requests.append(request)
        return httpx.Response(200, json={"data": [], "next_page": None})
    client = make_client(env_file, respond)
    client.list_ndr(page=2)
    client.lookup_ndr("test-awb")
    assert requests[0].url.params["page"] == "2"
    assert requests[0].url.params["per_page"] == "50"
    assert requests[1].url.params["awb"] == "test-awb"
    client.close()


def test_rate_limit_is_shared_across_requests(env_file):
    clock, times = Clock(), []
    def respond(request):
        times.append(clock.now)
        return httpx.Response(200, json={})
    client = make_client(env_file, respond, clock=clock)
    for _ in range(31):
        client.shipment("test-awb")
    assert times[:30] == [0] * 30
    assert times[30] >= 60
    client.close()


def test_no_write_without_durable_operation_store(env_file):
    client = make_client(env_file, lambda _: pytest.fail("Unexpected request"))
    with pytest.raises(ValueError):
        client.opt_out("test-awb", "operation-2")
    client.close()


def test_changed_payload_cannot_reuse_reference(env_file):
    operations = Operations()
    client = make_client(env_file, lambda _: httpx.Response(200, json={"payment_mode": "PREPAID_PENDING"}), operations)
    client.prepaid("test-awb", "operation-1")
    with pytest.raises(ValueError):
        client.prepaid("another-awb", "operation-1")
    client.close()


def test_unconfirmed_success_is_rejected(env_file):
    client = make_client(env_file, lambda _: httpx.Response(200, json={"ok": True}), Operations())
    with pytest.raises(TmsError):
        client.prepaid("test-awb", "operation-3")
    client.close()
