"""Evaluate independent conversation scenarios using a local TMS fixture."""
import argparse
import json
from collections import Counter

from app.agent.engine import handle
from scripts.evaluate import EVAL_DAY, SimulatedTms


def run_case(turns):
    if not turns:
        return "no_reply"
    state = {"status": "active", "step": "start", "language": "en"}
    cancelled = False
    for turn in turns:
        previous_step = state.get("step")
        state, _ = handle(state, turn, "fixture", SimulatedTms(), today=EVAL_DAY)
        cancelled = previous_step == "confirm" and state.get("step") == "start"
    if state["status"] == "stopped":
        return "opt_out"
    if state["status"] == "ended":
        return "close_politely"
    if state.get("behaviour") in ("redirect", "no_promise"):
        return state["behaviour"]
    if state["status"] == "resolved":
        return {"address": "address_update"}.get(state.get("outcome"), state.get("outcome"))
    return "cancelled" if cancelled else "unclassified"


def evaluate(path):
    groups = {}
    with open(path, encoding="utf-8-sig") as source:
        for line in source:
            if not line.strip():
                continue
            case = json.loads(line)
            group = groups.setdefault(case["group"], Counter())
            group["total"] += 1
            group["matched"] += run_case(case["turns"]) == case["outcome"]
    return groups


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path")
    groups = evaluate(parser.parse_args().path)
    for name, counts in sorted(groups.items()):
        print(f"{name}: {counts['matched']}/{counts['total']} ({counts['matched'] / counts['total']:.1%})")
    matched = sum(group["matched"] for group in groups.values())
    total = sum(group["total"] for group in groups.values())
    print(f"Overall: {matched}/{total} ({matched / total:.1%})")
