import hashlib, hmac, os, secrets
from fastapi import Depends, HTTPException
from fastapi.security import HTTPBasic, HTTPBasicCredentials

basic = HTTPBasic()

def require_desk(c: HTTPBasicCredentials = Depends(basic)):
    user, password = os.getenv("DESK_USER", ""), os.getenv("DESK_PASSWORD", "")
    ok_user = secrets.compare_digest(c.username.encode(), user.encode())
    ok_pass = secrets.compare_digest(c.password.encode(), password.encode())
    if not (user and password and ok_user and ok_pass):
        raise HTTPException(401, "Login required", {"WWW-Authenticate": "Basic"})
    return c.username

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