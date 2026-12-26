"""Delivery conversation settings by brand."""
import json
import os
from functools import lru_cache
from pathlib import Path

LANGUAGES = {"en", "hi", "hinglish", "ta"}
ACTIONS = {"reattempt", "address", "prepaid", "rto"}
WARM_PREFIX = {
    "en": "Thanks. ", "hi": "धन्यवाद। ",
    "hinglish": "Shukriya. ", "ta": "நன்றி. ",
}
ACTION_LABELS = {
    "en": {"reattempt": "new delivery slot", "address": "address correction",
           "prepaid": "online payment", "rto": "return"},
    "hi": {"reattempt": "नया समय", "address": "पता सुधार", "prepaid": "ऑनलाइन भुगतान", "rto": "वापसी"},
    "hinglish": {"reattempt": "naya slot", "address": "address correction",
                 "prepaid": "online payment", "rto": "return"},
    "ta": {"reattempt": "புதிய நேரம்", "address": "முகவரி திருத்தம்",
           "prepaid": "ஆன்லைன் கட்டணம்", "rto": "திருப்பி அனுப்புதல்"},
}


def brand_name(event):
    value = event.get("brand")
    return value if isinstance(value, str) and value else "default"


@lru_cache(maxsize=1)
def load_settings():
    path = Path(os.getenv("NDR_BRAND_CONFIG") or Path(__file__).with_name("brands.json"))
    config = json.loads(path.read_text(encoding="utf-8"))
    default = config["default"]
    for settings in [default, *config.get("brands", {}).values()]:
        merged = {**default, **settings}
        languages, actions = merged["languages"], merged["allowed_actions"]
        if (merged["tone"] not in {"neutral", "warm"}
                or not isinstance(languages, list) or not languages
                or not all(isinstance(code, str) for code in languages)
                or len(set(languages)) != len(languages) or not set(languages) <= LANGUAGES
                or not isinstance(actions, list)
                or not all(isinstance(action, str) for action in actions)
                or len(set(actions)) != len(actions) or not set(actions) <= ACTIONS):
            raise ValueError("Invalid brand settings")
    return config


def brand_settings(brand):
    config = load_settings()
    return {**config["default"], **config.get("brands", {}).get(brand, {})}


def apply_tone(text, language, settings):
    if text and settings["tone"] == "warm":
        return WARM_PREFIX[language] + text
    return text


def permitted_options(language, settings, review):
    actions = settings["allowed_actions"]
    if not actions:
        return review
    return " · ".join(ACTION_LABELS[language][action] for action in actions)


def brand_language(language, settings):
    return language if language in settings["languages"] else settings["languages"][0]


def language_question(language, settings):
    names = {"en": "English", "hi": "हिंदी", "hinglish": "Hinglish", "ta": "தமிழ்"}
    prefix = {"en": "Please reply in", "hi": "कृपया इस भाषा में जवाब दें",
              "hinglish": "In bhashaon mein reply karein", "ta": "இந்த மொழிகளில் பதிலளிக்கவும்"}
    return prefix[language] + " · " + " / ".join(names[code] for code in settings["languages"])
