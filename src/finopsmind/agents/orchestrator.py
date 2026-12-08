"""Orchestrator agent: drives the MCP modules, gathers facts, applies policy, and asks the LLM to explain.

Flow (one 'review' run):
  1. crm.licence_snapshot        -> SaaS licences as normalised resources and costs
  2. cost.ingest                 -> merged into the central cost store
  3. cost.plan_actions           -> deterministic findings plus risk policy decisions
  4. cost.app_costs              -> run cost per application
  5. appmod.recommend(app_costs) -> 6R disposition per application, weighted by cost
  6. llm.complete(question, facts) -> grounded narrative; the model sees only steps 1 to 5

Every step is recorded in a trace, so a run can be audited end to end.
"""

from __future__ import annotations

import json
import time
from contextlib import AsyncExitStack
from dataclasses import dataclass, field
from typing import Any

from mcp.client.client import Client

from ..llm import LLM


@dataclass
class TraceStep:
    server: str
    tool: str
    ms: int
    ok: bool


@dataclass
class ReviewResult:
    plan: dict
    dispositions: list[dict]
    narrative: str
    trace: list[TraceStep] = field(default_factory=list)


class Orchestrator:
    def __init__(self, servers: dict[str, Any], llm: LLM):
        """servers maps a module name to anything mcp Client accepts: an in-process server,
        a StdioServerParameters, or a streamable HTTP URL for a remote module."""
        self.servers, self.llm = servers, llm
        self.trace: list[TraceStep] = []

    async def _call(self, clients: dict[str, Client], server: str, tool: str, args: dict) -> Any:
        t0 = time.perf_counter()
        res = await clients[server].call_tool(tool, args)
        ok = not res.is_error
        self.trace.append(TraceStep(server, tool, int((time.perf_counter() - t0) * 1000), ok))
        if not ok:
            raise RuntimeError(f"{server}.{tool} failed: {res.content}")
        text = res.content[0].text if res.content else "null"
        data = json.loads(text)
        # Tools returning a list come back as one content block per item in some transports.
        if len(res.content) > 1:
            data = [json.loads(c.text) for c in res.content]
        return data

    async def review(self, question: str = "Summarise savings and what needs my approval.") -> ReviewResult:
        self.trace = []
        async with AsyncExitStack() as stack:
            clients = {n: await stack.enter_async_context(Client(s)) for n, s in self.servers.items()}
            snapshot = await self._call(clients, "crm", "licence_snapshot", {"days": 30})
            await self._call(
                clients, "cost", "ingest",
                {"resources": snapshot["resources"], "costs": snapshot["costs"]},
            )
            plan = await self._call(clients, "cost", "plan_actions", {})
            app_costs = await self._call(clients, "cost", "app_costs", {})
            dispositions = await self._call(clients, "appmod", "recommend", {"app_costs": app_costs})
        facts = {"plan": plan, "app_dispositions": dispositions}
        narrative = self.llm.complete(question, facts)
        return ReviewResult(plan=plan, dispositions=dispositions, narrative=narrative, trace=self.trace)
