"""Domain model shared by every module. Connectors normalise into these; rules and agents only see these."""

from __future__ import annotations

from datetime import date
from enum import StrEnum

from pydantic import BaseModel, Field


class Provider(StrEnum):
    AWS = "aws"
    AZURE = "azure"
    GCP = "gcp"
    SAAS = "saas"  # e.g. Salesforce, ServiceNow licences
    ERP = "erp"  # IT spend booked in Oracle Fusion or SAP S/4HANA (contracts, support, hardware)


class Resource(BaseModel):
    id: str
    provider: Provider
    service: str  # e.g. ec2, vm, s3, blob, salesforce_licence
    name: str
    region: str = "global"
    environment: str = "prod"  # prod | nonprod | unknown
    application: str | None = None  # links cost to an app for rationalisation
    tags: dict[str, str] = Field(default_factory=dict)
    size: str | None = None
    avg_cpu_pct: float | None = None
    attached: bool | None = None
    last_accessed_days: int | None = None
    always_on: bool | None = None
    seats_assigned: int | None = None
    seats_active: int | None = None
    vendor: str | None = None  # supplier, for ERP sourced IT spend
    source_system: str | None = None  # oracle_fusion | s4hana | salesforce | aws | azure
    renewal_days: int | None = None  # days until contract renewal


class CostRecord(BaseModel):
    resource_id: str
    day: date
    amount: float  # in GBP
    currency: str = "GBP"


class ActionType(StrEnum):
    RIGHTSIZE = "rightsize"
    STOP_SCHEDULE = "stop_schedule"
    DELETE = "delete"
    ARCHIVE = "archive"
    TAG = "tag"
    RECLAIM_LICENCE = "reclaim_licence"
    RENEGOTIATE = "renegotiate"
    CONSOLIDATE = "consolidate"
    REVIEW = "review"


class Finding(BaseModel):
    rule_id: str
    resource_id: str
    title: str
    detail: str
    action: ActionType
    monthly_saving: float
    risk: int = Field(ge=1, le=5, description="1 = trivially reversible, 5 = destructive")
    evidence: dict[str, object] = Field(default_factory=dict)


class Decision(BaseModel):
    finding: Finding
    outcome: str  # auto_applied | dry_run | needs_approval
    reason: str
