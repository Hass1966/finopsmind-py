"""Azure connector: Cost Management Query API for spend, Resource Graph for inventory.

Read only. Uses DefaultAzureCredential, so managed identity in Azure Container Apps and az login locally.
"""

from __future__ import annotations

from datetime import date, datetime

from ..models import CostRecord, Resource


class AzureConnector:
    name = "azure"

    def __init__(self, subscription_id: str):
        from azure.identity import DefaultAzureCredential  # pip install finopsmind[azure]
        from azure.mgmt.costmanagement import CostManagementClient

        self.scope = f"/subscriptions/{subscription_id}"
        self.client = CostManagementClient(DefaultAzureCredential())

    def fetch_resources(self) -> list[Resource]:
        # TODO: Azure Resource Graph query for VMs, disks and storage accounts.
        return []

    def fetch_costs(self, start: date, end: date) -> list[CostRecord]:
        query = {
            "type": "ActualCost",
            "timeframe": "Custom",
            "timePeriod": {"from": start.isoformat(), "to": end.isoformat()},
            "dataset": {
                "granularity": "Daily",
                "aggregation": {"totalCost": {"name": "Cost", "function": "Sum"}},
                "grouping": [{"type": "Dimension", "name": "ResourceId"}],
            },
        }
        result = self.client.query.usage(self.scope, query)
        cols = [c.name for c in result.columns]
        out: list[CostRecord] = []
        for row in result.rows:
            rec = dict(zip(cols, row, strict=True))
            out.append(
                CostRecord(
                    resource_id=str(rec["ResourceId"]).lower(),
                    day=datetime.strptime(str(rec["UsageDate"]), "%Y%m%d").date(),
                    amount=float(rec["Cost"]),
                    currency=str(rec.get("Currency", "GBP")),
                )
            )
        return out
