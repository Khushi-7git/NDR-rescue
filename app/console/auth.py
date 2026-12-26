import base64
import hashlib
import hmac
import os
import secrets
import time

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPBasic, HTTPBasicCredentials

basic = HTTPBasic(auto_error=False)
SESSION_COOKIE = "desk_session"
SESSION_MAX_AGE = 8 * 60 * 60


def _session_key():
    secret = os.getenv("CHAT_SECRET", "")
    if len(secret) < 32:
        raise RuntimeError("Set CHAT_SECRET to 32+ random characters")
    return secret.encode()


def create_desk_session(username, now=None):
    expires = int((time.time() if now is None else now) + SESSION_MAX_AGE)
    payload = base64.urlsafe_b64encode(f"{username}\n{expires}".encode()).decode().rstrip("=")
    signature = hmac.new(_session_key(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}.{signature}"


def verify_desk_session(value, now=None):
    if not value or "." not in value:
        return None
    payload, signature = value.rsplit(".", 1)
    expected = hmac.new(_session_key(), payload.encode(), hashlib.sha256).hexdigest()
    if not secrets.compare_digest(signature, expected):
        return None
    try:
        encoded = payload + "=" * (-len(payload) % 4)
        username, expiry = base64.urlsafe_b64decode(encoded).decode().rsplit("\n", 1)
        expiry = int(expiry)
    except (ValueError, UnicodeError):
        return None
    if expiry <= (time.time() if now is None else now):
        return None
    configured_user = os.getenv("DESK_USER", "")
    if not configured_user or not secrets.compare_digest(username, configured_user):
        return None
    return username


def require_desk(request: Request, c: HTTPBasicCredentials | None = Depends(basic)):
    user, password = os.getenv("DESK_USER", ""), os.getenv("DESK_PASSWORD", "")
    if c is not None:
        ok_user = bool(user) and secrets.compare_digest(c.username.encode(), user.encode())
        ok_pass = bool(password) and secrets.compare_digest(c.password.encode(), password.encode())
        if user and password and ok_user and ok_pass:
            return c.username
    session = verify_desk_session(request.cookies.get(SESSION_COOKIE))
    if session:
        return session
    if c is not None:
        raise HTTPException(401, "Login required", {"WWW-Authenticate": "Basic"})
    raise HTTPException(401, "Login required")

def _sign(cid):
    secret = os.getenv("CHAT_SECRET", "")
    if len(secret) < 32:
        raise RuntimeError("Set CHAT_SECRET to 32+ random characters")
    return hmac.new(secret.encode(), cid.encode(), hashlib.sha256).hexdigest()

def chat_token(cid):
    return f"{cid}.{_sign(str(cid))}"

def conversation_from_token(token):
    cid, _, sig = token.rpartition(".")
    if not cid or not secrets.compare_digest(sig.encode(), _sign(cid).encode()):
        raise HTTPException(404, "Chat not found")
    return cid
