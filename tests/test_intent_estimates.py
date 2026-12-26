import pytest

from app.agent.classifier import Classifier
from app.agent.engine import IntentEstimate, handle, intent


def test_rules_take_precedence():
    def unexpected_call(text):
        pytest.fail("Rules already recognized the intent")

    assert intent("pay online", unexpected_call) == "payment"


def test_uncertain_estimate_does_not_choose_an_action():
    assert intent("cash is hard", lambda _: IntentEstimate("payment", 0.6)) == "unknown"
    assert intent("cash is hard", lambda _: IntentEstimate("payment", 0.9)) == "payment"


@pytest.mark.parametrize(("content", "expected"), [
    ('{"intent":"SWITCH_TO_PREPAID","confidence":0.91}', IntentEstimate("payment", 0.91)),
    ('{"intent":"SWITCH_TO_PREPAID","confidence":2}', IntentEstimate()),
    ('{"intent":"other","confidence":0.9}', IntentEstimate()),
    ('invalid', IntentEstimate()),
])
def test_model_estimate(monkeypatch, content, expected):
    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": content}}]}

    monkeypatch.setattr("app.agent.classifier.httpx.post", lambda *args, **kwargs: Response())
    classifier = Classifier()
    classifier.key = "test"
    classifier.model = "test"
    assert classifier("cash is hard") == expected
    assert classifier.calls == 1


@pytest.mark.parametrize("text", ["यह सेवा बेकार है", "உங்கள் சேவை பயனற்றது"])
def test_polite_close_for_general_abuse(text):
    state, reply = handle({"status": "active", "step": "start", "language": "en"}, text, "test", None)
    assert state["status"] == "ended"
    assert reply
