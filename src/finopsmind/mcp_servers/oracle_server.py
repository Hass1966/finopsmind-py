"""Oracle Fusion source module: IT supplier spend from Payables.

Live when FINOPSMIND_ORACLE_URL and FINOPSMIND_ORACLE_TOKEN are set; FINOPSMIND_ORACLE_IT_SUPPLIERS is a JSON
list of supplier names that count as IT spend. Otherwise serves synthetic data.
"""

from __future__ import annotations

import json
import os

from mcp.server.mcpserver import MCPServer

from ..connectors.oracle_fusion import OracleFusionConnector
from ..connectors.synthetic import CC_TO_APP, erp_snapshot
from ..secret_store import get_secret
from .source import build_source_server, run


def _live():
    url, token = os.getenv("FINOPSMIND_ORACLE_URL"), get_secret("FINOPSMIND_ORACLE_TOKEN")
    if not (url and token):
        return None
    conn = OracleFusionConnector(url, token, json.loads(os.getenv("FINOPSMIND_ORACLE_IT_SUPPLIERS", "[]")), CC_TO_APP)
    return lambda start, end: (conn.fetch_resources(start, end), conn.fetch_costs(start, end))


def build_server() -> MCPServer:
    return build_source_server(
        "oracle_fusion",
        "Oracle Fusion Cloud ERP: IT supplier invoices, amortised to daily cost.",
        _live,
        lambda start, end: erp_snapshot("oracle_fusion", start, end),
    )


def main() -> None:
    run(build_server())


if __name__ == "__main__":
    main()

