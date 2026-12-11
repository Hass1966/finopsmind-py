"""SAP S/4HANA source module: IT spend from journal entry line items.

Live when FINOPSMIND_S4_URL and FINOPSMIND_S4_TOKEN are set; FINOPSMIND_S4_IT_GL_ACCOUNTS is a JSON list of
the GL accounts used for IT spend. Otherwise serves synthetic data.
"""

from __future__ import annotations

import json
import os

from mcp.server.mcpserver import MCPServer

from ..connectors.s4hana import S4HanaConnector
from ..connectors.synthetic import CC_TO_APP, erp_snapshot
from ..secret_store import get_secret
from .source import build_source_server, run


def _live():
    url, token = os.getenv("FINOPSMIND_S4_URL"), get_secret("FINOPSMIND_S4_TOKEN")
    if not (url and token):
        return None
    conn = S4HanaConnector(url, token, json.loads(os.getenv("FINOPSMIND_S4_IT_GL_ACCOUNTS", "[]")), CC_TO_APP)
    return lambda start, end: (conn.fetch_resources(start, end), conn.fetch_costs(start, end))


def build_server() -> MCPServer:
    return build_source_server(
        "s4hana",
        "SAP S/4HANA: IT spend from journal entry line items, amortised to daily cost.",
        _live,
        lambda start, end: erp_snapshot("s4hana", start, end),
    )


def main() -> None:
    run(build_server())


if __name__ == "__main__":
    main()
