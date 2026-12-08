"""Synthetic estate generator: a fictional insurer, 'Northwind Mutual', across AWS, Azure and Salesforce.

All data is invented. No client or employer data is used anywhere in this project.
"""

from __future__ import annotations

import random
from datetime import date, timedelta

from ..config import get_settings
from ..models import CostRecord, Provider, Resource
from ..store import Store
from .erp_common import InvoiceLine, amortise, to_resources

APPS = ["claims-portal", "policy-admin", "fraud-scoring", "broker-gateway", "data-lake"]
SPIKE_RESOURCE = "aws-vm-004"  # a cost spike in the last 5 days, for the learning loop agent to find
CC_TO_APP = {"CC-210": "claims-portal", "CC-220": "policy-admin", "CC-300": "data-lake"}

# IT suppliers as booked in each ERP. The UK insurer runs Oracle Fusion; its acquired Irish broker runs
# S/4HANA. "Fabrikam Observability" is contracted twice, once in each ledger: a consolidation opportunity.
ERP_SUPPLIERS = {
    "oracle_fusion": [
        ("Fabrikam Observability", 9000.0, 30, "CC-210"),
        ("Contoso Backup Services", 4200.0, 30, "CC-220"),
        ("Northwind Print Managed Service", 2600.0, 30, None),
    ],
    "s4hana": [
        ("Fabrikam Observability", 5400.0, 30, "CC-300"),
        ("Tailspin Document Archive", 3100.0, 30, "CC-220"),
    ],
}
# Contracts close to renewal (days), used by the renegotiation rule.
RENEWALS = {"Contoso Backup Services": 45, "Tailspin Document Archive": 200}


def erp_lines(system: str, start: date, end: date) -> list[InvoiceLine]:
    """Monthly invoices covering the window, as an ERP would hold them."""
    out, d = [], start - timedelta(days=30)
    while d <= end:
        for supplier, amount, period, cc in ERP_SUPPLIERS[system]:
            out.append(InvoiceLine(supplier, amount, d, period, cc, "IT services"))
        d += timedelta(days=30)
    return out


def erp_snapshot(system: str, start: date, end: date) -> tuple[list[Resource], list[CostRecord]]:
    lines = erp_lines(system, start, end)
    resources = to_resources(lines, system, CC_TO_APP)
    for r in resources:
        r.renewal_days = RENEWALS.get(r.vendor or "")
        r.tags.setdefault("owner", "it-procurement")
    return resources, amortise(lines, system, start, end)


class SyntheticConnector:
    name = "synthetic"

    def __init__(self, seed: int = 42):
        self.rng = random.Random(seed)
        self._resources = self._build()

    def _tags(self, app: str, complete: bool) -> dict[str, str]:
        tags = {"application": app, "owner": f"{app}-team", "cost_centre": "CC-100"}
        if not complete:
            tags.pop(self.rng.choice(list(tags)))
        return tags

    def _build(self) -> list[Resource]:
        rng, out = self.rng, []
        for i in range(24):
            app = APPS[i % len(APPS)]
            provider = Provider.AWS if i % 2 == 0 else Provider.AZURE
            env = "prod" if i % 3 == 0 else "nonprod"
            out.append(
                Resource(
                    id=f"{provider.value}-vm-{i:03d}",
                    provider=provider,
                    service="ec2" if provider is Provider.AWS else "vm",
                    name=f"{app}-{env}-{i:03d}",
                    region="eu-west-2" if provider is Provider.AWS else "uksouth",
                    environment=env,
                    application=app,
                    tags=self._tags(app, complete=rng.random() > 0.25),
                    size=rng.choice(["m5.2xlarge", "D8s_v5", "m5.xlarge", "D4s_v5"]),
                    avg_cpu_pct=round(rng.choice([0.8, 4.5, 11.0, 35.0, 62.0]), 1),
                    always_on=env == "nonprod" and rng.random() > 0.3,
                )
            )
        for i in range(6):
            out.append(
                Resource(
                    id=f"aws-ebs-{i:03d}",
                    provider=Provider.AWS,
                    service="ebs",
                    name=f"vol-{i:03d}",
                    application=APPS[i % len(APPS)],
                    tags=self._tags(APPS[i % len(APPS)], True),
                    attached=i % 2 == 0,
                )
            )
        for i in range(4):
            out.append(
                Resource(
                    id=f"azure-blob-{i:03d}",
                    provider=Provider.AZURE,
                    service="blob",
                    name=f"archive{i}",
                    application="data-lake",
                    tags=self._tags("data-lake", True),
                    last_accessed_days=[30, 400, 900, 120][i],
                )
            )
        out.append(
            Resource(
                id="sfdc-sales-cloud",
                provider=Provider.SAAS,
                service="salesforce_licence",
                name="Salesforce Sales Cloud",
                application="broker-gateway",
                seats_assigned=250,
                seats_active=181,
            )
        )
        return out

    def fetch_resources(self) -> list[Resource]:
        return list(self._resources)

    def fetch_costs(self, start: date, end: date) -> list[CostRecord]:
        base = {
            "ec2": 9.0, "vm": 8.5, "ebs": 1.6, "blob": 3.2, "salesforce_licence": 1250.0,
        }
        records, day = [], start
        while day <= end:
            for r in self._resources:
                daily = base[r.service] * (1 + self.rng.uniform(-0.1, 0.1))
                if r.size and ("2x" in r.size or "D8" in r.size):
                    daily *= 2
                if r.id == SPIKE_RESOURCE and day > end - timedelta(days=5):
                    daily *= 3
                records.append(CostRecord(resource_id=r.id, day=day, amount=round(daily, 2)))
            day += timedelta(days=1)
        return records


def seed(store: Store, days: int = 30) -> dict[str, int]:
    """Seed the cloud estate (AWS, Azure). SaaS and ERP spend arrive through their own source modules."""
    conn = SyntheticConnector()
    end = date.today()
    store.reset()
    cloud = [r for r in conn.fetch_resources() if r.provider in {Provider.AWS, Provider.AZURE}]
    ids = {r.id for r in cloud}
    n_res = store.upsert_resources(cloud)
    n_cost = store.add_costs([c for c in conn.fetch_costs(end - timedelta(days=days - 1), end) if c.resource_id in ids])
    return {"resources": n_res, "cost_records": n_cost}


def main() -> None:
    print(seed(Store(get_settings().database_url)))


if __name__ == "__main__":
    main()
