import pytest

from app.agent.engine import OPENERS, handle, initial, validate_transition


@pytest.mark.parametrize("language", ["en", "hi", "hinglish", "ta"])
@pytest.mark.parametrize("reason", list(OPENERS["en"]))
def test_reason_openers(language, reason):
    code, message = initial(language, reason)
    assert code == language
    assert message == OPENERS[language][reason]


@pytest.mark.parametrize("message", ["STOP", "बंद करो", "band karo", "நிறுத்துங்கள்"])
def test_stop_precedes_other_decisions(message):
    state = {"status": "desk", "step": "desk", "language": "en"}
    stopped, reply = handle(state, message, "test-awb", None)
    assert stopped["status"] == "stopped"
    assert stopped["pending_optout"] is True
    assert reply is None
    assert handle(stopped, "please help", "test-awb", None)[1] is None
    assert handle({**stopped, "pending_optout": False}, message, "test-awb", None)[0]["pending_optout"] is False


def test_terminal_and_invalid_transitions():
    validate_transition({"status": "active", "step": "confirm"}, {"status": "resolved", "step": "done"})
    with pytest.raises(ValueError):
        validate_transition({"status": "stopped", "step": "stopped"}, {"status": "active", "step": "start"})
    with pytest.raises(ValueError):
        validate_transition({"status": "active", "step": "start"}, {"status": "resolved", "step": "done"})


def test_ended_conversation_does_not_reply_again():
    state = {"status": "ended", "step": "ended", "language": "en"}
    assert handle(state, "shut up", "test-awb", None)[1] is None
