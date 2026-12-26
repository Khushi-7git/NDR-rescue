"""Hackathon test endpoints. Register only when EVAL_HOOKS=true."""
import base64
import hashlib
import os
import uuid

from cryptography.fernet import Fernet
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.agent.engine import initial
from app.channels.dispatch import receive
from app.tms.client import TmsClient, TmsError


def _cipher():
    secret = os.getenv("CHAT_SECRET", "")
    if len(secret) < 32:
        raise RuntimeError("Set CHAT_SECRET to 32+ random characters")
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()))


def _scope(key):
    return hashlib.sha256(key.encode()).hexdigest()


class TmsClients:
    """One client per TMS key, so each key has its own rate limit."""

    def __init__(self, store):
        self.store, self.cache = store, {}

    def for_key(self, key):
        scope = _scope(key)
        if scope not in self.cache:
            self.cache.setdefault(scope, TmsClient(api_key=key, operations=self.store))
        return self.cache[scope]

    def for_conversation(self, cid, default):
        token = self.store.eval_key(cid)
        return self.for_key(_cipher().decrypt(token.encode()).decode()) if token else default


class Start(BaseModel):
    awb: str = Field(min_length=1, max_length=100)
    tms_api_key: str = Field(min_length=1, max_length=500)


class Message(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


def _find(data, awb):
    """Find the NDR event for this AWB anywhere in the response."""
    if isinstance(data, dict):
        if data.get("ndr_id") and str(data.get("awb")) == awb:
            return data
        data = list(data.values())
    if isinstance(data, list):
        for item in data:
            found = _find(item, awb)
            if found:
                return found
    return None


def eval_router(store, clients):
    router = APIRouter(prefix="/api/eval")

    @router.post("/conversations")
    def start(body: Start):
        try:
            event = _find(clients.for_key(body.tms_api_key).lookup_ndr(body.awb), body.awb)
        except TmsError:
            raise HTTPException(502, "TMS did not respond") from None
        if not event:
            raise HTTPException(404, "No NDR for this AWB")
        language = event.get("customer", {}).get("preferred_language")
        lang, opener = initial(language, event.get("reason_code"))
        store.ingest(event, opener, lang, scope=_scope(body.tms_api_key))
        cid = store.find_by_ndr(event["ndr_id"])
        if not cid:
            raise HTTPException(409, "Customer has opted out")
        store.save_eval_key(cid, _cipher().encrypt(body.tms_api_key.encode()).decode())
        return {"conversation_id": str(cid), "messages": [{"text": opener}]}

    @router.post("/conversations/{cid}/messages")
    def message(cid: uuid.UUID, body: Message):
        if not store.eval_key(cid):
            raise HTTPException(404, "Conversation not found")
        result = receive(store, clients.for_conversation(cid, None), cid,
                         body.text.strip(), str(uuid.uuid4()))
        reply = result and result.get("reply")
        return {"messages": [{"text": reply}] if reply else []}

    return router