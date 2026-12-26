"""Dellivery sandbox transport. All TMS requests go through this module."""
import hashlib
import json
import logging
import threading
import time
from collections import deque
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import quote
import os
import httpx
from dotenv import dotenv_values

BASE_URL = "https://d2fx6o52qv8n2b.cloudfront.net"
logging.getLogger("httpx").disabled = True
logging.getLogger("httpcore").disabled = True


class TmsError(Exception):
    """A request could not be confirmed by the TMS."""


class TmsClient:
    def __init__(self, env_file=None, transport=None, sleep=time.sleep, operations=None,
                 monotonic=time.monotonic, wall_time=time.time, api_key=None):
        path = Path(env_file) if env_file else Path(__file__).resolve().parents[2] / ".env"
        key = api_key or dotenv_values(path).get("TMS_API_KEY") or os.getenv("TMS_API_KEY")
        if not key:
            raise TmsError("TMS_API_KEY is missing")
        self._key = key
        self._operations = operations
        self._http = httpx.Client(
            base_url=BASE_URL,
            timeout=20,
            transport=transport,
        )
        self._sleep = sleep
        self._now = monotonic
        self._wall_time = wall_time
        self._requests = deque()
        self._poll_requests = deque()
        self._lock = threading.Lock()
        self._not_before = 0.0

    def _wait_for_slot(self, polling=False):
        while True:
            with self._lock:
                now = self._now()
                delay = self._not_before - now if now < self._not_before else self._rate_slot(now, polling)
                if delay is None:
                    return
            self._sleep(max(delay, 0.01))

    def _rate_slot(self, now, polling):
        while self._requests and now - self._requests[0] >= 60:
            self._requests.popleft()
        while self._poll_requests and now - self._poll_requests[0] >= 60:
            self._poll_requests.popleft()
        if len(self._requests) < 30 and (not polling or len(self._poll_requests) < 20):
            self._requests.append(now)
            if polling:
                self._poll_requests.append(now)
            return None
        delays = []
        if len(self._requests) >= 30:
            delays.append(60 - (now - self._requests[0]))
        if polling and len(self._poll_requests) >= 20:
            delays.append(60 - (now - self._poll_requests[0]))
        return max(delays)

    def close(self):
        self._http.close()

    def _request(self, method, path, *, params=None, body=None, operation_id=None):
        headers = {"Authorization": f"Bearer {self._key}"}
        if method != "GET":
            if not operation_id or self._operations is None:
                raise ValueError("A durable operation store and reference are required")
            content = json.dumps([method, path, body], sort_keys=True, separators=(",", ":"))
            fingerprint = hashlib.sha256(content.encode()).hexdigest()
            headers["Idempotency-Key"] = self._operations.reserve_tms_operation(operation_id, fingerprint)
        for attempt in range(4):
            self._wait_for_slot(polling=path == "/v1/ndr")
            try:
                response = self._http.request(method, path, params=params, json=body, headers=headers)
            except httpx.TransportError:
                response = None
            if response is not None and response.is_success:
                try:
                    return response.json()
                except ValueError:
                    raise TmsError("TMS returned an unreadable response") from None
            retry = response is None or response.status_code == 429 or response.status_code >= 500
            delay = min(2 ** attempt, 8)
            if response is not None and response.status_code == 429:
                try:
                    retry_after = float(response.headers.get("Retry-After", delay))
                except ValueError:
                    try:
                        retry_after = parsedate_to_datetime(response.headers["Retry-After"]).timestamp() - self._wall_time()
                    except (KeyError, ValueError, TypeError, OverflowError):
                        retry_after = delay
                delay = max(delay, retry_after)
                with self._lock:
                    self._not_before = max(self._not_before, self._now() + delay)
            if not retry or attempt == 3:
                raise TmsError("TMS did not confirm the request") from None
            if response is None or response.status_code != 429:
                self._sleep(delay)

    def list_ndr(self, status="open", page=1):
        return self._request("GET", "/v1/ndr", params={"status": status, "page": page, "per_page": 50})

    def lookup_ndr(self, awb):
        return self._request("GET", "/v1/ndr", params={"awb": str(awb), "page": 1, "per_page": 50})

    def shipment(self, awb):
        return self._request("GET", f"/v1/shipments/{quote(str(awb), safe='')}")

    def serviceability(self, pincode):
        return self._request("GET", f"/v1/pincodes/{quote(str(pincode), safe='')}")

    def _write(self, awb, action, body, operation_id):
        if not operation_id:
            raise ValueError("A stable operation ID is required")
        return self._request("POST", f"/v1/shipments/{quote(str(awb), safe='')}/{action}",
                             body=body, operation_id=operation_id)

    def reattempt(self, awb, date, slot, note, operation_id):
        result = self._write(awb, "reattempt", {"date": date, "slot": slot, "note": note}, operation_id)
        if not isinstance(result, dict) or not result.get("next_attempt"):
            raise TmsError("TMS did not confirm the re-attempt")
        return result

    def address(self, awb, address, operation_id):
        result = self._write(awb, "address", address, operation_id)
        confirmed = result.get("address") if isinstance(result, dict) else None
        if not isinstance(confirmed, dict) or any(confirmed.get(k) != v for k, v in address.items()):
            raise TmsError("TMS did not confirm the address")
        return result

    def prepaid(self, awb, operation_id):
        result = self._write(awb, "payment-mode", {"mode": "prepaid"}, operation_id)
        if not isinstance(result, dict) or result.get("payment_mode") != "PREPAID_PENDING":
            raise TmsError("TMS did not confirm the payment switch")
        return result

    def rto(self, awb, reason, operation_id):
        result = self._write(awb, "rto", {"reason": reason}, operation_id)
        if not isinstance(result, dict) or result.get("status") != "RTO_CONFIRMED":
            raise TmsError("TMS did not confirm the return")
        return result

    def opt_out(self, awb, operation_id):
        result = self._write(awb, "opt-out", {}, operation_id)
        if not isinstance(result, dict) or result.get("opted_out") is not True:
            raise TmsError("TMS did not confirm the opt-out")
        return result

    def create_sandbox_ndr(self, reason_code, language, customer_name, operation_id):
        if not operation_id:
            raise ValueError("A stable operation ID is required")
        return self._request("POST", "/v1/sandbox/ndr", body={
            "reason_code": reason_code, "language": language, "customer_name": customer_name,
        }, operation_id=operation_id)
