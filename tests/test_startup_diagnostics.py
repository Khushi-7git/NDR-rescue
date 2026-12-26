import logging
import threading

from fastapi.testclient import TestClient

from app.web.main import create_app


def test_bootstrap_reports_failure_type():
    sensitive_detail = "synthetic-password-and-connection-string"

    class FailingStore:
        def initialize(self):
            raise RuntimeError(sensitive_detail)

    seen = threading.Event()
    records = []

    class Capture(logging.Handler):
        def emit(self, record):
            records.append(record.getMessage())
            seen.set()

    logger = logging.getLogger("app.web.main")
    handler = Capture()
    logger.addHandler(handler)
    try:
        with TestClient(create_app(store=FailingStore(), tms=object())) as client:
            assert seen.wait(3)
            assert client.get("/health/ready").status_code == 503
        assert any("RuntimeError" in message and "retrying" in message for message in records)
        assert all(sensitive_detail not in message for message in records)
    finally:
        logger.removeHandler(handler)


def test_fake_store_startup_reports_ready():
    class ReadyStore:
        def initialize(self):
            pass

        def ping(self):
            pass

    with TestClient(create_app(store=ReadyStore(), tms=object(), start_worker=False)) as client:
        response = client.get("/health/ready")
        assert response.status_code == 200
        assert response.json() == {"ready": True}
