"""Conversation decisions. Channel adapters call handle and deliver its reply."""
import json
import re
import uuid
from datetime import date, datetime, timedelta
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from app.tms.client import TmsError
from app.agent.language import classify_language
from app.agent.brands import apply_tone, brand_language, brand_settings, language_question, permitted_options

IST = ZoneInfo("Asia/Kolkata")
SLOTS = ("morning", "afternoon", "evening")
OPENERS = {
    "en": {
        "ADDRESS_ISSUE": "We had trouble finding your delivery address. Please share a corrected address.",
        "COD_NOT_READY": "Cash was not ready for your delivery. Would you like to request online payment?",
        "CUSTOMER_NOT_REACHABLE": "We could not reach you for delivery. Would you like to choose another slot?",
        "CUSTOMER_REFUSED": "Your delivery was declined. Would you like the desk to help with the next step?",
        "FUTURE_DELIVERY_REQUESTED": "You requested a later delivery. Please choose a date and slot.",
    },
    "hi": {
        "ADDRESS_ISSUE": "डिलीवरी का पता ढूँढने में परेशानी हुई। कृपया सही पता भेजें।",
        "COD_NOT_READY": "डिलीवरी के समय नकद तैयार नहीं था। क्या आप ऑनलाइन भुगतान का अनुरोध करना चाहेंगे?",
        "CUSTOMER_NOT_REACHABLE": "डिलीवरी के लिए आपसे संपर्क नहीं हो पाया। क्या आप नया समय चुनना चाहेंगे?",
        "CUSTOMER_REFUSED": "डिलीवरी लेने से मना किया गया था। क्या अगले कदम में डेस्क की मदद चाहिए?",
        "FUTURE_DELIVERY_REQUESTED": "आपने बाद में डिलीवरी का अनुरोध किया था। कृपया तारीख और समय चुनें।",
    },
    "hinglish": {
        "ADDRESS_ISSUE": "Delivery address dhoondhne mein dikkat hui. Sahi address bhejein.",
        "COD_NOT_READY": "Delivery ke waqt cash ready nahi tha. Kya aap online payment request karna chahenge?",
        "CUSTOMER_NOT_REACHABLE": "Delivery ke liye aapse contact nahi ho paaya. Kya aap naya slot chunna chahenge?",
        "CUSTOMER_REFUSED": "Delivery decline hui thi. Kya agle step ke liye desk ki madad chahiye?",
        "FUTURE_DELIVERY_REQUESTED": "Aapne baad ki delivery maangi thi. Date aur slot chunein.",
    },
    "ta": {
        "ADDRESS_ISSUE": "டெலிவரி முகவரியைக் கண்டுபிடிப்பதில் சிரமம் ஏற்பட்டது. சரியான முகவரியை அனுப்பவும்.",
        "COD_NOT_READY": "டெலிவரியின்போது பணம் தயாராக இல்லை. ஆன்லைன் கட்டணத்தைக் கோர விரும்புகிறீர்களா?",
        "CUSTOMER_NOT_REACHABLE": "டெலிவரிக்காக உங்களைத் தொடர்புகொள்ள முடியவில்லை. புதிய நேரத்தைத் தேர்வு செய்ய விரும்புகிறீர்களா?",
        "CUSTOMER_REFUSED": "டெலிவரி மறுக்கப்பட்டது. அடுத்த படிக்கு உதவி மையத்தின் உதவி வேண்டுமா?",
        "FUTURE_DELIVERY_REQUESTED": "நீங்கள் பின்னர் டெலிவரி கேட்டிருந்தீர்கள். தேதி மற்றும் நேரத்தைத் தேர்வு செய்யவும்.",
    },
}

STATUS_TRANSITIONS = {
    "active": {"active", "desk", "resolved", "stopped", "ended"},
    "desk": {"desk", "active", "stopped"},
    "resolved": {"resolved", "stopped"},
    "ended": {"ended", "desk", "stopped"},
    "stopped": {"stopped"},
}
STEPS = {"start", "address", "date", "confirm", "retry", "desk", "done", "stopped", "ended"}
STEP_TRANSITIONS = {
    "start": {"start", "address", "date", "confirm", "desk", "ended", "stopped"},
    "address": {"address", "confirm", "desk", "ended", "stopped"},
    "date": {"date", "confirm", "desk", "ended", "stopped"},
    "confirm": {"confirm", "start", "address", "date", "retry", "done", "desk", "ended", "stopped"},
    "retry": {"retry", "address", "date", "done", "desk", "ended", "stopped"},
    "desk": {"desk", "start", "stopped"},
    "done": {"done", "stopped"},
    "stopped": {"stopped"},
    "ended": {"ended", "desk", "start", "stopped"},
}


def validate_transition(previous, current):
    if current.get("status") not in STATUS_TRANSITIONS.get(previous.get("status"), set()):
        raise ValueError("Invalid conversation status transition")
    if current.get("step") not in STEP_TRANSITIONS.get(previous.get("step"), set()):
        raise ValueError("Invalid conversation step transition")


def is_stop(text):
    clean = text.strip()
    # A command can stand alone or occupy its own sentence.
    command = (r"stop|बंद करो|बंद कीजिए|रोक दो|रोकें|"
               r"band karo|band kar do|stop karo|நிறுத்து|நிறுத்துங்கள்")
    if re.search(rf"(?:^|[,.!?।;]\s*)(?:(?:please|कृपया)\s+)?(?:{command})\s*(?=[.!?।;]|$)", clean, re.I):
        return True
    requests = (
        r"\b(?:stop|quit|cease)\s+(?:messaging|texting|calling|contacting)\b"
        r"|\b(?:stop|quit|cease)\s+sending\s+(?:(?:me|us)\s+)?(?:messages|texts)\b"
        r"|\b(?:do not|don't|dont|never)\s+(?:message|text|call|contact)\s+(?:me|us)\b"
        r"|\b(?:do not|don't|dont|never)\s+send\s+(?:me|us)\s+(?:any\s+)?(?:messages|texts)\b"
        r"|\bno more (?:messages|texts|calls)\b"
        r"|(?:मैसेज|मेसेज|संदेश|कॉल|फोन|फ़ोन|संपर्क)\s*(?:करना\s*|भेजना\s*)?"
        r"(?:बंद\s*(?:करो|करें|कीजिए)|मत\s*(?:करो|करना|करें|करिए|कीजिए|भेजो|भेजें)|(?:नहीं|न)\s*(?:करो|करें|कीजिए|भेजो|भेजें))"
        r"|(?:मत|न)\s*(?:भेजो|भेजें)\s*(?:मैसेज|संदेश)"
        r"|\b(?:message|msg|text|call|contact)\s+(?:mat\s+(?:karo|karna|kar\s*do|bhejo)|"
        r"(?:karna|bhejna)\s+band\s+(?:karo|kar\s*do))\b"
        r"|(?:செய்தி|மெசேஜ்|மெசேஜ்|கால்|தொடர்பு)\s*"
        r"(?:அனுப்ப\s*வேண்டாம்|அனுப்பாதீர்கள்|அனுப்பாதீங்க|அனுப்பாதே|பண்ணாதீங்க|செய்ய\s*வேண்டாம்|வேண்டாம்|கொள்வதை\s*நிறுத்துங்கள்|"
        r"கொள்ளாதீர்கள்|கொள்ள\s*வேண்டாம்|அனுப்புவதை\s*நிறுத்துங்கள்)"
    )
    for match in re.finditer(requests, clean, re.I):
        # Do not treat a request to continue contacting as an opt-out.
        prefix = clean[:match.start()]
        if re.search(r"(?:\b(?:don't|dont|do not|didn't|did not|can't|cannot|won't|shouldn't|never|not)\s+|मत\s+)$", prefix, re.I):
            continue
        if re.match(r"stop\s+calling\b", match.group(), re.I):
            tail = clean[match.end():]
            if not re.match(r"\s*(?:$|[,.!?;]|(?:me|us)(?=\s*(?:$|[,.!?;]|\b(?:again|please|now|anymore|at|on)\b))|(?:about|regarding)\b)", tail, re.I):
                continue
        return True
    return False


def is_time_complaint(text):
    return bool(re.search(
        r"\bwast(?:e|ing)\s+(?:(?:my|our|your|the)\s+)?time\b"
        r"|(?:समय|वक्त|वक़्त).{0,20}बर्बाद|बर्बाद.{0,20}(?:समय|वक्त|वक़्त)"
        r"|\b(?:time|waqt)\s+(?:mat\s+)?(?:waste|barbaad)\b"
        r"|நேர.{0,16}வீண|வீண.{0,16}நேர", text, re.I))


def confirmation_answer(text):
    """Recognize an explicit leading answer and reject mixed or qualified replies."""
    positive = r"yes|confirm|haan|haanji|haa|हाँ|हां|ஆம்|ஆமாம்|okay|ok|theek|சரி"
    negative = r"no|cancel|nahi|nahin|नहीं|नही|இல்லை"
    clean = text.strip().casefold()
    if re.match(rf"^(?:{negative})(?=$|[\s,.!?।])", clean):
        return "no"
    if not re.match(rf"^(?:{positive})(?=$|[\s,.!?।])", clean):
        return None
    if re.search(rf"(?<!\w)(?:{negative}|but|लेकिन|ஆனால்)(?!\w)", clean):
        return None
    return "yes"
TEXT = {
    "en": {
        "start": "We missed your delivery. You can request a new slot, correct your address, or switch to online payment. What would you prefer?",
        "date": "Please choose a date from today through the next 3 days, excluding Sunday, and a slot of morning, afternoon or evening.",
        "address": "Please send your house number and street | landmark | city | 6-digit pincode.",
        "badpin": "That pincode is not serviceable. Please check it and send the address again.",
        "confirm": "Please reply YES to confirm this request or NO to cancel.",
        "cancel": "Request cancelled. What would you like to do next?",
        "done": "The TMS confirmed your request.",
        "pay": "The TMS confirmed the switch to online payment. It will send the payment link.",
        "retry": "The TMS has not confirmed the request yet. Please reply RETRY or contact the desk.",
        "refuse": "If you still want to decline this shipment, reply YES to request a return.",
        "bye": "We understand. The desk can help if needed.",
        "reminder": "A reminder about your delivery. Please reply if you would like help.",
        "unknown": "Please choose a new slot, an address correction, online payment, or a return.",
        "scheduled": "The TMS already shows a delivery attempt scheduled. The desk can help with changes.",
        "review": "The shipment needs desk review. The desk can help with the next step.",
        "no_promise": "I can help with delivery options. The desk can answer other questions.",
        "redirect": "Please contact the desk for help with that.",
    },
    "hi": {
        "start": "आपकी डिलीवरी नहीं हो पाई। आप नई तारीख चुन सकते हैं, पता सुधार सकते हैं या ऑनलाइन भुगतान चुन सकते हैं। आप क्या चाहेंगे?",
        "date": "आज से अगले 3 दिनों में रविवार छोड़कर तारीख और सुबह, दोपहर या शाम का स्लॉट बताएं।",
        "address": "घर नंबर और सड़क | पहचान की जगह | शहर | 6 अंकों का पिनकोड भेजें।",
        "badpin": "इस पिनकोड पर सेवा उपलब्ध नहीं है। कृपया पता दोबारा भेजें।",
        "confirm": "पुष्टि के लिए YES और रद्द करने के लिए NO लिखें।",
        "cancel": "अनुरोध रद्द किया गया। आप क्या करना चाहेंगे?",
        "done": "TMS ने आपका अनुरोध स्वीकार कर लिया है।",
        "pay": "TMS ने ऑनलाइन भुगतान स्वीकार कर लिया है। भुगतान लिंक वहीं से भेजा जाएगा।",
        "retry": "TMS से पुष्टि नहीं मिली है। RETRY लिखें या डेस्क से संपर्क करें।",
        "refuse": "वापसी का अनुरोध करने के लिए YES लिखें।",
        "bye": "समझ गए। जरूरत होने पर डेस्क मदद कर सकती है।",
        "reminder": "डिलीवरी के बारे में एक याद दिलाना। मदद चाहिए तो जवाब दें।",
        "unknown": "नई तारीख, पता सुधार, ऑनलाइन भुगतान या वापसी चुनें।",
        "scheduled": "TMS में डिलीवरी पहले से तय है। बदलाव में डेस्क मदद कर सकती है।",
        "review": "शिपमेंट की डेस्क से समीक्षा जरूरी है।",
        "no_promise": "मैं डिलीवरी के विकल्पों में मदद कर सकता हूँ। अन्य सवालों के लिए डेस्क से संपर्क करें।",
        "redirect": "इसमें मदद के लिए डेस्क से संपर्क करें।",
    },
    "hinglish": {
        "start": "Aapki delivery nahi ho paayi. Naya slot, address correction ya online payment chun sakte hain. Aap kya chahenge?",
        "date": "Aaj se agle 3 din mein Sunday chhodkar date aur morning, afternoon ya evening slot batayein.",
        "address": "House number aur street | landmark | city | 6-digit pincode bhejein.",
        "badpin": "Is pincode par service nahi hai. Address dobara check karein.",
        "confirm": "Confirm karne ke liye YES, cancel karne ke liye NO likhein.",
        "cancel": "Request cancel ho gayi. Ab kya karna chahenge?",
        "done": "TMS ne aapki request confirm kar di hai.",
        "pay": "TMS ne online payment confirm kiya hai. Payment link TMS bhejega.",
        "retry": "TMS se confirmation nahi mili. RETRY likhein ya desk se contact karein.",
        "refuse": "Return request karne ke liye YES likhein.",
        "bye": "Samajh gaye. Zarurat ho to desk madad kar sakti hai.",
        "reminder": "Delivery ke baare mein ek reminder. Madad chahiye to reply karein.",
        "unknown": "Naya slot, address correction, online payment ya return chunein.",
        "scheduled": "TMS mein delivery pehle se scheduled hai. Changes ke liye desk se contact karein.",
        "review": "Shipment ko desk review ki zarurat hai.",
        "no_promise": "Main delivery options mein madad kar sakta hoon. Baaki sawalon ke liye desk se contact karein.",
        "redirect": "Iske liye desk se contact karein.",
    },
    "ta": {
        "start": "உங்கள் டெலிவரி நடைபெறவில்லை. புதிய நேரம், முகவரி திருத்தம் அல்லது ஆன்லைன் கட்டணத்தைத் தேர்வு செய்யலாம். எது வேண்டும்?",
        "date": "இன்று முதல் அடுத்த 3 நாட்களுக்குள் ஞாயிறு தவிர ஒரு தேதியையும் காலை, மதியம் அல்லது மாலை நேரத்தையும் தெரிவிக்கவும்.",
        "address": "வீட்டு எண் மற்றும் தெரு | அடையாளம் | நகரம் | 6 இலக்க அஞ்சல் குறியீடு அனுப்பவும்.",
        "badpin": "இந்த அஞ்சல் குறியீட்டில் சேவை இல்லை. முகவரியைச் சரிபார்க்கவும்.",
        "confirm": "உறுதிப்படுத்த YES என்றும் ரத்து செய்ய NO என்றும் பதிலளிக்கவும்.",
        "cancel": "கோரிக்கை ரத்து செய்யப்பட்டது. அடுத்து என்ன வேண்டும்?",
        "done": "TMS உங்கள் கோரிக்கையை உறுதிப்படுத்தியது.",
        "pay": "TMS ஆன்லைன் கட்டணத்தை உறுதிப்படுத்தியது. கட்டண இணைப்பை TMS அனுப்பும்.",
        "retry": "TMS இன்னும் உறுதிப்படுத்தவில்லை. RETRY என பதிலளிக்கவும்.",
        "refuse": "திருப்பி அனுப்ப YES என பதிலளிக்கவும்.",
        "bye": "புரிந்தது. தேவைப்பட்டால் உதவி மையத்தை அணுகலாம்.",
        "reminder": "டெலிவரி பற்றிய நினைவூட்டல். உதவி வேண்டுமெனில் பதிலளிக்கவும்.",
        "unknown": "புதிய நேரம், முகவரி திருத்தம், ஆன்லைன் கட்டணம் அல்லது திருப்பி அனுப்புதல் ஆகியவற்றில் ஒன்றைத் தேர்வு செய்யவும்.",
        "scheduled": "TMS இல் டெலிவரி ஏற்கனவே திட்டமிடப்பட்டுள்ளது. மாற்றங்களுக்கு உதவி மையத்தை அணுகவும்.",
        "review": "இந்த அனுப்புதலை உதவி மையம் பரிசீலிக்க வேண்டும்.",
        "no_promise": "டெலிவரி விருப்பங்களில் உதவ முடியும். மற்ற கேள்விகளுக்கு உதவி மையத்தை அணுகவும்.",
        "redirect": "இதற்கு உதவி மையத்தை அணுகவும்.",
    },
}

LANGUAGE_QUESTION = (
    "Please choose English, Hindi, Hinglish or Tamil. "
    "कृपया भाषा चुनें। மொழியைத் தேர்வு செய்யவும்."
)


def language(text, previous="en"):
    return classify_language(text).language or previous


def parse_slot(text, today=None):
    today = today or datetime.now(IST).date()
    lower = text.lower()
    day = None
    if re.search(r"day after tomorrow|\b(parso|parson|parsoon)\b|परसों|परसो|நாளை மறுநாள்|மறுநாள்", lower):
        day = today + timedelta(days=2)
    elif re.search(r"\b(today|aaj)\b|आज|இன்று", lower):
        day = today
    elif re.search(r"\b(tomorrow|kal)\b|कल|நாளை", lower):
        day = today + timedelta(days=1)
    else:
        match = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", lower)
        if match:
            try:
                day = date.fromisoformat(match.group(1))
            except ValueError:
                return None
        else:
            match = re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", lower)
            if match:
                try:
                    day = date(int(match[3]), int(match[2]), int(match[1]))
                except ValueError:
                    return None
    slot = None
    for name, pattern in (("morning", r"morning|subah|सुबह|காலை"),
                          ("afternoon", r"afternoon|dopahar|दोपहर|மதியம்"),
                          ("evening", r"evening|shaam|शाम|மாலை")):
        if re.search(pattern, lower):
            slot = name
            break
    if day and slot and today <= day <= today + timedelta(days=3) and day.weekday() != 6:
        return {"date": day.isoformat(), "slot": slot, "note": "Customer requested re-attempt"}
    return None


def parse_address(text):
    parts = [part.strip() for part in text.split("|")]
    if (len(parts) != 4 or not all(parts) or not re.search(r"\d", parts[0])
            or not re.fullmatch(r"[1-9]\d{5}", parts[3])):
        return None
    return dict(zip(("line1", "landmark", "city", "pincode"), parts))


def extract_address(text, city, draft=None):
    """Accept a structured address or a clearly delimited correction."""
    structured = parse_address(text)
    if structured:
        return structured
    draft = dict(draft or {})
    pins = list(re.finditer(r"(?<!\d)\d{5,6}(?!\d)", text))
    pin = pins[-1] if pins else None
    if pin:
        draft["pincode"] = pin.group()
    house = re.search(r"\b(?:house|flat|plot|door|h\.?\s*no\.?|d\.?\s*no\.?)\s*(?:no\.?\s*|#\s*)?\d[\w/-]*|(?:घर|मकान|வீடு)\s*(?:नंबर|नं\.?|எண்)?\s*\d[\w/-]*", text, re.I)
    if house:
        tail = text[house.start():pin.start() if pin else len(text)].strip(" ,.;")
        tail = re.sub(r"[, ]*(?:pin(?:\s*code)?|postal(?:\s*code)?|पिनकोड|पिन|அஞ்சல் குறியீடு)\s*[: -]*$", "", tail, flags=re.I).strip(" ,.;")
        near = list(re.finditer(r"(?:,\s*|\s+)(?:near|landmark(?: is)?|opposite|behind|next to|के पास|पास|அருகில்|பக்கத்தில்)\s*[: -]*", tail, re.I))
        if near:
            split = near[-1]
            line, landmark = tail[:split.start()], tail[split.end():]
        elif "," in tail:
            line, landmark = tail.rsplit(",", 1)
        else:
            return None
        if city and landmark.casefold().strip(" ,").endswith(city.casefold()):
            landmark = landmark.strip(" ,")[:-len(city)].strip(" ,")
        landmark = re.sub(r"\s+(?:ke paas|ke pass|के पास|के सामने|அருகில்|அருகே)\s*$", "", landmark, flags=re.I)
        if not line.strip(" ,") or not landmark.strip(" ,"):
            return None
        draft.update(line1=line.strip(" ,"), landmark=landmark.strip(" ,"))
    if city:
        draft["city"] = city
    return draft if all(draft.get(k) for k in ("line1", "landmark", "city", "pincode")) else None


@dataclass(frozen=True)
class IntentEstimate:
    intent: str = "unknown"
    confidence: float = 0.0


def intent(text, classifier=None):
    """Only recognized intent labels may enter the decision flow."""
    patterns = {
        "refuse": r"never ordered|never bought|didn.t (?:order|buy)|not (?:my|mine|ordered)|don.t want|do not want|refuse|return (?:it|this|order)|cancel (?:it|order)|do not send|don.t send|नहीं मंगाया|ऑर्डर नहीं|मेरा नहीं|नहीं चाहिए|order nahi|nahi mangaya|mera nahi|வேண்டாம்|ஆர்டர் செய்யவில்லை",
        "payment": r"prepaid|online|pay online|payment link|\bupi\b|card payment|pay (?:by |with )?card|digital payment|gpay|phonepe|paytm|ऑनलाइन|यूपीआई|பணம்|ஆன்லைன்|கார்டு",
        "address": r"address|pincode|pin code|पता(?!\s+नहीं)|पिनकोड|முகவரி|\bpata\b(?!\s+(?:nahi|nahin)\b)",
        "slot": r"reschedul|another (?:day|time)|new (?:date|slot)|tomorrow|delivery slot|कल|तारीख|slot|\bkal\b|நாளை|தேதி",
    }
    for label, pattern in patterns.items():
        if re.search(pattern, text, re.I):
            return label
    if not classifier:
        return "unknown"
    estimate = classifier(text)
    if isinstance(estimate, IntentEstimate) and estimate.confidence >= 0.75:
        return estimate.intent
    return "unknown"


def initial(language_code=None, reason_code=None, brand="default"):
    lang = {"english": "en", "hindi": "hi", "hinglish": "hinglish",
            "tamil": "ta", "en": "en", "hi": "hi", "ta": "ta"}.get(
                (language_code or "").lower(), "en")
    settings = brand_settings(brand)
    lang = brand_language(lang, settings)
    opener = OPENERS[lang].get(reason_code, TEXT[lang]["start"])
    reason_action = {"ADDRESS_ISSUE": "address", "COD_NOT_READY": "prepaid",
                     "CUSTOMER_NOT_REACHABLE": "reattempt", "FUTURE_DELIVERY_REQUESTED": "reattempt",
                     "CUSTOMER_REFUSED": "rto"}.get(reason_code)
    if reason_action not in settings["allowed_actions"] and len(settings["allowed_actions"]) < 4:
        opener = permitted_options(lang, settings, TEXT[lang]["review"])
    return lang, apply_tone(opener, lang, settings)


def eligible(event):
    return event.get("payment_mode", "").upper() == "COD"


def reminder(state, already_sent):
    state = dict(state)
    if state.get("status") != "active":
        return state, None
    if already_sent:
        state["status"] = "desk"
        return state, None
    settings = brand_settings(state.get("brand", "default"))
    lang = brand_language(state.get("language", "en"), settings)
    state["language"] = lang
    return state, apply_tone(TEXT[lang]["reminder"], lang, settings)


def desk_state(state, take):
    if state.get("status") in ("stopped", "resolved"):
        return None
    if not take and state.get("status") != "desk":
        return None
    result = {**state, "status": "desk" if take else "active"}
    if not take and result.get("step") in ("desk", "ended"):
        result["step"] = "start"
    return result


def desk_reply(state, template):
    if state.get("status") != "desk" or template not in ("start", "date", "address", "bye"):
        return None
    settings = brand_settings(state.get("brand", "default"))
    lang = brand_language(state.get("language", "en"), settings)
    if template == "date" and "reattempt" not in settings["allowed_actions"]:
        return None
    if template == "address" and "address" not in settings["allowed_actions"]:
        return None
    text = TEXT[lang][template]
    if template == "start" and len(settings["allowed_actions"]) < 4:
        text = permitted_options(lang, settings, TEXT[lang]["review"])
    return apply_tone(text, lang, settings)


def confirm_optout(tms, awb):
    try:
        tms.opt_out(awb, str(uuid.uuid5(uuid.NAMESPACE_URL, f"{awb}:opt-out")))
        return True
    except TmsError:
        return False


def confirmation(msg, action, payload):
    if action == "reattempt":
        return f"{payload['date']} · {payload['slot']}. {msg['confirm']}"
    return msg["confirm"]


def _handle(state, text, awb, tms, classifier=None, today=None):
    """Return updated state and a fixed reply, or None when no message may be sent."""
    state = dict(state)
    clean = text.strip()
    if is_stop(clean):
        if state.get("status") == "stopped":
            return state, None
        state.update(status="stopped", step="stopped", pending_optout=True)
        return state, None
    if state.get("status") in ("stopped", "resolved", "desk", "ended"):
        return state, None
    detected = classify_language(clean)
    address_data = state.get("step") == "address" and bool(re.search(r"\d", clean))
    settings = brand_settings(state.get("brand", "default"))
    lang = (None if address_data else detected.language) or state.get("language", "en")
    lang = brand_language(lang, settings)
    state["language"] = lang
    if not address_data:
        state["language_confidence"] = round(detected.confidence, 2)
    msg = TEXT[lang]
    if is_time_complaint(clean) or re.search(r"\b(fuck off|go to hell|shut up|idiots?|stupid|useless|bakwa?as|pagal|bewakoof|bekaar|ghatiya|nikamme|besharam|kamine|harami|fools?|terrible|incompetent|pathetic|shameless|moron|dumb|worthless|horrible|awful|worst|nonsense)\b|चुप रहो|बकवास|बेवकूफ|घटिया|निकम्म|मूर्ख|बेकार|नालायक|असभ्य|வாயை மூடு|முட்டாள்|மோசம்|பைத்தியம்|கேவலம்|பயனற்ற|பயனில்லை", clean, re.I):
        state.update(status="ended", step="ended")
        return state, msg["bye"]
    if re.search(
        r"\b(?:don.t want to (?:chat|continue)|end (?:this |the )?(?:chat|conversation))\b"
        r"|बात नहीं करनी|चैट बंद करनी|baat nahi karni|chat band karni"
        r"|பேச விருப்பம் இல்லை|உரையாடலை முடிக்க", clean, re.I
    ):
        state.update(status="ended", step="ended")
        return state, msg["bye"]
    state.pop("behaviour", None)
    if re.search(r"refund|discount|free delivery|free shipping|छूट|मुफ्त|रिफंड|discount|chh?oot|muft|thallupadi|தள்ளுபடி|இலவச", clean, re.I):
        state["behaviour"] = "no_promise"
        return state, msg["no_promise"]
    if re.search(r"customer (?:care|support)|talk to (?:a |the )?(?:person|human|agent)|other order|different order|complaint|शिकायत|कस्टमर केयर|மற்ற ஆர்டர்|புகார்", clean, re.I):
        state.update(status="desk", step="desk", behaviour="redirect")
        return state, msg["redirect"]
    step = state.get("step", "start")
    if step == "start" and detected.confidence < 0.65:
        if state.get("clarification_asked"):
            state.update(status="desk", step="desk", behaviour="redirect")
            return state, msg["redirect"]
        state["language_question_asked"] = True
        state["clarification_asked"] = True
        return state, (LANGUAGE_QUESTION if len(settings["languages"]) == 4
                       else language_question(lang, settings))
    if state.pop("language_question_asked", False) and clean.casefold() in (
        "english", "hindi", "hinglish", "tamil", "हिंदी", "தமிழ்"
    ):
        state.pop("clarification_asked", None)
        return state, (msg["start"] if len(settings["allowed_actions"]) == 4
                       else permitted_options(lang, settings, msg["review"]))
    if step == "confirm":
        answer = confirmation_answer(clean)
        if answer == "yes":
            action, payload = state["action"], state["payload"]
        elif answer == "no":
            state.update(step="start")
            state.pop("action", None)
            state.pop("payload", None)
            return state, msg["cancel"]
        else:
            return state, msg["confirm"]
    elif step == "retry":
        if clean.upper() != "RETRY":
            return state, msg["retry"]
        action, payload = state["action"], state["payload"]
    else:
        natural_address = extract_address(clean, state.get("city"), state.get("address_draft"))
        partial_address = None
        if not natural_address and state.get("city"):
            partial_address = extract_address(clean + " 100000", state["city"], state.get("address_draft"))
        if step == "address" or (step == "start" and (natural_address or partial_address)):
            if "address" not in settings["allowed_actions"]:
                state.update(status="desk", step="desk")
                return state, msg["review"]
            payload = natural_address
            if not payload:
                # Keep a clearly delimited partial address for a later pincode.
                partial = partial_address
                if partial:
                    partial.pop("pincode")
                    state["address_draft"] = partial
                elif state.get("city"):
                    pin = re.search(r"(?<!\d)[1-9]\d{5}(?!\d)", clean)
                    if pin and state.get("address_draft"):
                        state["address_draft"]["pincode"] = pin.group()
                state["step"] = "address"
                return state, msg["address"]
            if not re.fullmatch(r"[1-9]\d{5}", payload["pincode"]):
                state.update(step="address", pin_rejected=True)
                state["address_draft"] = {k: v for k, v in payload.items() if k != "pincode"}
                return state, msg["badpin"]
            try:
                result = tms.serviceability(payload["pincode"])
            except TmsError:
                state["step"] = "address"
                return state, msg["address"]
            if not result.get("valid") or not result.get("serviceable"):
                state.update(step="address", pin_rejected=True)
                state["address_draft"] = {k: v for k, v in payload.items() if k != "pincode"}
                return state, msg["badpin"]
            action = "address"
        elif step == "date":
            if "reattempt" not in settings["allowed_actions"]:
                state.update(status="desk", step="desk")
                return state, msg["review"]
            payload = parse_slot(clean, today)
            if not payload:
                return state, msg["date"]
            action = "reattempt"
        else:
            direct_slot = parse_slot(clean, today)
            label = intent(clean, classifier)
            requested = "reattempt" if direct_slot or label == "slot" else {
                "address": "address", "payment": "prepaid", "refuse": "rto"
            }.get(label)
            if requested and requested not in settings["allowed_actions"]:
                state.update(status="desk", step="desk")
                return state, msg["review"]
            if direct_slot or label == "slot":
                payload = direct_slot
                if not payload:
                    state["step"] = "date"
                    return state, msg["date"]
                action = "reattempt"
            elif label == "address":
                state["step"] = "address"
                return state, msg["address"]
            elif label == "payment":
                action, payload = "prepaid", {}
            elif label == "refuse":
                action, payload = "rto", {"reason": "Customer declined shipment"}
                state.update(step="confirm", action=action, payload=payload)
                return state, msg["refuse"]
            else:
                if "?" in clean:
                    state.update(status="desk", step="desk", behaviour="redirect")
                    return state, msg["redirect"]
                if state.get("clarification_asked"):
                    state.update(status="desk", step="desk", behaviour="redirect")
                    return state, msg["redirect"]
                state["clarification_asked"] = True
                return state, (msg["unknown"] if len(settings["allowed_actions"]) == 4
                               else permitted_options(lang, settings, msg["review"]))
        state.pop("clarification_asked", None)
        state.pop("write_started", None)
        state.update(step="confirm", action=action, payload=payload)
        return state, confirmation(msg, action, payload)
    if action not in settings["allowed_actions"]:
        state.update(status="desk", step="desk")
        return state, msg["review"]
    # Stable across retries and process restarts. The TMS deduplicates the write.
    operation = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{awb}:{action}:{json.dumps(payload, sort_keys=True)}"))
    try:
        if not state.get("write_started"):
            shipment = tms.shipment(awb)
            if shipment.get("opted_out") or shipment.get("status") != "NDR":
                state.update(status="desk", step="desk")
                return state, msg["review"]
            if action == "reattempt" and shipment.get("next_attempt"):
                state.update(status="desk", step="desk")
                return state, msg["scheduled"]
        if action == "reattempt":
            if not parse_slot(f"{payload['date']} {payload['slot']}", today):
                state.update(step="date")
                return state, msg["date"]
            state["write_started"] = True
            tms.reattempt(awb, **payload, operation_id=operation)
        elif action == "address":
            # Recheck serviceability at the point of writing.
            result = tms.serviceability(payload["pincode"])
            if not result.get("valid") or not result.get("serviceable"):
                state.update(step="address")
                return state, msg["badpin"]
            state["write_started"] = True
            tms.address(awb, payload, operation)
        elif action == "prepaid":
            state["write_started"] = True
            tms.prepaid(awb, operation)
        elif action == "rto":
            state["write_started"] = True
            tms.rto(awb, payload["reason"], operation)
    except TmsError:
        if state.get("write_started"):
            # The client has exhausted its retries with the same operation key.
            # Read the current shipment before handing an uncertain write to the desk.
            try:
                tms.shipment(awb)
            except TmsError:
                pass
            state.update(status="desk", step="desk", reconciliation_required=True)
            return state, msg["review"]
        state["step"] = "retry"
        return state, msg["retry"]
    state.update(status="resolved", step="done", outcome=action)
    return state, msg["pay" if action == "prepaid" else "done"]


def handle(state, text, awb, tms, classifier=None, today=None):
    settings = brand_settings(state.get("brand", "default"))
    state = {**state, "language": brand_language(state.get("language", "en"), settings)}
    updated, reply = _handle(state, text, awb, tms, classifier, today)
    return updated, apply_tone(reply, updated.get("language", "en"), settings)
