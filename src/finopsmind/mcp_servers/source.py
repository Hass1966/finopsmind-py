"""Source module pattern. Every spend source (Salesforce, Oracle Fusion, S/4HANA, and later ServiceNow or
Workday) is its own MCP server exposing the SAME contract:

    spend_snapshot(days) -> {"source", "mode", "resources", "costs"}

So the ingestion agent can loop over any number of sources without knowing what they are. Adding a source
means writing one connector and one five-line server; nothing else changes.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from datetime import date, timedelta

from mcp.server.mcpserver import MCPServer

from ..models import CostRecord, Resource

Snapshot = Callable[[date, date], tuple[list[Resource], list[CostRecord]]]


def build_source_server(
    name: str, description: str, live: Callable[[], Snapshot | None], synthetic: Snapshot
) -> MCPServer:
    server = MCPServer(f"finopsmind-{name}", instructions=description)

    @server.tool()
    def spend_snapshot(days: int = 30) -> dict:
        """Resources and daily costs from this source, normalised for the cost module's ingest tool."""
        end = date.today()
        start = end - timedelta(days=days - 1)
        fetch = live()
        resources, costs = (fetch or synthetic)(start, end)
        return {
            "source": name,
            "mode": "live" if fetch else "synthetic",
            "resources": [r.model_dump(mode="json") for r in resources],
            "costs": [c.model_dump(mode="json") for c in costs],
        }

    return server


def run(server: MCPServer) -> None:
    server.run("streamable-http" if "--http" in sys.argv else "stdio")
