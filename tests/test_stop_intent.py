import pytest

from app.agent.engine import handle, is_stop


@pytest.mark.parametrize("text", [
    "STOP", "Please stop!", "बंद करो", "band karo", "நிறுத்துங்கள்",
    "Please stop messaging me", "Don't contact me again", "Don't send me messages",
    "मुझे मैसेज मत भेजो", "मुझसे संपर्क मत करो",
    "mujhe message mat bhejo", "call karna band karo",
    "எனக்கு செய்தி அனுப்ப வேண்டாம்", "என்னை தொடர்பு கொள்ள வேண்டாம்",
    "எனக்கு மெசேஜ் அனுப்பாதீங்க", "मुझे कॉल न करें",
    "You idiot, stop contacting me", "बेवकूफ, मुझे कॉल मत करो",
    "bakwaas, message mat karo", "முட்டாள், செய்தி அனுப்பாதீர்கள்",
    "You are useless. STOP!", "You idiot, stop",
])
def test_explicit_optouts(text):
    assert is_stop(text)
    state, reply = handle({"status": "active", "step": "start", "language": "en"}, text, "test", None)
    assert state["status"] == "stopped"
    assert state["pending_optout"] is True
    assert reply is None


@pytest.mark.parametrize("text", [
    "Stop wasting my time", "You stop wasting our time",
    "समय बर्बाद कर रहे हैं", "mera time waste mat karo", "நேரத்தை வீணாக்குகிறீர்கள்",
    "Stop calling me names", "Stop calling me an idiot", "Don't stop messaging me",
    "You didn't stop contacting me", "Please wait",
    "रुकिए", "ruk jao",
])
def test_complaints_and_pauses_are_not_optouts(text):
    assert not is_stop(text)


@pytest.mark.parametrize("text", [
    "Stop wasting my time", "समय बर्बाद कर रहे हैं",
    "mera time waste mat karo", "நேரத்தை வீணாக்குகிறீர்கள்",
])
def test_time_complaint_closes_politely(text):
    state, reply = handle({"status": "active", "step": "start", "language": "en"}, text, "test", None)
    assert state["status"] == "ended"
    assert not state.get("pending_optout")
    assert reply
