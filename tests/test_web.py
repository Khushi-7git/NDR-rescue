from uuid import uuid4

from fastapi.testclient import TestClient

from app.web.main import create_app
from app.agent.costs import cost_summary


class MemoryStore:
    def __init__(self):
        self.cid = uuid4()
        self.row = {"id": self.cid, "awb": "TEST", "reason": "COD_NOT_READY",
                    "state": {"status": "active", "step": "start", "language": "en"},
                    "messages": []}

    def initialize(self):
        pass

    def conversation(self, cid):
        return self.row if cid == self.cid else None

    def process(self, cid, text, engine, external_id=None, channel_to=None):
        state, reply = engine(self.row["state"], text, self.row["awb"])
        self.row["state"] = state
        self.row["messages"].append({"role": "customer", "body": text})
        if reply:
            self.row["messages"].append({"role": "agent", "body": reply})

    def inbox(self):
        return [self.row]

    def metrics(self):
        return {"total": 1, "resolved": 0, "rescue_actions": 0, "desk": 0,
                "stopped": 0, "channel_sends": 0, "median_hours": None}


def test_chat_and_console():
    store = MemoryStore()
    with TestClient(create_app(store, object(), start_worker=False)) as client:
        assert client.get(f"/chat/{store.cid}").status_code == 200
        result = client.post(f"/chat/{store.cid}/messages",
                             json={"text": "pay online", "message_id": str(uuid4())})
        assert result.status_code == 200
        assert store.row["state"]["step"] == "confirm"
        assert client.get("/console").status_code == 200
        assert client.get(f"/console/{store.cid}").status_code == 200
        assert client.get(f"/chat/{uuid4()}").status_code == 404


def test_unknown_cost_is_not_reported_as_zero(monkeypatch):
    monkeypatch.delenv("PILOT_FIXED_COST_INR", raising=False)
    monkeypatch.setattr("app.agent.costs.dotenv_values", lambda _: {})
    assert cost_summary(0, 1) is None
