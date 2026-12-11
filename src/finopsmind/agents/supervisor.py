"""Supervisor: the master orchestration agent. Runs the worker agents and polices their behaviour.

Guardrails it enforces on every run:
  1. Isolation        a failing agent raises an alert; the run continues with what is safe to continue.
  2. Circuit breaker  if more actions would auto-run than FINOPSMIND_MAX_AUTO_ACTIONS allows, the excess is
                      downgraded to human approval before the remediation agent sees it.
  3. Plausibility     claimed savings above FINOPSMIND_MAX_SAVING_RATIO of total spend halt remediation.
  4. Groundedness     every figure and rule ID in the LLM narrative must exist in the run's facts; if not,
                      the narrative is discarded and replaced with a deterministic summary.
  5. Escalation       alerts go to FINOPSMIND_ALERT_WEBHOOK (Teams, Slack) when set.
"""

from __future__ import annotations

import json
import os
import re
from contextlib import AsyncExitStack
from dataclasses import asdict, dataclass, field
from typing import Any

import httpx
from mcp.client.client import Client

from ..llm import LLM
from ..secret_store import get_secret
from .base import Alert, RunContext, TraceStep
from .workers import DetectionAgent, IngestionAgent, LearningAgent, ModernisationAgent, RemediationAgent

DEFAULT_SOURCES = ["salesforce", "oracle_fusion", "s4hana"]


@dataclass
class ReviewResult:
    summary: dict
    plan: dict
    dispositions: list[dict]
    anomalies: list[dict]
    learned: dict
    pending_approval: list[dict]
    narrative: str
    narrative_grounded: bool
    alerts: list[Alert] = field(default_factory=list)
    trace: list[TraceStep] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in re.findall(r"\d[\d,]*\.?\d*", text)}


def _fact_numbers(facts: Any) -> set[str]:
    out: set[str] = set()
    for tok in re.findall(r"-?\d+\.?\d*", json.dumps(facts, default=str)):
        v = float(tok)
        out |= {tok, f"{v:.2f}", f"{v:.1f}", str(round(v)), f"{v:,.2f}".replace(",", "")}
    return out


def check_grounded(narrative: str, facts: dict) -> list[str]:
    """Return the figures and rule IDs in the narrative that do not appear in the facts."""
    allowed = _fact_numbers(facts)
    bad = [n.rstrip(".") for n in _numbers(narrative) if n.rstrip(".") not in allowed and float(n.rstrip(".")) > 10]
    fact_text = json.dumps(facts, default=str)
    bad += [r for r in re.findall(r"FM-\d{3}", narrative) if r not in fact_text]
    return bad


class Supervisor:
    def __init__(
        self,
        servers: dict[str, Any],
        llm: LLM,
        sources: list[str] | None = None,
        max_auto_actions: int | None = None,
        max_saving_ratio: float | None = None,
    ):
        """servers maps a module name to anything the MCP Client accepts: an in-process server,
        StdioServerParameters, or a streamable HTTP URL for a remote module."""
        self.servers, self.llm = servers, llm
        self.sources = [s for s in (sources or DEFAULT_SOURCES) if s in servers]
        self.max_auto = max_auto_actions or int(os.getenv("FINOPSMIND_MAX_AUTO_ACTIONS", "25"))
        self.max_ratio = max_saving_ratio or float(os.getenv("FINOPSMIND_MAX_SAVING_RATIO", "0.5"))

    def _circuit_breaker(self, ctx: RunContext, plan: dict) -> None:
        decisions = plan["decisions"]
        auto = decisions.get("dry_run", []) + decisions.get("auto_applied", [])
        if len(auto) <= self.max_auto:
            return
        keep, excess = auto[: self.max_auto], auto[self.max_auto :]
        for d in excess:
            d["outcome"], d["reason"] = "needs_approval", "Downgraded by supervisor circuit breaker."
        decisions["needs_approval"] = decisions.get("needs_approval", []) + excess
        key = "auto_applied" if decisions.get("auto_applied") else "dry_run"
        decisions.pop("auto_applied", None), decisions.pop("dry_run", None)
        decisions[key] = keep
        ctx.alert("warning", "supervisor", f"{len(excess)} auto actions over the limit of {self.max_auto}; "
                  "sent for approval instead.")

    def _plausible(self, ctx: RunContext, state: dict) -> bool:
        spend = sum(r["monthly_cost"] for r in state.get("spend_by_provider", []))
        saving = state["plan"]["total_monthly_saving"]
        if spend and saving / spend > self.max_ratio:
            ctx.alert("critical", "supervisor", f"Claimed saving {saving} is over {self.max_ratio:.0%} of "
                      f"spend {spend:.2f}; remediation halted pending review.")
            return False
        return True

    def _summary(self, state: dict) -> dict:
        d = state["plan"]["decisions"]
        return {
            "monthly_spend": round(sum(r["monthly_cost"] for r in state.get("spend_by_provider", [])), 2),
            "findings": sum(len(v) for v in d.values()),
            "total_monthly_saving": state["plan"]["total_monthly_saving"],
            "auto_or_dry_run": len(d.get("dry_run", [])) + len(d.get("auto_applied", [])),
            "needs_approval": len(d.get("needs_approval", [])),
            "sources": state.get("ingested", {}),
            "anomalies": len(state.get("anomalies", [])),
        }

    async def review(self, question: str = "Summarise savings and what needs my approval.") -> ReviewResult:
        state: dict = {"anomalies": [], "learned": {}, "pending_approval": [], "dispositions": []}
        async with AsyncExitStack() as stack:
            clients, down = {}, []
            for name, target in self.servers.items():
                try:
                    clients[name] = await stack.enter_async_context(Client(target))
                except Exception:  # a module that is down must not take the whole run with it
                    down.append(name)
            ctx = RunContext(clients)
            for name in down:
                ctx.alert("warning", "supervisor", f"Module {name} unreachable; skipped this run.")
            if "cost" not in clients:
                raise RuntimeError("Cost module unreachable; nothing can run safely.")
            self.sources = [s for s in self.sources if s in clients]

            await IngestionAgent(self.sources).run(ctx, state)
            await DetectionAgent().run(ctx, state)  # without findings there is nothing safe to do: let it raise
            self._circuit_breaker(ctx, state["plan"])

            for agent in (LearningAgent(), ModernisationAgent()):
                try:
                    await agent.run(ctx, state)
                except Exception as exc:
                    ctx.alert("warning", agent.name, f"Agent failed and was isolated: {exc}")

            if "remediation" in clients and self._plausible(ctx, state):
                try:
                    await RemediationAgent().run(ctx, state)
                except Exception as exc:
                    ctx.alert("critical", "remediation", f"Remediation failed: {exc}")

        summary = self._summary(state)
        facts = {"summary": summary, "plan": state["plan"], "app_dispositions": state["dispositions"],
                 "anomalies": state["anomalies"], "pending_approval": state["pending_approval"]}
        narrative = self.llm.complete(question, facts)
        ungrounded = check_grounded(narrative, facts)
        if ungrounded:
            ctx.alert("warning", "supervisor", f"LLM narrative cited figures not in the data {ungrounded[:5]}; "
                      "replaced with a deterministic summary.")
            narrative = (f"{summary['findings']} findings, total monthly saving GBP "
                         f"{summary['total_monthly_saving']}. Needs approval: {summary['needs_approval']}.")
        self._escalate(ctx.alerts)
        return ReviewResult(
            summary=summary, plan=state["plan"], dispositions=state["dispositions"],
            anomalies=state["anomalies"], learned=state["learned"], pending_approval=state["pending_approval"],
            narrative=narrative, narrative_grounded=not ungrounded, alerts=ctx.alerts, trace=ctx.trace,
        )

    @staticmethod
    def _escalate(alerts: list[Alert]) -> None:
        url = get_secret("FINOPSMIND_ALERT_WEBHOOK")  # webhook URLs carry a token
        if url and alerts:
            try:
                httpx.post(url, json={"text": "\n".join(f"[{a.severity}] {a.agent}: {a.message}" for a in alerts)},
                           timeout=10)
            except httpx.HTTPError:
                pass  # alerting must never break a run


Orchestrator = Supervisor  # backwards compatible name
