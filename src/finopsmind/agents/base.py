"""Shared plumbing for agents: MCP calls with tracing, and an alert channel to the supervisor."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any

from mcp.client.client import Client


@dataclass
class TraceStep:
    agent: str
    server: str
    tool: str
    ms: int
    ok: bool


@dataclass
class Alert:
    severity: str  # info | warning | critical
    agent: str
    message: str


@dataclass
class RunContext:
    clients: dict[str, Client]
    trace: list[TraceStep] = field(default_factory=list)
    alerts: list[Alert] = field(default_factory=list)

    async def call(self, agent: str, server: str, tool: str, args: dict | None = None) -> Any:
        t0 = time.perf_counter()
        res = await self.clients[server].call_tool(tool, args or {})
        ok = not res.is_error
        self.trace.append(TraceStep(agent, server, tool, int((time.perf_counter() - t0) * 1000), ok))
        if not ok:
            raise RuntimeError(f"{server}.{tool} failed: {res.content}")
        if not res.content:
            return None
        if len(res.content) > 1:  # list results can arrive as one content block per item
            return [json.loads(c.text) for c in res.content]
        return json.loads(res.content[0].text)

    def alert(self, severity: str, agent: str, message: str) -> None:
        self.alerts.append(Alert(severity, agent, message))


class Agent:
    """An agent has one job, uses MCP tools only, and reports problems as alerts rather than hiding them."""

    name = "agent"

    async def run(self, ctx: RunContext, state: dict) -> None:  # pragma: no cover - interface
        raise NotImplementedError
