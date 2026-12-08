"""HTTP API for the React UI and for non-MCP consumers. Behind an ALB on AWS or Container Apps ingress on Azure.

The API never touches module internals: approvals go through the remediation module's MCP tools, exactly as
an agent or an external MCP client would.
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from mcp.client.client import Client
from pydantic import BaseModel

from ..agents import Supervisor
from ..config import get_settings
from ..connectors.synthetic import seed
from ..llm import get_llm
from ..mcp_servers import appmod_server, cost_server, crm_server, oracle_server, remediation_server, sap_server
from ..store import Store

settings = get_settings()
store = Store(settings.database_url)
app = FastAPI(title="FinOpsMind", version="0.2.0")
remediation = remediation_server.build_server()  # one instance, so its approval queue survives across requests
_latest: dict = {}


class ReviewRequest(BaseModel):
    question: str = "Summarise savings and what needs my approval."


class Decision(BaseModel):
    approver: str
    reason: str = ""


def _supervisor() -> Supervisor:
    servers = {
        "cost": cost_server.build_server(store),
        "salesforce": crm_server.build_server(),
        "oracle_fusion": oracle_server.build_server(),
        "s4hana": sap_server.build_server(),
        "appmod": appmod_server.build_server(),
        "remediation": remediation,
    }
    return Supervisor(servers, get_llm(settings.llm_provider, settings.llm_model))


async def _remediation(tool: str, args: dict | None = None) -> list[dict]:
    async with Client(remediation) as c:
        res = await c.call_tool(tool, args or {})
    if res.is_error:
        raise HTTPException(400, res.content[0].text if res.content else "remediation error")
    return [json.loads(b.text) for b in res.content]


@app.get("/api/healthz")
def healthz() -> dict:
    return {"status": "ok", "llm": settings.llm_provider, "dry_run": settings.dry_run}


@app.post("/api/demo/seed")
def demo_seed() -> dict:
    return seed(store)


@app.get("/api/costs/summary")
def costs_summary(group_by: str = "provider") -> list[dict]:
    if group_by not in {"provider", "service", "application", "environment"}:
        raise HTTPException(400, "group_by must be provider, service, application or environment")
    return store.cost_summary(group_by)


@app.post("/api/review")
async def review(req: ReviewRequest) -> dict:
    global _latest
    _latest = (await _supervisor().review(req.question)).to_dict()
    return _latest


@app.get("/api/review/latest")
def latest() -> dict:
    return _latest


@app.get("/api/approvals")
async def approvals() -> list[dict]:
    return await _remediation("pending")


@app.get("/api/actions")
async def actions() -> list[dict]:
    return await _remediation("history")


@app.post("/api/approvals/{action_id}/approve")
async def approve(action_id: str, d: Decision) -> dict:
    return (await _remediation("approve", {"action_id": action_id, "approver": d.approver}))[0]


@app.post("/api/approvals/{action_id}/reject")
async def reject(action_id: str, d: Decision) -> dict:
    args = {"action_id": action_id, "approver": d.approver, "reason": d.reason or "Rejected in UI"}
    return (await _remediation("reject", args))[0]


# Serve the built React UI (ui/dist) when present, so one container serves both.
_dist = Path(__file__).resolve().parents[3] / "ui" / "dist"
if _dist.exists():
    app.mount("/assets", StaticFiles(directory=_dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        return FileResponse(_dist / "index.html")


def main() -> None:
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8080)


if __name__ == "__main__":
    main()
