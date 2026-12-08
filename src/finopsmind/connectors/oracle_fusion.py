"""Oracle Fusion Cloud ERP connector: IT supplier invoices from Payables, via the Fusion REST API.

Endpoint: /fscmRestApi/resources/11.13.18.05/invoices (Payables Invoices REST resource).
Auth: OAuth bearer token (or basic auth for a technical user). Read only: needs the AP inquiry privilege.
Which suppliers count as IT is decided by a supplier list or by the distribution's natural account range,
supplied by config. Verify field names against your Fusion release.
"""

from __future__ import annotations

from datetime import date

import httpx

from ..models import CostRecord, Resource
from .erp_common import InvoiceLine, amortise, to_resources

RESOURCE = "/fscmRestApi/resources/11.13.18.05/invoices"


class OracleFusionConnector:
    name = "oracle_fusion"

    def __init__(
        self,
        base_url: str,
        token: str,
        it_suppliers: list[str],
        cost_centre_to_app: dict[str, str] | None = None,
        default_period_days: int = 30,
    ):
        self.base_url, self.headers = base_url.rstrip("/"), {"Authorization": f"Bearer {token}"}
        self.it_suppliers, self.mapping = it_suppliers, cost_centre_to_app or {}
        self.default_period_days = default_period_days

    def _lines(self, start: date, end: date) -> list[InvoiceLine]:
        out: list[InvoiceLine] = []
        offset, limit = 0, 500
        while True:
            params = {
                "q": f"InvoiceDate >= '{start.isoformat()}' and InvoiceDate <= '{end.isoformat()}'",
                "fields": "Supplier,InvoiceAmount,InvoiceDate,Description",
                "limit": limit,
                "offset": offset,
                "onlyData": "true",
            }
            r = httpx.get(f"{self.base_url}{RESOURCE}", params=params, headers=self.headers, timeout=60)
            r.raise_for_status()
            body = r.json()
            for item in body.get("items", []):
                if item["Supplier"] not in self.it_suppliers:
                    continue
                out.append(
                    InvoiceLine(
                        supplier=item["Supplier"],
                        amount=float(item["InvoiceAmount"]),
                        invoice_date=date.fromisoformat(item["InvoiceDate"][:10]),
                        period_days=self.default_period_days,
                        description=item.get("Description") or "",
                    )
                )
            if not body.get("hasMore"):
                return out
            offset += limit

    def fetch_resources(self, start: date, end: date) -> list[Resource]:
        return to_resources(self._lines(start, end), self.name, self.mapping)

    def fetch_costs(self, start: date, end: date) -> list[CostRecord]:
        return amortise(self._lines(start, end), self.name, start, end)
