"""Shared ERP logic: turn IT supplier invoices into normalised contract resources and amortised daily costs.

Oracle Fusion and SAP S/4HANA differ only in how invoice lines are fetched; everything after that is here.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from ..models import CostRecord, Provider, Resource


@dataclass
class InvoiceLine:
    supplier: str
    amount: float  # GBP
    invoice_date: date
    period_days: int  # service period the invoice covers (30 monthly, 365 annual)
    cost_centre: str | None = None
    description: str = ""


def _slug(text: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in text.lower()).strip("-")


def to_resources(
    lines: list[InvoiceLine], source_system: str, cost_centre_to_app: dict[str, str] | None = None
) -> list[Resource]:
    mapping = cost_centre_to_app or {}
    by_supplier: dict[str, InvoiceLine] = {}
    for ln in lines:
        by_supplier.setdefault(ln.supplier, ln)
    return [
        Resource(
            id=f"{source_system}-{_slug(s)}",
            provider=Provider.ERP,
            service="it_contract",
            name=f"{s} ({source_system})",
            vendor=s,
            source_system=source_system,
            application=mapping.get(ln.cost_centre or ""),
            tags={"cost_centre": ln.cost_centre} if ln.cost_centre else {},
        )
        for s, ln in by_supplier.items()
    ]


def amortise(lines: list[InvoiceLine], source_system: str, start: date, end: date) -> list[CostRecord]:
    """Spread each invoice evenly over its service period, clipped to the requested window."""
    daily: dict[tuple[str, date], float] = defaultdict(float)
    for ln in lines:
        per_day = ln.amount / ln.period_days
        for i in range(ln.period_days):
            d = ln.invoice_date + timedelta(days=i)
            if start <= d <= end:
                daily[(f"{source_system}-{_slug(ln.supplier)}", d)] += per_day
    return [CostRecord(resource_id=rid, day=d, amount=round(a, 2)) for (rid, d), a in sorted(daily.items())]
