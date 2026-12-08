"""SAP S/4HANA connector: IT spend from journal entry line items, via the standard OData API.

Service: API_JOURNALENTRYITEMBASIC_SRV, entity A_JournalEntryItemBasic (released API on SAP Business
Accelerator Hub). Filter on the GL accounts your chart of accounts uses for IT spend (software, cloud,
support, hardware). Auth: OAuth or a communication user via a communication arrangement. Read only.
Verify field names against your S/4HANA release.
"""

from __future__ import annotations

from datetime import date

import httpx

from ..models import CostRecord, Resource
from .erp_common import InvoiceLine, amortise, to_resources

SERVICE = "/sap/opu/odata/sap/API_JOURNALENTRYITEMBASIC_SRV/A_JournalEntryItemBasic"


class S4HanaConnector:
    name = "s4hana"

    def __init__(
        self,
        base_url: str,
        token: str,
        it_gl_accounts: list[str],
        cost_centre_to_app: dict[str, str] | None = None,
        default_period_days: int = 30,
    ):
        self.base_url, self.headers = base_url.rstrip("/"), {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
        }
        self.gl_accounts, self.mapping = it_gl_accounts, cost_centre_to_app or {}
        self.default_period_days = default_period_days

    def _lines(self, start: date, end: date) -> list[InvoiceLine]:
        accounts = " or ".join(f"GLAccount eq '{a}'" for a in self.gl_accounts)
        flt = (
            f"({accounts}) and PostingDate ge datetime'{start.isoformat()}T00:00:00' "
            f"and PostingDate le datetime'{end.isoformat()}T23:59:59' and DebitCreditCode eq 'S'"
        )
        params = {
            "$filter": flt,
            "$select": "Supplier,AmountInCompanyCodeCurrency,PostingDate,CostCenter,DocumentItemText",
            "$format": "json",
        }
        url, out = f"{self.base_url}{SERVICE}", []
        while url:
            r = httpx.get(url, params=params, headers=self.headers, timeout=60)
            r.raise_for_status()
            d = r.json()["d"]
            for item in d["results"]:
                out.append(
                    InvoiceLine(
                        supplier=item.get("Supplier") or item.get("DocumentItemText") or "unknown",
                        amount=float(item["AmountInCompanyCodeCurrency"]),
                        invoice_date=_odata_date(item["PostingDate"]),
                        period_days=self.default_period_days,
                        cost_centre=item.get("CostCenter"),
                    )
                )
            url, params = d.get("__next"), None  # server driven paging
        return out

    def fetch_resources(self, start: date, end: date) -> list[Resource]:
        return to_resources(self._lines(start, end), self.name, self.mapping)

    def fetch_costs(self, start: date, end: date) -> list[CostRecord]:
        return amortise(self._lines(start, end), self.name, start, end)


def _odata_date(value: str) -> date:
    """OData v2 dates look like /Date(1733616000000)/."""
    if value.startswith("/Date("):
        from datetime import UTC, datetime

        ms = int(value[6:-2].split("+")[0])
        return datetime.fromtimestamp(ms / 1000, tz=UTC).date()
    return date.fromisoformat(value[:10])
