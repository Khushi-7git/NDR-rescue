from contextlib import nullcontext

from app.worker.poller import Poller


class Feed:
    def __init__(self):
        self.pages = []

    def list_ndr(self, page):
        self.pages.append(page)
        event = {"ndr_id": "test-1", "payment_mode": "COD", "customer": {}}
        if page == 1:
            return {"data": [event], "next_page": 2}
        return {"data": [event, {**event, "ndr_id": "test-2"}], "next_page": None}


class MemoryStore:
    def __init__(self):
        self.events = {}

    def pending_optouts(self):
        return []

    def reminders(self):
        pass

    def known_events(self, ids):
        return set(ids) & self.events.keys()

    def connection(self):
        return nullcontext(object())

    def ingest(self, event, reply, lang, destination, conn):
        self.events.setdefault(event["ndr_id"], event)


def test_poll_pages_and_deduplicate(monkeypatch):
    monkeypatch.setattr("app.worker.poller.TwilioChannel.configured", lambda *args: None)
    store, feed = MemoryStore(), Feed()
    poller = Poller(store, feed)
    poller.poll()
    poller.poll()
    assert feed.pages == [1, 2, 1, 2]
    assert set(store.events) == {"test-1", "test-2"}


def test_new_ndr_gets_reason_and_language_opener(monkeypatch):
    monkeypatch.setattr("app.worker.poller.TwilioChannel.configured", lambda *args: None)

    class AddressFeed:
        def list_ndr(self, page):
            return {"data": [{
                "ndr_id": "test-address",
                "payment_mode": "COD",
                "reason_code": "ADDRESS_ISSUE",
                "customer": {"preferred_language": "hi"},
            }], "next_page": None}

    class RecordingStore(MemoryStore):
        def ingest(self, event, reply, lang, destination, conn):
            self.events[event["ndr_id"]] = (lang, reply)

    store = RecordingStore()
    poller = Poller(store, AddressFeed())
    poller.poll()
    poller.poll()
    assert store.events == {
        "test-address": ("hi", "डिलीवरी का पता ढूँढने में परेशानी हुई। कृपया सही पता भेजें।")
    }
