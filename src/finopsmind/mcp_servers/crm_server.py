"""Salesforce source module: licence inventory and cost.

Live when FINOPSMIND_SFDC_INSTANCE_URL and FINOPSMIND_SFDC_TOKEN are set (OAuth client credentials flow);
FINOPSMIND_SFDC_PRICES holds monthly price per seat by licence name, e.g. {"Salesforce": 150}.
Otherwise serves synthetic data.
"""

from __future__ import annotations

import json
import os
from datetime import date

from mcp.server.mcpserver import MCPServer

from ..connectors.salesforce import SalesforceConnector
from ..connectors.synthetic import SyntheticConnector
from ..secret_store import get_secret
from .source import build_source_server, run


def _synthetic(start: date, end: date):
    syn = SyntheticConnector()
    resources = [r for r in syn.fetch_resources() if r.provider.value == "saas"]
    ids = {r.id for r in resources}
    return resources, [c for c in syn.fetch_costs(start, end) if c.resource_id in ids]


def _live():
    url, token = os.getenv("FINOPSMIND_SFDC_INSTANCE_URL"), get_secret("FINOPSMIND_SFDC_TOKEN")
    if not (url and token):
        return None
    conn = SalesforceConnector(url, token, json.loads(os.getenv("FINOPSMIND_SFDC_PRICES", '{"Salesforce": 150}')))
    return lambda start, end: (conn.fetch_resources(), conn.fetch_costs(start, end))


def build_server() -> MCPServer:
    return build_source_server("salesforce", "Salesforce licence inventory and cost.", _live, _synthetic)


def main() -> None:
    run(build_server())


if __name__ == "__main__":
    main()
