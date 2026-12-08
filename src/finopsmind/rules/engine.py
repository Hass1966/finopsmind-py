"""Deterministic rules engine. Rules decide; the LLM only explains. This is the core no-hallucination guarantee."""

from __future__ import annotations

from collections.abc import Callable, Iterable

from ..models import Finding, Resource
from . import catalogue

Rule = Callable[[Resource, float], Finding | None]


def default_rules() -> list[Rule]:
    return list(catalogue.ALL_RULES)


class RuleEngine:
    def __init__(self, rules: Iterable[Rule] | None = None):
        self.rules = list(rules) if rules is not None else default_rules()

    def evaluate(self, items: list[Resource], monthly_cost: dict[str, float]) -> list[Finding]:
        findings: list[Finding] = []
        for r in items:
            cost = monthly_cost.get(r.id, 0.0)
            for rule in self.rules:
                f = rule(r, cost)
                if f is not None:
                    findings.append(f)
        return sorted(findings, key=lambda f: -f.monthly_saving)
