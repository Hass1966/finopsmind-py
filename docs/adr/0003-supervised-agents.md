# ADR 0003: Small worker agents under a supervisor

**Status:** accepted

## Context
The platform needs to ingest from many sources, detect savings, learn new spend patterns, act on low risk findings and link cost to applications. One large agent doing all of this is hard to test, hard to trust and fails as a whole.

## Decision
* Five worker agents, each with one job and a fixed set of MCP tools: ingestion, detection, learning loop, remediation, modernisation.
* A supervisor (master orchestration agent) runs them and enforces guardrails:
  * **Isolation:** a failing module or agent raises an alert and is skipped; the run continues if it is safe to.
  * **Circuit breaker:** auto actions per run are capped; the excess goes to human approval.
  * **Plausibility:** if claimed savings exceed a set share of total spend, remediation is halted.
  * **Groundedness:** the LLM narrative is checked against the run's facts and replaced if it cites unknown figures or rules.
  * **Escalation:** alerts go to a webhook (Teams or Slack).
* The learning loop remembers anomalies across runs and promotes recurring ones to confirmed patterns, which are escalated to a human as candidate rules. It never acts on them itself.

## Consequences
* Each agent is testable in isolation; the supervisor's guardrails are covered by tests.
* Worker agents are deterministic today; an LLM tool calling mode can be added behind the same guardrails.
* Sequencing is fixed per run; a graph framework (for example LangGraph) is an option if flows branch more.
