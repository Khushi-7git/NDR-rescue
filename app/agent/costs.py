"""Configurable pilot estimates for the desk dashboard."""
import os

from dotenv import dotenv_values


def cost_summary(calls, rescued, channel_sends=0):
    config = dotenv_values(".env")
    def setting(name):
        return os.getenv(name) or config.get(name)
    fixed = setting("PILOT_FIXED_COST_INR")
    rate = setting("LLM_COST_INR_PER_CALL")
    channel_rate = setting("TWILIO_COST_INR_PER_MESSAGE")
    if fixed is None or (calls and rate is None) or (channel_sends and channel_rate is None):
        return None
    try:
        total = float(fixed) + calls * float(rate or 0) + channel_sends * float(channel_rate or 0)
    except ValueError:
        return None
    return {"total": round(total, 2), "per_rescue": round(total / rescued, 2) if rescued else None}
