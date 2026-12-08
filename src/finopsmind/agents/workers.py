"""The worker agents. Each does one job through MCP tools and writes its output into the shared run state.

  IngestionAgent      pulls spend from every source module (Salesforce, Oracle Fusion, S/4HANA, ...)
  DetectionAgent      runs the rules and risk policy in the cost module
  LearningAgent       self-learning loop: finds new spend patterns and remembers them across runs
  RemediationAgent    auto-fixes what policy allows, queues the rest for human approval
  ModernisationAgent  links run cost to the application portfolio for 6R recommendations
"""

from __future__ import annotations

from .base import Agent, RunContext


class IngestionAgent(Agent):
    name = "ingestion"

    def __init__(self, sources: list[str], days: int = 30):
        self.sources, self.days = sources, days

    async def run(self, ctx: RunContext, state: dict) -> None:
        loaded = {}
        for src in self.sources:
            try:
                snap = await ctx.call(self.name, src, "spend_snapshot", {"days": self.days})
                res = await ctx.call(
                    self.name, "cost", "ingest", {"resources": snap["resources"], "costs": snap["costs"]}
                )
                loaded[src] = {"mode": snap["mode"], **res}
            except Exception as exc:  # one failing source must not stop the others
                ctx.alert("warning", self.name, f"Source {src} failed and was skipped: {exc}")
        state["ingested"] = loaded


class DetectionAgent(Agent):
    name = "detection"

    async def run(self, ctx: RunContext, state: dict) -> None:
        state["plan"] = await ctx.call(self.name, "cost", "plan_actions")
        state["spend_by_provider"] = await ctx.call(self.name, "cost", "cost_summary", {"group_by": "provider"})


class LearningAgent(Agent):
    name = "learning"

    async def run(self, ctx: RunContext, state: dict) -> None:
        anomalies = await ctx.call(self.name, "cost", "spend_anomalies")
        anomalies = anomalies if isinstance(anomalies, list) else [anomalies] if anomalies else []
        learned = await ctx.call(self.name, "cost", "learn", {"anomalies": anomalies})
        state["anomalies"], state["learned"] = anomalies, learned
        for key in learned["confirmed"]:
            ctx.alert("info", self.name, f"Recurring pattern confirmed: {key}. Consider a new rule.")


class RemediationAgent(Agent):
    name = "remediation"

    async def run(self, ctx: RunContext, state: dict) -> None:
        decisions = [d for ds in state["plan"]["decisions"].values() for d in ds]
        state["remediation"] = await ctx.call(self.name, "remediation", "submit", {"decisions": decisions})
        pending = await ctx.call(self.name, "remediation", "pending")
        state["pending_approval"] = pending if isinstance(pending, list) else [pending] if pending else []


class ModernisationAgent(Agent):
    name = "modernisation"

    async def run(self, ctx: RunContext, state: dict) -> None:
        app_costs = await ctx.call(self.name, "cost", "app_costs")
        state["dispositions"] = await ctx.call(self.name, "appmod", "recommend", {"app_costs": app_costs})
