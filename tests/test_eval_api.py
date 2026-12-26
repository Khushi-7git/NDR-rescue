import uuid

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.tms.client import TmsError
from app.web import eval_api


class FakeTms:
    def __init__(self, api_key=None, operations=None):
        self.key = api_key

    def lookup_ndr(self, awb):
        if awb == "down":
            raise TmsError()
        return {"data": [{"ndr_id": self.key + awb, "awb": awb,
                          "reason_code": "ADDRESS_ISSUE",
                          "customer": {"preferred_language": "en"}}]}


class FakeStore:
    def __init__(self):
        self.ndr, self.keys = {}, {}

    def ingest(self, event, opener, lang, scope=""):
        self.ndr.setdefault(event["ndr_id"], uuid.uuid4())

    def find_by_ndr(self, ndr_id):
        return self.ndr.get(ndr_id)

    def save_eval_key(self, cid, token):
        self.keys[cid] = token

    def eval_key(self, cid):
        return self.keys.get(cid)


def fake_receive(store, tms, cid, text, message_id):
    return {"reply": None if text == "STOP" else f"{tms.key}:{text}"}


def test_eval_endpoints(monkeypatch):
    monkeypatch.setenv("CHAT_SECRET", "x" * 40)
    monkeypatch.setattr(eval_api, "TmsClient", FakeTms)
    monkeypatch.setattr(eval_api, "receive", fake_receive)
    monkeypatch.setattr(eval_api, "initial", lambda language, reason: ("en", f"opener {reason}"))

    store = FakeStore()
    app = FastAPI()
    app.include_router(eval_api.eval_router(store, eval_api.TmsClients(store)))
    client = TestClient(app)

    ids = {}
    for key in ("keyA", "keyB"):
        r = client.post("/api/eval/conversations", json={"awb": "A1", "tms_api_key": key})
        assert r.status_code == 200, r.text
        assert r.json()["messages"] == [{"text": "opener ADDRESS_ISSUE"}]
        ids[key] = r.json()["conversation_id"]

    for key, cid in ids.items():
        url = f"/api/eval/conversations/{cid}/messages"
        assert client.post(url, json={"text": "hi"}).json() == {"messages": [{"text": f"{key}:hi"}]}
        assert client.post(url, json={"text": "STOP"}).json() == {"messages": []}

    assert not any("keyA" in token for token in store.keys.values())
    missing = f"/api/eval/conversations/{uuid.uuid4()}/messages"
    assert client.post(missing, json={"text": "hi"}).status_code == 404
    down = {"awb": "down", "tms_api_key": "keyA"}
    assert client.post("/api/eval/conversations", json=down).status_code == 502