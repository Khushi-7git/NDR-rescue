"""Pass channel messages to the shared agent."""
from app.agent.classifier import process_message
from app.agent.engine import confirm_optout


def receive(store, tms, cid, text, message_id, destination=None):
    result = store.process(
        cid, text, lambda state, body, awb: process_message(state, body, awb, tms),
        external_id=message_id, channel_to=destination,
    )
    # The local opt-out is committed before contacting the TMS.
    if result and result.get("pending_optout") and confirm_optout(tms, result["awb"]):
        store.optout_confirmed(cid)
    return result
