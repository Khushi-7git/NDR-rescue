import json

import pytest

from app.agent.brands import load_settings
from app.agent.engine import desk_reply, handle, initial, reminder


@pytest.fixture
def brand_config(tmp_path, monkeypatch):
    path = tmp_path / "brands.json"
    path.write_text(json.dumps({
        "default": {"tone": "neutral", "allowed_actions": ["reattempt", "address", "prepaid", "rto"],
                    "languages": ["en", "hi", "hinglish", "ta"]},
        "brands": {"pilot": {"tone": "warm", "allowed_actions": ["reattempt"], "languages": ["ta"]}},
    }), encoding="utf-8")
    monkeypatch.setenv("NDR_BRAND_CONFIG", str(path))
    load_settings.cache_clear()
    yield
    load_settings.cache_clear()


def test_brand_language_and_tone(brand_config):
    language, opener = initial("English", "ADDRESS_ISSUE", "pilot")
    assert language == "ta"
    assert opener.startswith("நன்றி.")


def test_disallowed_action_goes_to_desk(brand_config):
    state = {"status": "active", "step": "confirm", "language": "ta", "brand": "pilot",
             "action": "prepaid", "payload": {}}
    updated, reply = handle(state, "YES", "test", None)
    assert updated["status"] == "desk"
    assert reply.startswith("நன்றி.")


def test_disallowed_options_are_not_offered(brand_config):
    language, opener = initial("English", "COD_NOT_READY", "pilot")
    assert language == "ta"
    assert "ஆன்லைன்" not in opener
    state = {"status": "active", "step": "start", "language": "en", "brand": "pilot"}
    updated, reply = handle(state, "pay online", "test", None)
    assert updated["status"] == "desk"
    assert updated["language"] == "ta"
    assert reply.startswith("நன்றி.")


def test_reminder_and_desk_templates_respect_brand(brand_config):
    state = {"status": "active", "step": "start", "language": "en", "brand": "pilot"}
    updated, reply = reminder(state, False)
    assert updated["language"] == "ta" and reply.startswith("நன்றி.")
    desk = {**state, "status": "desk"}
    assert desk_reply(desk, "address") is None
    assert desk_reply(desk, "date").startswith("நன்றி.")
    assert "முகவரி" not in desk_reply(desk, "start")
