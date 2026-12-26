from app.agent.classifier import Classifier


def test_grok_chat_completion_request(monkeypatch):
    captured = {}

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": '{"intent":"unknown","confidence":0.2}'}}]}

    def post(url, **kwargs):
        captured["url"] = url
        captured["body"] = kwargs["json"]
        return Response()

    monkeypatch.setattr("app.agent.classifier.httpx.post", post)
    classifier = Classifier()
    classifier.key = "test"
    classifier.model = "grok-4.7"
    result = classifier._ask("Classify this example")
    assert captured["url"] == "https://api.x.ai/v1/chat/completions"
    assert captured["body"]["model"] == "grok-4.7"
    assert captured["body"]["messages"][0]["content"] == "Classify this example"
    assert result == '{"intent":"unknown","confidence":0.2}'
