"""App modernisation MCP server: application portfolio plus a 6R disposition, weighted by real run cost.

It owns the portfolio attributes (business value, technical health, licence model). Run cost comes from the
cost server's `app_costs` tool, passed in by the agent, so the two modules stay independently deployable.
"""

from __future__ import annotations

import sys

from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel

# Synthetic portfolio for the fictional insurer. Scores 1 (low) to 5 (high).
PORTFOLIO = {
    "claims-portal": {"business_value": 5, "tech_health": 2, "cloud_ready": 3, "commodity": False},
    "policy-admin": {"business_value": 5, "tech_health": 1, "cloud_ready": 1, "commodity": False},
    "fraud-scoring": {"business_value": 4, "tech_health": 4, "cloud_ready": 5, "commodity": False},
    "broker-gateway": {"business_value": 3, "tech_health": 3, "cloud_ready": 4, "commodity": True},
    "data-lake": {"business_value": 2, "tech_health": 3, "cloud_ready": 4, "commodity": False},
}


class Disposition(BaseModel):
    application: str
    disposition: str  # retain | rehost | replatform | refactor | repurchase | retire
    monthly_cost: float
    rationale: str


def disposition(app: str, attrs: dict, monthly_cost: float) -> Disposition:
    bv, th, cr = attrs["business_value"], attrs["tech_health"], attrs["cloud_ready"]
    if bv <= 2 and monthly_cost > 0:
        d, why = "retire", "Low business value relative to run cost."
    elif attrs["commodity"]:
        d, why = "repurchase", "Commodity capability; SaaS is likely cheaper than running it."
    elif bv >= 4 and th <= 2:
        d, why = "refactor", "High value but poor technical health; invest to modernise."
    elif cr >= 4 and th >= 4:
        d, why = "retain", "Healthy and cloud native already; optimise cost only."
    elif cr >= 3:
        d, why = "replatform", "Move to managed services to cut operational cost."
    else:
        d, why = "rehost", "Lift and shift first, then reassess."
    return Disposition(application=app, disposition=d, monthly_cost=monthly_cost, rationale=why)


def build_server() -> MCPServer:
    server = MCPServer("finopsmind-appmod", instructions="Application portfolio and 6R dispositions.")

    @server.tool()
    def portfolio() -> dict:
        """Application portfolio attributes."""
        return PORTFOLIO

    @server.tool()
    def recommend(app_costs: dict[str, float]) -> list[dict]:
        """6R disposition per application, ordered by monthly run cost. Pass the cost server's app_costs."""
        out = [disposition(a, attrs, app_costs.get(a, 0.0)) for a, attrs in PORTFOLIO.items()]
        return [d.model_dump() for d in sorted(out, key=lambda d: -d.monthly_cost)]

    return server


def main() -> None:
    build_server().run("streamable-http" if "--http" in sys.argv else "stdio")


if __name__ == "__main__":
    main()
