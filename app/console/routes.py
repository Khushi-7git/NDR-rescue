"""Desk inbox and takeover views."""
from uuid import UUID

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi import Depends
from app.console.auth import require_desk, chat_token
from app.agent.costs import dashboard_summary


def console_router(store, templates, get_conversation):
    router = APIRouter(prefix="/console")

    @router.get("", dependencies=[Depends(require_desk)])
    def console(request: Request):
        metrics = store.metrics()
        rows = store.inbox()
        calls = sum(row["state"].get("llm_calls", 0) for row in rows)
        return templates.TemplateResponse(request=request, name="console.html", context={
            "rows": rows, "metrics": metrics, **dashboard_summary(metrics, calls)})

    @router.get("/{cid}", dependencies=[Depends(require_desk)])
    def detail(request: Request, cid: UUID):
        return templates.TemplateResponse(request=request, name="detail.html",
                                          context={"row": get_conversation(cid),
                                                   "token": chat_token(cid)})

    @router.post("/{cid}/take", dependencies=[Depends(require_desk)])
    def take(cid: UUID, action: str = Form(...)):
        get_conversation(cid)
        if action not in ("take", "release"):
            raise HTTPException(400, "Unknown action")
        store.desk(cid, action == "take")
        return RedirectResponse(f"/console/{cid}", status_code=303)

    @router.post("/{cid}/reply", dependencies=[Depends(require_desk)])
    def reply(cid: UUID, template: str = Form(...)):
        get_conversation(cid)
        if not store.desk_message(cid, template):
            raise HTTPException(400, "Template unavailable")
        return RedirectResponse(f"/console/{cid}", status_code=303)

    return router
