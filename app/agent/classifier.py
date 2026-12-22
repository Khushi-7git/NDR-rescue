"""Optional LLM intent classification using a closed vocabulary of signals."""
import os
import re

import httpx
from dotenv import dotenv_values

from app.agent.engine import handle

SIGNALS = {
    "availability_change": r"not home|out of town|busy|available later|ghar par nahi|बाहर|வெளியே",
    "payment_preference": r"cash (?:is )?hard|no cash|upi|card payment|digital payment",
    "location_problem": r"wrong location|hard to find|near the|location changed",
    "declines_order": r"wrong order|someone else ordered|do not send|dont send",
}
LABELS = {"slot", "payment", "address", "refuse", "unknown"}


class Classifier:
    def __init__(self):
        config = dotenv_values(".env")
        self.key = os.getenv("OPENAI_API_KEY") or config.get("OPENAI_API_KEY")
        self.model = os.getenv("OPENAI_MODEL") or config.get("OPENAI_MODEL")
        self.calls = 0

    def __call__(self, text):
        # Only constant labels leave the process. Raw messages never enter prompts.
        signals = [label for label, pattern in SIGNALS.items() if re.search(pattern, text, re.I)]
        if not signals or not self.key or not self.model:
            return "unknown"
        self.calls += 1
        try:
            response = httpx.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {self.key}"},
                json={"model": self.model, "messages": [
                    {"role": "system", "content": "Classify the supplied signals. Reply with one word: slot, payment, address, refuse, or unknown."},
                    {"role": "user", "content": ", ".join(signals)},
                ]},
                timeout=15,
            )
            response.raise_for_status()
            label = response.json()["choices"][0]["message"]["content"].strip().lower()
            return label if label in LABELS else "unknown"
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
            return "unknown"


def process_message(state, text, awb, tms):
    classifier = Classifier()
    state, reply = handle(state, text, awb, tms, classifier)
    state["llm_calls"] = state.get("llm_calls", 0) + classifier.calls
    return state, reply
