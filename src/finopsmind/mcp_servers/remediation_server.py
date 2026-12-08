"""Remediation module: approval queue plus executors. The only module allowed to change anything.

Flow: the remediation agent submits policy decisions. "auto" items (within risk policy) execute straight away;
"needs_approval" items wait for a named human to approve. Execution is a dry run unless
FINOPSMIND_DRY_RUN=false, and even then each executor only performs reversible, low blast radius changes.
Destructive actions (delete) are never executed here; they become a ticket for a human.
"""

from __future__ import annotations

import itertools
from datetime import UTC, datetime

from mcp.server.mcpserver import MCPServer

from ..config import get_settings
from ..models import ActionType
from .source import run

EXECUTORS = {
    ActionType.STOP_SCHEDULE: "Apply office hours start/stop schedule (tag + scheduler rule).",
    ActionType.RIGHTSIZE: "Resize one SKU down in the next maintenance window; snapshot first.",
    ActionType.ARCHIVE: "Add lifecycle policy moving objects to the archive tier.",
    ActionType.TAG: "Apply missing cost allocation tags from the owning application's defaults.",
    ActionType.RECLAIM_LICENCE: "Remove licences from users inactive for 90+ days; notify their managers.",
    ActionType.RENEGOTIATE: "Raise a procurement task with usage evidence ahead of renewal.",
    ActionType.CONSOLIDATE: "Raise a procurement task to merge contracts onto one agreement.",
    ActionType.DELETE: "Raise a change ticket; a human performs the deletion after snapshot.",
    ActionType.REVIEW: "Raise a review task for the application owner.",
}
TICKET_ONLY = {ActionType.DELETE, ActionType.REVIEW, ActionType.RENEGOTIATE, ActionType.CONSOLIDATE}


def build_server() -> MCPServer:
    dry_run = get_settings().dry_run
    queue: dict[str, dict] = {}  # in memory for v0.1; Postgres table in the cloud deployments (roadmap)
    ids = itertools.count(1)
    server = MCPServer("finopsmind-remediation", instructions="Approval queue and change executors.")

    def _execute(item: dict) -> dict:
        action = ActionType(item["finding"]["action"])
        item["status"] = "ticket_raised" if action in TICKET_ONLY else ("dry_run" if dry_run else "executed")
        item["executed_at"] = datetime.now(UTC).isoformat()
        item["change"] = EXECUTORS[action]
        return item

    @server.tool()
    def submit(decisions: list[dict]) -> dict:
        """Queue policy decisions. Items the policy allows run immediately; the rest wait for approval."""
        ran, waiting, skipped = 0, 0, 0
        handled = {(i["finding"]["rule_id"], i["finding"]["resource_id"]) for i in queue.values()}
        for d in decisions:
            key = (d["finding"]["rule_id"], d["finding"]["resource_id"])
            if key in handled:  # idempotent across runs: the same finding is never queued twice
                skipped += 1
                continue
            handled.add(key)
            aid = f"ACT-{next(ids):04d}"
            item = {"id": aid, "finding": d["finding"], "outcome": d["outcome"], "status": "pending_approval"}
            queue[aid] = item
            if d["outcome"] in {"auto_applied", "dry_run"}:
                _execute(item)
                ran += 1
            else:
                waiting += 1
        return {"executed_or_ticketed": ran, "pending_approval": waiting, "already_handled": skipped,
                "dry_run": dry_run}

    @server.tool()
    def pending() -> list[dict]:
        """Actions waiting for a human decision, largest saving first."""
        items = [i for i in queue.values() if i["status"] == "pending_approval"]
        return sorted(items, key=lambda i: -i["finding"]["monthly_saving"])

    @server.tool()
    def approve(action_id: str, approver: str) -> dict:
        """Approve and execute one queued action. The approver's name is recorded for audit."""
        item = queue[action_id]
        if item["status"] != "pending_approval":
            raise ValueError(f"{action_id} is {item['status']}, not pending approval")
        item["approved_by"] = approver
        return _execute(item)

    @server.tool()
    def reject(action_id: str, approver: str, reason: str) -> dict:
        """Reject a queued action, with a reason for the learning loop and audit trail."""
        item = queue[action_id]
        item.update(status="rejected", approved_by=approver, reason=reason)
        return item

    @server.tool()
    def history() -> list[dict]:
        """Full audit trail of every action this module has handled."""
        return list(queue.values())

    return server


def main() -> None:
    run(build_server())


if __name__ == "__main__":
    main()
