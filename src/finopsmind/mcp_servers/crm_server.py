"""CRM MCP server: exposes Salesforce licence data in the platform's normalised shape.

The agent calls `licence_snapshot` here, then hands the result to the cost server's `ingest` tool.
That handoff is the point: modules never share a database, only MCP contracts.
Set FINOPSMIND_SFDC_INSTANCE_URL and FINOPSMIND_SFDC_TOKEN for live data; otherwise it serves synthetic data.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import date, timedelta

from mcp.server.mcpserver import MCPServer

from ..connectors.salesforce import SalesforceConnector
from ..connectors.synthetic import SyntheticConnector


def _connector():
    url, token = os.getenv("FINOPSMIND_SFDC_INSTANCE_URL"), os.getenv("FINOPSMIND_SFDC_TOKEN")
    if url and token:
        prices = json.loads(os.getenv("FINOPSMIND_SFDC_PRICES", '{"Salesforce": 150}'))
        return SalesforceConnector(url, token, prices)
    return None


def build_server() -> MCPServer:
    server = MCPServer("finopsmind-crm", instructions="Salesforce licence inventory and cost.")

    @server.tool()
    def licence_snapshot(days: int = 30) -> dict:
        """Licence resources and daily costs, normalised for the cost server's ingest tool."""
        end = date.today()
        start = end - timedelta(days=days - 1)
        live = _connector()
        if live is not None:
            resources, costs = live.fetch_resources(), live.fetch_costs(start, end)
        else:
            syn = SyntheticConnector()
            resources = [r for r in syn.fetch_resources() if r.provider.value == "saas"]
            ids = {r.id for r in resources}
            costs = [c for c in syn.fetch_costs(start, end) if c.resource_id in ids]
        return {
            "source": "salesforce" if live else "synthetic",
            "resources": [r.model_dump(mode="json") for r in resources],
            "costs": [c.model_dump(mode="json") for c in costs],
        }

    return server


def main() -> None:
    build_server().run("streamable-http" if "--http" in sys.argv else "stdio")


if __name__ == "__main__":
    main()
