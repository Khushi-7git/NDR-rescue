"""The single service's periodic TMS feed and reminder worker."""
import threading
from app.channels.twilio import TwilioChannel

from app.agent.engine import confirm_optout, eligible, initial
from app.agent.brands import brand_name


class Poller:
    def __init__(self, store, tms):
        self.store = store
        self.tms = tms
        self.stop = threading.Event()
        self.thread = None
        self.last_ok = False
        self.twilio = TwilioChannel.configured(store, tms)
        self.channel_thread = None

    def poll(self):
        for row in self.store.pending_optouts():
            if confirm_optout(self.tms, row["awb"]):
                self.store.optout_confirmed(row["id"])
        self.store.reminders()
        page = 1
        while page and not self.stop.is_set():
            result = self.tms.list_ndr(page=page)
            events = result["data"]
            known = self.store.known_events([event["ndr_id"] for event in events])
            with self.store.connection() as conn:
                for event in events:
                    if event["ndr_id"] in known or not eligible(event):
                        continue
                    lang, reply = initial(event["customer"].get("preferred_language"),
                                          event.get("reason_code"), brand_name(event))
                    destination = self.twilio.destination(event) if self.twilio else None
                    self.store.ingest(event, reply, lang, destination, conn)
            page = result.get("next_page")

    def run(self):
        while not self.stop.is_set():
            try:
                self.poll()
                self.last_ok = True
            except Exception:
                # Keep polling after transient TMS or database failures without logging payloads.
                self.last_ok = False
            self.stop.wait(30)

    def start(self):
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()
        if self.twilio:
            self.channel_thread = threading.Thread(target=self.run_channel, daemon=True)
            self.channel_thread.start()

    def run_channel(self):
        while not self.stop.is_set():
            try:
                self.twilio.poll()
                self.twilio.deliver()
            except Exception:
                pass
            self.stop.wait(15)

    def close(self):
        self.stop.set()
        if self.thread:
            self.thread.join(timeout=25)
        if self.channel_thread:
            self.channel_thread.join(timeout=25)
        if self.twilio:
            self.twilio.close()
