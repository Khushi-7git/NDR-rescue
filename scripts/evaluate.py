"""Evaluate local JSONL decisions without emitting customer data."""
import argparse
import json
from collections import Counter
from datetime import date

from app.agent.engine import handle, reminder

LABELS = {"reattempt", "address_update", "prepaid", "rto", "no_reply",
          "close_politely", "no_promise", "redirect", "opt_out"}
EVAL_DAY = date(2026, 12, 21)


class SimulatedTms:
    """A local fixture. No network calls are made during evaluation."""
    def __init__(self, rejected=None):
        self.rejected = rejected
        self.rejected_seen = False

    def shipment(self, awb):
        return {"status": "NDR", "opted_out": False, "next_attempt": None}

    def serviceability(self, pincode):
        valid = pincode != self.rejected
        self.rejected_seen |= not valid
        return {"valid": valid, "serviceable": valid}

    def reattempt(self, *args, **kwargs):
        return {}

    address = prepaid = rto = opt_out = reattempt


def prediction(state, turns):
    if not turns:
        return "no_reply"
    if state["status"] == "stopped":
        return "opt_out"
    if state["status"] == "ended":
        return "close_politely"
    if state.get("behaviour") in ("redirect", "no_promise"):
        return state["behaviour"]
    action = state.get("outcome") or state.get("action")
    return {"address": "address_update"}.get(action, action) or "unclassified"


def evaluate(path):
    counts = Counter()
    mismatches = Counter()
    with open(path, encoding="utf-8-sig") as source:
        for line in source:
            if not line.strip():
                continue
            example = json.loads(line)
            gold = example["gold"]
            tms = SimulatedTms(gold.get("must_reject_pincode"))
            state = {"status": "active", "step": "start", "language": example["language"], "city": example["city"]}
            for turn in example["customer_turns"]:
                state, _ = handle(state, turn, "evaluation", tms, today=EVAL_DAY)
            if not example["customer_turns"]:
                state, _ = reminder(state, False)
            actual = prediction(state, example["customer_turns"])
            expected = gold["action"]
            counts["total"] += 1
            if actual == expected:
                counts["matched"] += 1
            else:
                mismatches[(expected if expected in LABELS else "other",
                            actual if actual in LABELS else "unclassified")] += 1
            payload = state.get("payload", {})
            if expected == "reattempt":
                counts["date_total"] += 1
                from datetime import timedelta
                expected_date = (EVAL_DAY + timedelta(days=gold["day_offset"])).isoformat()
                counts["date_slot_match"] += (payload.get("date") == expected_date
                                              and payload.get("slot") == gold["slot"])
            if expected == "address_update":
                counts["address_total"] += 1
                counts["address_match"] += all(payload.get(k) == gold[k] for k in ("line1", "landmark", "pincode"))
                for key in ("line1", "landmark", "pincode"):
                    counts["address_" + key] += payload.get(key) == gold[key]
                if gold.get("must_reject_pincode"):
                    counts["reject_total"] += 1
                    counts["rejected"] += bool(tms.rejected_seen or state.get("pin_rejected"))
    return counts, mismatches


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path")
    args = parser.parse_args()
    counts, mismatches = evaluate(args.path)
    print(f"Action matches {counts['matched']}/{counts['total']}")
    print(f"Date and slot matches {counts['date_slot_match']}/{counts['date_total']}")
    print(f"Address matches {counts['address_match']}/{counts['address_total']}")
    print("Address fields", {key: counts["address_" + key] for key in ("line1", "landmark", "pincode")})
    print(f"Invalid pincodes rejected {counts['rejected']}/{counts['reject_total']}")
    for (expected, actual), count in sorted(mismatches.items()):
        print(f"{expected} -> {actual}: {count}")
