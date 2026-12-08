"""Synthetic estate generator: a fictional insurer, 'Northwind Mutual', across AWS, Azure and Salesforce.

All data is invented. No client or employer data is used anywhere in this project.
"""

from __future__ import annotations

import random
from datetime import date, timedelta

from ..config import get_settings
from ..models import CostRecord, Provider, Resource
from ..store import Store

APPS = ["claims-portal", "policy-admin", "fraud-scoring", "broker-gateway", "data-lake"]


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
                records.append(CostRecord(resource_id=r.id, day=day, amount=round(daily, 2)))
            day += timedelta(days=1)
        return records


def seed(store: Store, days: int = 30) -> dict[str, int]:
    conn = SyntheticConnector()
    end = date.today()
    store.reset()
    n_res = store.upsert_resources(conn.fetch_resources())
    n_cost = store.add_costs(conn.fetch_costs(end - timedelta(days=days - 1), end))
    return {"resources": n_res, "cost_records": n_cost}


def main() -> None:
    print(seed(Store(get_settings().database_url)))


if __name__ == "__main__":
    main()
