"""Optional WhatsApp Sandbox message transport."""
import os

import httpx
from dotenv import dotenv_values

from app.channels.dispatch import receive


class TwilioChannel:
    def __init__(self, store, tms, account, token, sender, recipient):
        self.store, self.tms = store, tms
        self.sender = sender
        self.recipient = recipient
        self.http = httpx.Client(
            base_url=f"https://api.twilio.com/2010-04-01/Accounts/{account}/",
            auth=(account, token), timeout=20,
        )

    @classmethod
    def configured(cls, store, tms):
        config = dotenv_values(".env")
        values = [os.getenv(key) or config.get(key) for key in (
            "TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_WHATSAPP_FROM", "TWILIO_TEST_RECIPIENT")]
        return cls(store, tms, *values) if all(values) else None

    def destination(self, event):
        from app.db.store import customer_ref
        phone = event["customer"]["phone"]
        if customer_ref(phone) == customer_ref(self.recipient):
            return "whatsapp:" + self.recipient.removeprefix("whatsapp:")
        return None

    def poll(self):
        response = self.http.get("Messages.json", params={"To": self.sender, "PageSize": 100})
        response.raise_for_status()
        for message in reversed(response.json()["messages"]):
            if message.get("direction") != "inbound" or not message.get("body"):
                continue
            destination = message["from"]
            if destination != self.destination({"customer": {"phone": destination}}):
                continue
            cid = self.store.find_customer(destination)
            if cid:
                receive(self.store, self.tms, cid, message["body"], "twilio:" + message["sid"], destination)

    def deliver(self):
        while row := self.store.claim_delivery():
            try:
                response = self.http.post("Messages.json", data={
                    "From": self.sender, "To": row["destination"], "Body": row["body"],
                })
                ok = response.is_success
            except httpx.HTTPError:
                ok = False
            self.store.delivery_result(row, ok)

    def close(self):
        self.http.close()
