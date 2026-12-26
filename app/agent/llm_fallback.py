"""Masked LLM fallback. Only words on an allowlist ever leave the process."""
import json
import logging
import unicodedata

log = logging.getLogger(__name__)

INTENTS = {"CONFIRM_ORDER", "CORRECT_ADDRESS", "REQUEST_REDELIVERY",
           "CHANGE_DELIVERY_DATE", "REQUEST_DELIVERY_TIME", "REFUSE_ORDER",
           "CANCEL_ORDER_REQUEST", "CLAIM_NOT_ORDERED", "ASK_ORDER_STATUS",
           "REQUEST_HUMAN_SUPPORT", "UNCLEAR_INTENT","SWITCH_TO_PREPAID"}
UNCLEAR = ("UNCLEAR_INTENT", 0.0)

# Safe words. Add ordinary words only: never names, places or number words.
VOCAB = set("""
i me my you it is am are was not no yes ok okay please do dont don't can cant can't
will want need send come deliver delivery order parcel package today tomorrow
day after later morning afternoon evening time again cancel refuse return pay
paid online upi card prepaid cash money have had didn't did never this that the a to at on in of
for and but when where why what how out home office busy wait call take back
haan han nahi nahin mat kal aaj parso subah dopahar shaam baad mein main mujhe
mera meri hai hu hoon tha thi ka ki ke ko se par pe aur lekin abhi phir bhej
bhejo dena do de karo kar karna chahiye paisa paise ghar bahar wapas
हाँ हां नहीं मत कल आज परसों सुबह दोपहर शाम बाद में मैं मुझे मेरा मेरी है हूँ हूं था थी
का की के को से पर और लेकिन अभी फिर भेज भेजो देना दो दें करो कर करना चाहिए पैसा पैसे
घर बाहर वापस ऑर्डर पार्सल डिलीवरी
ஆம் இல்லை வேண்டாம் வேண்டும் நாளை இன்று காலை மதியம் மாலை பிறகு நான் எனக்கு என்
அனுப்பு அனுப்புங்கள் ஆர்டர் பார்சல் டெலிவரி பணம் வீட்டில் வெளியே மீண்டும்
""".split())

# Any of these means "looks like an address": send nothing.
ADDRESS_CUES = set("""
address pata pincode pin flat house plot street road lane nagar colony sector
block floor near opposite behind landmark village gali mohalla makan
पता पिनकोड मकान गली सड़क नगर कॉलोनी पास सामने पीछे गांव गाँव
முகவரி தெரு சாலை நகர் வீடு அருகில் எதிரில் கிராமம்
""".split())


def _words(text):
    """Split into words, keeping Hindi and Tamil vowel signs attached."""
    text = unicodedata.normalize("NFKC", text or "").casefold()
    out = []
    for ch in text:
        kind = unicodedata.category(ch)[0]
        if kind in "LMN" or ch == "'":
            out.append(ch)
        elif unicodedata.category(ch) != "Cf":
            out.append(" ")
    return "".join(out).split()


def mask_for_llm(text, known_name="", known_phone="", known_address=""):
    """Return masked text, or None if it is unsafe or useless to send."""
    words = _words(text)
    if not words or any(w in ADDRESS_CUES for w in words):
        return None
    # 5 or more digits in total (any script): phone, pincode or order ID.
    if sum(ch.isdigit() for w in words for ch in w) >= 5:
        return None
    private = set(_words(f"{known_name} {known_phone} {known_address}"))
    masked = [w if w in VOCAB and w not in private else "[X]" for w in words]
    if masked.count("[X]") * 2 > len(masked):
        return None  # mostly unknown: too little meaning left
    return " ".join(masked)


def classify(text, llm, **known):
    """llm(prompt) -> str. Returns (intent, confidence). Never acts or writes."""
    masked = mask_for_llm(text, **known)
    if masked is None:
        log.info("llm_fallback status=withheld")
        return UNCLEAR
    prompt = ("Classify a delivery customer's message. [X] is a hidden word. "
              f"Intents: {', '.join(sorted(INTENTS))}. Reply only with JSON "
              '{"intent": "...", "confidence": 0.0}.\nMessage: ' + masked)
    try:
        data = json.loads(llm(prompt))
        intent, conf = data["intent"], float(data["confidence"])
        if intent not in INTENTS or not 0 <= conf <= 1:
            raise ValueError("out of range")
    except Exception as exc:  # log the type only: messages may echo input
        log.warning("llm_fallback status=error type=%s", type(exc).__name__)
        return UNCLEAR
    log.info("llm_fallback status=ok intent=%s", intent)
    return intent, conf