"""Local language identification for delivery conversations."""
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class LanguageResult:
    language: str | None
    confidence: float


ROMAN_HINDI = set(
    "aaj kal parso mera meri mujhe nahi nahin haan han ha haa haanji hai hain ho hun "
    "chahiye chahte karna karo kardo karein bhejo bhejein bhejna pata ghar "
    "subah dopahar shaam baje samay dusra dobara par se ke liye mein hum "
    "aap aapko mera wala mat ruko band mangaya mangwaya theek".split()
)
ENGLISH = set(
    "i we you my the is are am not want would can could please thanks hello "
    "delivery deliver address house street landmark city pincode pin code "
    "slot morning afternoon evening today tomorrow day online payment pay "
    "cash order return cancel reschedule another later help yes no confirm "
    "again home need sorry support stop".split()
)
CHOICES = {"english": "en", "hindi": "hi", "hinglish": "hinglish", "tamil": "ta",
           "हिंदी": "hi", "தமிழ்": "ta"}


def classify_language(text):
    clean = text.strip().casefold()
    if clean in CHOICES:
        return LanguageResult(CHOICES[clean], 1.0)
    hindi = len(re.findall(r"[\u0900-\u097f]", clean))
    tamil = len(re.findall(r"[\u0b80-\u0bff]", clean))
    if hindi or tamil:
        if hindi and tamil:
            return LanguageResult(None, 0.4)
        return LanguageResult("hi" if hindi else "ta", 0.98)
    words = set(re.findall(r"[a-z]+", clean))
    roman = len(words & ROMAN_HINDI)
    english = len(words & ENGLISH)
    if roman:
        return LanguageResult("hinglish", min(0.97, 0.72 + 0.08 * roman))
    if english:
        return LanguageResult("en", min(0.96, 0.68 + 0.09 * english))
    return LanguageResult(None, 0.0)
