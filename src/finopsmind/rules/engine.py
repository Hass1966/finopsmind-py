"""Deterministic rules engine. Rules decide; the LLM only explains. This is the core no-hallucination guarantee."""

from __future__ import annotations

from collections.abc import Callable, Iterable

from ..models import Finding, Resource
from . import catalogue

Rule = Callable[[Resource, float], Finding | None]


def default_rules() -> list[Rule]:
    return list(catalogue.ALL_RULES)


class RuleEngine:
    def __init__(self, rules: Iterable[Rule] | None = None, estate_rules: Iterable | None = None):
        self.rules = list(rules) if rules is not None else default_rules()
        self.estate_rules = list(estate_rules) if estate_rules is not None else list(catalogue.ESTATE_RULES)

    def evaluate(self, items: list[Resource], monthly_cost: dict[str, float]) -> list[Finding]:
        findings: list[Finding] = []
        for r in items:
            cost = monthly_cost.get(r.id, 0.0)
            for rule in self.rules:
                f = rule(r, cost)
                if f is not None:
                    findings.append(f)
        for estate_rule in self.estate_rules:
            findings.extend(estate_rule(items, monthly_cost))
        return sorted(findings, key=lambda f: -f.monthly_saving)
