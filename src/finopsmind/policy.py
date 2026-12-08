"""Risk policy: the human-in-the-loop guardrail. Decides whether an agent may act on a finding."""

from __future__ import annotations

from .models import ActionType, Decision, Finding

# Actions an agent may never take without a human, whatever the risk setting.
ALWAYS_APPROVE = {ActionType.DELETE}


class RiskPolicy:
    def __init__(self, auto_apply_max_risk: int = 2, dry_run: bool = True):
        self.auto_apply_max_risk = auto_apply_max_risk
        self.dry_run = dry_run

    def decide(self, f: Finding) -> Decision:
        if f.action in ALWAYS_APPROVE:
            return Decision(finding=f, outcome="needs_approval", reason="Destructive action.")
        if f.risk > self.auto_apply_max_risk:
            return Decision(
                finding=f,
                outcome="needs_approval",
                reason=f"Risk {f.risk} above auto-apply threshold {self.auto_apply_max_risk}.",
            )
        if self.dry_run:
            return Decision(finding=f, outcome="dry_run", reason="Within policy; dry run mode.")
        return Decision(finding=f, outcome="auto_applied", reason="Within policy.")
