"""FinOps rule catalogue. Each rule is a pure function: (resource, monthly cost) -> Finding | None.

Savings factors are deliberately conservative defaults; override per engagement.
"""

from __future__ import annotations

from ..models import ActionType, Finding, Resource

COMPUTE = {"ec2", "vm", "compute_engine"}
BLOCK_STORAGE = {"ebs", "managed_disk", "persistent_disk"}
OBJECT_STORAGE = {"s3", "blob", "gcs"}

REQUIRED_TAGS = ("owner", "cost_centre", "application")


def idle_compute(r: Resource, cost: float) -> Finding | None:
    if r.service in COMPUTE and r.avg_cpu_pct is not None and r.avg_cpu_pct < 2 and cost > 0:
        return Finding(
            rule_id="FM-001",
            resource_id=r.id,
            title=f"Idle instance {r.name}",
            detail=f"Average CPU {r.avg_cpu_pct}% over the lookback window.",
            action=ActionType.STOP_SCHEDULE if r.environment != "prod" else ActionType.REVIEW,
            monthly_saving=round(cost * 0.9, 2),
            risk=2 if r.environment != "prod" else 4,
            evidence={"avg_cpu_pct": r.avg_cpu_pct, "environment": r.environment},
        )
    return None


def rightsize_compute(r: Resource, cost: float) -> Finding | None:
    if r.service in COMPUTE and r.avg_cpu_pct is not None and 2 <= r.avg_cpu_pct < 20:
        return Finding(
            rule_id="FM-002",
            resource_id=r.id,
            title=f"Oversized instance {r.name}",
            detail=f"Average CPU {r.avg_cpu_pct}% on {r.size}; one size down halves cost.",
            action=ActionType.RIGHTSIZE,
            monthly_saving=round(cost * 0.5, 2),
            risk=2 if r.environment != "prod" else 3,
            evidence={"avg_cpu_pct": r.avg_cpu_pct, "size": r.size},
        )
    return None


def nonprod_always_on(r: Resource, cost: float) -> Finding | None:
    if r.service in COMPUTE and r.environment == "nonprod" and r.always_on:
        # Office hours (12h x 5d) is ~36% of the week, so ~64% saving.
        return Finding(
            rule_id="FM-003",
            resource_id=r.id,
            title=f"Non-prod {r.name} runs 24x7",
            detail="Schedule to office hours (07:00 to 19:00, Mon to Fri).",
            action=ActionType.STOP_SCHEDULE,
            monthly_saving=round(cost * 0.64, 2),
            risk=1,
            evidence={"environment": r.environment, "always_on": True},
        )
    return None


def unattached_volume(r: Resource, cost: float) -> Finding | None:
    if r.service in BLOCK_STORAGE and r.attached is False:
        return Finding(
            rule_id="FM-004",
            resource_id=r.id,
            title=f"Unattached disk {r.name}",
            detail="Volume is not attached to any instance. Snapshot then delete.",
            action=ActionType.DELETE,
            monthly_saving=round(cost, 2),
            risk=3,
            evidence={"attached": False},
        )
    return None


def cold_object_storage(r: Resource, cost: float) -> Finding | None:
    if r.service in OBJECT_STORAGE and (r.last_accessed_days or 0) > 365:
        return Finding(
            rule_id="FM-005",
            resource_id=r.id,
            title=f"Cold data in {r.name}",
            detail=f"Not accessed for {r.last_accessed_days} days. Move to archive tier.",
            action=ActionType.ARCHIVE,
            monthly_saving=round(cost * 0.7, 2),
            risk=1,
            evidence={"last_accessed_days": r.last_accessed_days},
        )
    return None


def missing_tags(r: Resource, cost: float) -> Finding | None:
    missing = [t for t in REQUIRED_TAGS if t not in r.tags]
    if missing and r.provider.value not in {"saas", "erp"}:
        return Finding(
            rule_id="FM-006",
            resource_id=r.id,
            title=f"Untagged {r.name}",
            detail=f"Missing tags: {', '.join(missing)}. Cost cannot be allocated.",
            action=ActionType.TAG,
            monthly_saving=0.0,
            risk=1,
            evidence={"missing": missing, "unallocated_monthly_cost": cost},
        )
    return None


def unused_saas_licences(r: Resource, cost: float) -> Finding | None:
    if r.seats_assigned and r.seats_active is not None and r.seats_active < r.seats_assigned:
        unused = r.seats_assigned - r.seats_active
        per_seat = cost / r.seats_assigned if r.seats_assigned else 0
        return Finding(
            rule_id="FM-007",
            resource_id=r.id,
            title=f"{unused} inactive {r.name} licences",
            detail=f"{r.seats_active} of {r.seats_assigned} seats active in the last 90 days.",
            action=ActionType.RECLAIM_LICENCE,
            monthly_saving=round(unused * per_seat, 2),
            risk=2,
            evidence={"assigned": r.seats_assigned, "active": r.seats_active},
        )
    return None


def contract_renewal_due(r: Resource, cost: float) -> Finding | None:
    if r.service == "it_contract" and r.renewal_days is not None and r.renewal_days <= 90:
        return Finding(
            rule_id="FM-008",
            resource_id=r.id,
            title=f"{r.vendor} renews in {r.renewal_days} days",
            detail="Benchmark and renegotiate before auto renewal; target 10% reduction.",
            action=ActionType.RENEGOTIATE,
            monthly_saving=round(cost * 0.10, 2),
            risk=1,
            evidence={"renewal_days": r.renewal_days, "source_system": r.source_system},
        )
    return None


def duplicate_supplier(items: list[Resource], monthly: dict[str, float]) -> list[Finding]:
    """Estate rule: the same IT supplier contracted in more than one ERP (e.g. after an acquisition)."""
    by_vendor: dict[str, list[Resource]] = {}
    for r in items:
        if r.service == "it_contract" and r.vendor:
            by_vendor.setdefault(r.vendor, []).append(r)
    out = []
    for vendor, rs in by_vendor.items():
        systems = {r.source_system for r in rs}
        if len(systems) > 1:
            total = sum(monthly.get(r.id, 0.0) for r in rs)
            smallest = min(rs, key=lambda r: monthly.get(r.id, 0.0))
            out.append(
                Finding(
                    rule_id="FM-009",
                    resource_id=smallest.id,
                    title=f"{vendor} contracted in {len(systems)} ERPs",
                    detail="Consolidate onto one enterprise agreement; volume discount assumed at 15%.",
                    action=ActionType.CONSOLIDATE,
                    monthly_saving=round(total * 0.15, 2),
                    risk=2,
                    evidence={"systems": sorted(s for s in systems if s), "combined_monthly": round(total, 2)},
                )
            )
    return out


ESTATE_RULES = [duplicate_supplier]

ALL_RULES = [
    idle_compute,
    rightsize_compute,
    nonprod_always_on,
    unattached_volume,
    cold_object_storage,
    missing_tags,
    unused_saas_licences,
    contract_renewal_due,
]
