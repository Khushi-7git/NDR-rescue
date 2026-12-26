import logging
import pytest
from app.agent.llm_fallback import classify, mask_for_llm, UNCLEAR

KNOWN = dict(known_name="Ramesh Kumar", known_phone="+91 98765 43210",
             known_address="42 Shanti Nagar, Patna 800001")
SECRETS = ["ramesh", "kumar", "98765", "43210", "shanti", "patna", "800001",
           "suresh", "रमेश", "सुरेश", "ரமேஷ்", "९८७६५"]
GOOD = '{"intent": "CHANGE_DELIVERY_DATE", "confidence": 0.8}'


@pytest.mark.parametrize("text", [
    "I am Ramesh, send it to Suresh tomorrow please",
    "kal bhej do, Suresh ko de dena",
    "मैं रमेश, कल भेज दो सुरेश को",
    "நான் ரமேஷ் நாளை அனுப்பு",
    "call me on 98765 43210 tomorrow",
    "कल ९८७६५ ४३२१० पर",
    "send to 42 Shanti Nagar Patna 800001",
    "Ra\u200bmesh kal bhej do",
])
def test_no_pii_in_prompt_or_logs(text, caplog):
    seen = []
    with caplog.at_level(logging.DEBUG):
        classify(text, lambda p: seen.append(p) or GOOD, **KNOWN)
    captured = (" ".join(seen) + caplog.text).casefold()
    assert not [s for s in SECRETS if s in captured]


def test_useful_text_reaches_llm():
    assert mask_for_llm("kal Suresh ko de dena", **KNOWN) == "kal [X] ko de dena"


def test_address_is_never_sent():
    assert mask_for_llm("new address near temple") is None


@pytest.mark.parametrize("bad", ["", "nonsense", '{"intent": "DELETE", "confidence": 1}',
                                 '{"intent": "REFUSE_ORDER", "confidence": 7}'])
def test_bad_output_is_unclear(bad):
    assert classify("kal bhej do", lambda p: bad) == UNCLEAR


def test_timeout_is_safe_and_not_leaked(caplog):
    def boom(prompt):
        raise TimeoutError("Ramesh 98765")
    with caplog.at_level(logging.DEBUG):
        assert classify("kal bhej do", boom, **KNOWN) == UNCLEAR
    assert "Ramesh" not in caplog.text