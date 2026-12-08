"""Salesforce connector: licence utilisation as a cost source, so SaaS sits alongside cloud spend (TBM view).

Uses the REST API with an OAuth access token (client credentials flow). Licence cost per seat is supplied
by config because Salesforce does not expose contract prices through its API.
"""

from __future__ import annotations

from datetime import date, timedelta

import httpx

from ..models import CostRecord, Provider, Resource

API_VERSION = "v61.0"


class SalesforceConnector:
    name = "salesforce"

    def __init__(self, instance_url: str, access_token: str, monthly_price_per_seat: dict[str, float]):
        self.base = f"{instance_url}/services/data/{API_VERSION}"
        self.headers = {"Authorization": f"Bearer {access_token}"}
        self.prices = monthly_price_per_seat

    def _soql(self, q: str) -> list[dict]:
        r = httpx.get(f"{self.base}/query", params={"q": q}, headers=self.headers, timeout=30)
        r.raise_for_status()
        return r.json()["records"]

    def fetch_resources(self) -> list[Resource]:
        licences = self._soql("SELECT Name, TotalLicenses, UsedLicenses FROM UserLicense")
        cutoff = (date.today() - timedelta(days=90)).isoformat()
        active = self._soql(
            "SELECT Profile.UserLicense.Name lic, COUNT(Id) n FROM User "
            f"WHERE IsActive = true AND LastLoginDate >= {cutoff}T00:00:00Z "
            "GROUP BY Profile.UserLicense.Name"
        )
        active_by = {a["lic"]: a["n"] for a in active}
        return [
            Resource(
                id=f"sfdc-{lic['Name'].lower().replace(' ', '-')}",
                provider=Provider.SAAS,
                service="salesforce_licence",
                name=f"Salesforce {lic['Name']}",
                seats_assigned=lic["UsedLicenses"],
                seats_active=active_by.get(lic["Name"], 0),
            )
            for lic in licences
            if lic["Name"] in self.prices
        ]

    def fetch_costs(self, start: date, end: date) -> list[CostRecord]:
        out, day = [], start
        resources = self.fetch_resources()
        while day <= end:
            for r in resources:
                lic = r.name.removeprefix("Salesforce ")
                daily = (r.seats_assigned or 0) * self.prices[lic] / 30
                out.append(CostRecord(resource_id=r.id, day=day, amount=round(daily, 2)))
            day += timedelta(days=1)
        return out
