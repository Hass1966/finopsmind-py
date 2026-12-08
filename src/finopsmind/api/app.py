"""HTTP API for the UI and for non-MCP consumers. Behind an ALB on AWS or Container Apps ingress on Azure."""

from __future__ import annotations

from fastapi import FastAPI
from pydantic import BaseModel

from ..agents import Supervisor
from ..config import get_settings
from ..connectors.synthetic import seed
from ..llm import get_llm
from ..mcp_servers import appmod_server, cost_server, crm_server, oracle_server, remediation_server, sap_server
from ..store import Store

settings = get_settings()
store = Store(settings.database_url)
app = FastAPI(title="FinOpsMind", version="0.1.0")


class ReviewRequest(BaseModel):
    question: str = "Summarise savings and what needs my approval."


remediation = remediation_server.build_server()  # keeps its approval queue across requests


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


@app.get("/healthz")
def healthz() -> dict:
    return {"status": "ok", "llm": settings.llm_provider}


@app.post("/demo/seed")
def demo_seed() -> dict:
    return seed(store)


@app.get("/costs/summary")
def costs_summary(group_by: str = "provider") -> list[dict]:
    return store.cost_summary(group_by)


@app.post("/review")
async def review(req: ReviewRequest) -> dict:
    return (await _supervisor().review(req.question)).to_dict()


def main() -> None:
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8080)


if __name__ == "__main__":
    main()
