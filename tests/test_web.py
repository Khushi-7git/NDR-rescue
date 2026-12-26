from uuid import uuid4

from fastapi.testclient import TestClient

from app.web.main import create_app
from app.agent.costs import cost_summary
from app.console.auth import chat_token

class MemoryStore:
    def __init__(self):
        self.cid = uuid4()
        self.row = {"id": self.cid, "awb": "TEST", "reason": "COD_NOT_READY",
                    "state": {"status": "active", "step": "start", "language": "en"},
                    "messages": []}

    def initialize(self):
        pass
    def eval_key(self, cid):
        return None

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


def test_chat_and_console(monkeypatch):
    monkeypatch.setenv("DESK_USER", "desk")
    monkeypatch.setenv("DESK_PASSWORD", "test-password")
    monkeypatch.setenv("CHAT_SECRET", "x" * 40)
    store = MemoryStore()
    with TestClient(create_app(store, object(), start_worker=False)) as client:
        chat = f"/chat/{chat_token(store.cid)}"
        assert client.get(chat).status_code == 200
        result = client.post(f"{chat}/messages",
                             json={"text": "pay online", "message_id": str(uuid4())})
        assert result.status_code == 200
        assert store.row["state"]["step"] == "confirm"
        assert client.get(f"/chat/{store.cid}").status_code == 404
        assert client.get("/console").status_code == 401
        login = ("desk", "test-password")
        assert client.get("/console", auth=login).status_code == 200
        assert client.get(f"/console/{store.cid}", auth=login).status_code == 200
        assert client.get(f"/chat/{chat_token(uuid4())}").status_code == 404


def test_chat_script_is_served():
    with TestClient(create_app(MemoryStore(), object(), start_worker=False)) as client:
        response = client.get("/static/chat.js")
        assert response.status_code == 200
        assert "setInterval(refresh, 3000)" in response.text


def test_unknown_cost_is_not_reported_as_zero(monkeypatch):
    monkeypatch.delenv("PILOT_FIXED_COST_INR", raising=False)
    monkeypatch.setattr("app.agent.costs.dotenv_values", lambda _: {})
    assert cost_summary(0, 1) is None
