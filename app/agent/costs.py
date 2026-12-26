"""Configurable pilot estimates for the desk dashboard."""
import os
import math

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
        values = [float(fixed), float(rate or 0), float(channel_rate or 0)]
        if any(not math.isfinite(value) or value < 0 for value in values):
            return None
        total = values[0] + calls * values[1] + channel_sends * values[2]
    except ValueError:
        return None
    return {"total": round(total, 2), "per_rescue": round(total / rescued, 2) if rescued else None}


def dashboard_summary(metrics, calls):
    rescued = metrics.get("rescued_shipments", metrics["rescue_actions"])
    shipments = metrics.get("total_shipments", metrics["total"])
    return {
        "rescue_pct": round(100 * rescued / shipments, 1) if shipments else None,
        "cost": cost_summary(calls, rescued, metrics["channel_sends"]),
    }
