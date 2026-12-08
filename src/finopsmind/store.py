"""Persistence. SQLite locally; PostgreSQL (RDS or Azure Database for PostgreSQL) in the cloud. Same code, new URL."""

from __future__ import annotations

import json
from datetime import date

from sqlalchemy import (
    Column,
    Date,
    Float,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    delete,
    func,
    insert,
    select,
)
from sqlalchemy.engine import Engine

from .models import CostRecord, Resource

metadata = MetaData()

resources = Table(
    "resources",
    metadata,
    Column("id", String, primary_key=True),
    Column("provider", String, nullable=False),
    Column("service", String, nullable=False),
    Column("application", String),
    Column("payload", Text, nullable=False),
)

costs = Table(
    "costs",
    metadata,
    Column("resource_id", String, nullable=False, index=True),
    Column("day", Date, nullable=False),
    Column("amount", Float, nullable=False),
    Column("currency", String, nullable=False, default="GBP"),
)


class Store:
    def __init__(self, url: str):
        self.engine: Engine = create_engine(url, future=True)
        metadata.create_all(self.engine)

    def reset(self) -> None:
        with self.engine.begin() as cx:
            cx.execute(delete(costs))
            cx.execute(delete(resources))

    def upsert_resources(self, items: list[Resource]) -> int:
        with self.engine.begin() as cx:
            for r in items:
                cx.execute(delete(resources).where(resources.c.id == r.id))
                cx.execute(
                    insert(resources).values(
                        id=r.id,
                        provider=r.provider.value,
                        service=r.service,
                        application=r.application,
                        payload=r.model_dump_json(),
                    )
                )
        return len(items)

    def add_costs(self, items: list[CostRecord]) -> int:
        if not items:
            return 0
        with self.engine.begin() as cx:
            cx.execute(insert(costs), [c.model_dump() for c in items])
        return len(items)

    def list_resources(self, provider: str | None = None) -> list[Resource]:
        q = select(resources.c.payload)
        if provider:
            q = q.where(resources.c.provider == provider)
        with self.engine.connect() as cx:
            return [Resource(**json.loads(row[0])) for row in cx.execute(q)]

    def monthly_cost_by_resource(self, since: date | None = None) -> dict[str, float]:
        """Average daily cost x 30, per resource, so partial months are comparable."""
        q = select(costs.c.resource_id, func.avg(costs.c.amount)).group_by(costs.c.resource_id)
        if since:
            q = q.where(costs.c.day >= since)
        with self.engine.connect() as cx:
            return {rid: round(avg * 30, 2) for rid, avg in cx.execute(q)}

    def cost_summary(self, group_by: str = "provider") -> list[dict[str, object]]:
        monthly = self.monthly_cost_by_resource()
        totals: dict[str, float] = {}
        for r in self.list_resources():
            key = getattr(r, group_by, None)
            key = key.value if hasattr(key, "value") else (key or "unallocated")
            totals[key] = totals.get(key, 0.0) + monthly.get(r.id, 0.0)
        return sorted(
            ({group_by: k, "monthly_cost": round(v, 2)} for k, v in totals.items()),
            key=lambda d: -d["monthly_cost"],
        )
