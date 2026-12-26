import pytest

from app.agent.engine import confirmation_answer, handle
from app.agent.language import classify_language


@pytest.mark.parametrize(("text", "language"), [
    ("Please change the delivery date", "en"),
    ("मुझे सुबह डिलीवरी चाहिए", "hi"),
    ("Kal subah delivery chahiye", "hinglish"),
    ("நாளை காலை டெலிவரி வேண்டும்", "ta"),
])
def test_local_language_detection(text, language):
    result = classify_language(text)
    assert result.language == language
    assert 0.65 <= result.confidence <= 1


def test_unclear_asks_once_then_goes_to_desk():
    state = {"status": "active", "step": "start", "language": "en"}
    state, reply = handle(state, "xyz", "test", None)
    assert state["clarification_asked"] and reply
    state, reply = handle(state, "zzz", "test", None)
    assert state["status"] == "desk"


def test_language_choice_clears_clarification():
    state = {"status": "active", "step": "start", "language": "en"}
    state, _ = handle(state, "xyz", "test", None)
    state, _ = handle(state, "Tamil", "test", None)
    assert state["language"] == "ta"
    assert not state.get("clarification_asked")


@pytest.mark.parametrize("text", ["Yes, please confirm", "Haan, theek hai", "ஆம், உறுதி செய்கிறேன்"])
def test_explicit_confirmation_with_extra_words(text):
    assert confirmation_answer(text) == "yes"


def test_qualified_confirmation_is_not_a_write():
    assert confirmation_answer("Yes, but no") is None
