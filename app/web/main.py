"""FastAPI entry point and thin web chat / desk adapters."""
import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from uuid import UUID
from dotenv import load_dotenv
load_dotenv()
from app.console.auth import conversation_from_token
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
import os
from app.web.eval_api import eval_router, TmsClients
from app.channels.dispatch import receive
from app.console.routes import console_router
from app.db.store import Store
from app.tms.client import TmsClient
from app.worker.poller import Poller

ROOT = Path(__file__).resolve().parents[1]
logger = logging.getLogger(__name__)
templates = Jinja2Templates(directory=str(ROOT / "web" / "templates"))


class Incoming(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    message_id: UUID


def create_app(store=None, tms=None, start_worker=True):
    store = store or Store()
    owned_tms = tms is None
    poller = None
    clients = TmsClients(store)

    @asynccontextmanager
    async def lifespan(app):
        nonlocal tms, poller
        async def initialize():
            nonlocal tms, poller
            await asyncio.to_thread(store.initialize)
            tms = tms or TmsClient(operations=store)
            poller = Poller(store, tms)
            if start_worker:
                poller.start()
            app.state.ready = True

        async def bootstrap():
            while not app.state.ready:
                try:
                    await initialize()
                except Exception as exc:
                    app.state.ready = False
                    logger.error("Startup initialization failed (%s); retrying in 10 seconds",
                                 type(exc).__name__)
                    await asyncio.sleep(10)

        task = None
        if start_worker:
            task = asyncio.create_task(bootstrap())
        else:
            await initialize()
        try:
            yield
        finally:
            if task:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
            if poller:
                await asyncio.to_thread(poller.close)
            if owned_tms and tms:
                tms.close()

    app = FastAPI(lifespan=lifespan)
    app.state.ready = False
    app.mount("/static", StaticFiles(directory=str(ROOT / "static")), name="static")

    @app.middleware("http")
    async def wait_for_initialization(request, call_next):
        if not app.state.ready and request.url.path not in ("/health", "/health/ready"):
            return JSONResponse({"detail": "Service is starting"}, status_code=503)
        return await call_next(request)

    def get_conversation(cid):
        row = store.conversation(cid)
        if not row:
            raise HTTPException(404, "Conversation not found")
        return row

    @app.get("/health")
    def health():
        return {"service": "ok", "ready": app.state.ready, "last_poll_ok": bool(poller and poller.last_ok)}

    @app.get("/health/ready")
    def ready():
        if app.state.ready:
            try:
                store.ping()
                return {"ready": True}
            except Exception:
                pass
        return JSONResponse({"ready": False}, status_code=503)

    @app.get("/")
    def home():
        return RedirectResponse("/console")

    @app.get("/chat/{token}")
    def chat(request: Request, token: str):
        cid = UUID(conversation_from_token(token))
        row = get_conversation(cid)
        return templates.TemplateResponse(request=request, name="chat.html",
                                          context={"row": row, "token": token})

    @app.get("/chat/{token}/messages")
    def messages(token: str):
        cid = UUID(conversation_from_token(token))
        row = get_conversation(cid)
        return {"messages": row["messages"], "status": row["state"]["status"]}

    @app.post("/chat/{token}/messages")
    def send(token: str, incoming: Incoming):
        cid = UUID(conversation_from_token(token))
        get_conversation(cid)
        text = incoming.text.strip()
        if not text:
            raise HTTPException(400, "Message is empty")
        receive(store, clients.for_conversation(cid, tms), cid, text, str(incoming.message_id))
        return messages(token)

    app.include_router(console_router(store, templates, get_conversation))
    if os.getenv("EVAL_HOOKS", "").lower() == "true":
        app.include_router(eval_router(store, clients))
    return app


app = create_app()
