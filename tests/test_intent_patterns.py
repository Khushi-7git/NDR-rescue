import pytest

from app.agent.engine import intent


@pytest.mark.parametrize("text", ["pata nahi", "Mujhe pata nahin", "मुझे पता नहीं"])
def test_dont_know_is_not_an_address_change(text):
    assert intent(text) == "unknown"


def test_pata_can_still_mean_address():
    assert intent("mera pata badalna hai") == "address"


@pytest.mark.parametrize("text", ["kal subah", "delivery KAL please", "(kal)"])
def test_kal_matches_as_a_word(text):
    assert intent(text) == "slot"


@pytest.mark.parametrize("text", ["kalam", "locality", "kalpana", "akal"])
def test_kal_inside_another_word_does_not_match(text):
    assert intent(text) == "unknown"
