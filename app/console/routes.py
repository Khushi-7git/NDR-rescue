"""Desk inbox and takeover views."""
from uuid import UUID

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from app.agent.costs import cost_summary


def console_router(store, templates, get_conversation):
    router = APIRouter(prefix="/console")

    @router.get("")
    def console(request: Request):
        metrics = store.metrics()
        rows = store.inbox()
        calls = sum(row["state"].get("llm_calls", 0) for row in rows)
        return templates.TemplateResponse(request=request, name="console.html", context={
            "rows": rows, "metrics": metrics,
            "cost": cost_summary(calls, metrics["rescue_actions"], metrics["channel_sends"])})

    @router.get("/{cid}")
    def detail(request: Request, cid: UUID):
        return templates.TemplateResponse(request=request, name="detail.html", context={"row": get_conversation(cid)})

    @router.post("/{cid}/take")
    def take(cid: UUID, action: str = Form(...)):
        get_conversation(cid)
        if action not in ("take", "release"):
            raise HTTPException(400, "Unknown action")
        store.desk(cid, action == "take")
        return RedirectResponse(f"/console/{cid}", status_code=303)

    @router.post("/{cid}/reply")
    def reply(cid: UUID, template: str = Form(...)):
        get_conversation(cid)
        if not store.desk_message(cid, template):
            raise HTTPException(400, "Template unavailable")
        return RedirectResponse(f"/console/{cid}", status_code=303)

    return router
