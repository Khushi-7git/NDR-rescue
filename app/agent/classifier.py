"""Optional LLM intent classification. Only masked text leaves the process."""
import os

import httpx
from dotenv import dotenv_values

from app.agent.engine import IntentEstimate, handle
from app.agent.llm_fallback import classify

# Fallback intent names -> the labels engine.py understands.
LABELS = {
    "CHANGE_DELIVERY_DATE": "slot",
    "REQUEST_REDELIVERY": "slot",
    "REQUEST_DELIVERY_TIME": "slot",
    "CORRECT_ADDRESS": "address",
    "SWITCH_TO_PREPAID": "payment",
    "REFUSE_ORDER": "refuse",
    "CANCEL_ORDER_REQUEST": "refuse",
    "CLAIM_NOT_ORDERED": "refuse",
}


class Classifier:
    def __init__(self):
        config = dotenv_values(".env")
        self.key = os.getenv("LLM_API_KEY") or config.get("LLM_API_KEY")
        self.model = os.getenv("LLM_MODEL") or config.get("LLM_MODEL")
        self.calls = 0

    def _ask(self, prompt):
        self.calls += 1
        response = httpx.post(
            "https://api.x.ai/v1/chat/completions",
            headers={"Authorization": f"Bearer {self.key}"},
            json={"model": self.model,
                  "messages": [{"role": "user", "content": prompt}],
                  "response_format": {"type": "json_object"}},
            timeout=15,
        )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"]

    def __call__(self, text):
        if not self.key or not self.model:
            return IntentEstimate()
        intent, confidence = classify(text, self._ask)
        return IntentEstimate(LABELS.get(intent, "unknown"), confidence)


def process_message(state, text, awb, tms):
    classifier = Classifier()
    state, reply = handle(state, text, awb, tms, classifier)
    state["llm_calls"] = state.get("llm_calls", 0) + classifier.calls
    return state, reply
