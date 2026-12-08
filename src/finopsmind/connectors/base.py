"""Connector contract. Every source (cloud bill, SaaS licences, ERP) normalises into Resource and CostRecord."""

from __future__ import annotations

from datetime import date
from typing import Protocol

from ..models import CostRecord, Resource


class Connector(Protocol):
    name: str

    def fetch_resources(self) -> list[Resource]: ...

    def fetch_costs(self, start: date, end: date) -> list[CostRecord]: ...
