# FinOpsMind

**Agentic FinOps and technology cost platform, built from MCP modules, deployable natively on AWS or Azure.**

FinOpsMind brings cloud spend (AWS, Azure) and SaaS licence spend (Salesforce) into one model, finds savings with a deterministic rules engine, decides what an agent may act on through a risk policy, and links run cost to an application portfolio to recommend modernisation (6R). An LLM explains the results in plain English, grounded only in the data.

> Open source Python rewrite of my original FinOpsMind (Rust). All data in this repo is synthetic: a fictional insurer, *Northwind Mutual*.

## Why it is built this way

| Design choice | Why |
|---|---|
| Every module is an **MCP server** | Modules share no database; any MCP client (Claude, Copilot, a custom agent) can use them, and other products can reuse them. See [ADR 0001](docs/adr/0001-mcp-as-module-boundary.md). |
| **Rules decide, the LLM explains** | No hallucinated savings. Every number traces to a rule ID and cost records. See [ADR 0002](docs/adr/0002-rules-decide-llm-explains.md). |
| **Risk policy with human in the loop** | Low risk actions can be auto applied; deletes and high risk changes always need approval. Dry run by default. |
| **One codebase, two clouds** | Bedrock, ECS and RDS on AWS; Azure OpenAI, Container Apps and PostgreSQL Flexible Server on Azure; Ollama locally. |

## Architecture

```mermaid
flowchart LR
  user([Analyst]) --> api[API]
  api --> orch[Orchestrator agent]
  orch -- MCP --> crm[CRM module<br/>Salesforce]
  orch -- MCP --> cost[Cost module<br/>rules + risk policy]
  orch -- MCP --> appmod[App modernisation<br/>6R]
  orch --> llm[(Bedrock / Azure OpenAI / Ollama)]
  cost --> db[(PostgreSQL)]
```

Full logical view, agent sequence, and AWS and Azure deployment diagrams: **[docs/architecture.md](docs/architecture.md)**.

## Quick start (local, no cloud account needed)

```bash
pip install -e ".[dev]"
finopsmind-seed                 # synthetic estate: 35 resources across AWS, Azure, Salesforce
pytest                          # rules, policy, MCP contracts, end to end agent run
finopsmind-api                  # http://localhost:8080/docs  then POST /review
```

With a local model: `docker compose up` (Postgres + Ollama + API), then `FINOPSMIND_LLM_PROVIDER=ollama`.

Use a module from any MCP client, for example Claude Desktop:

```json
{ "mcpServers": { "finopsmind-cost": { "command": "finopsmind-cost-mcp" } } }
```

## Example review (synthetic data)

```
39 findings, total monthly saving GBP 16,589.72. Needs approval: 8.
broker-gateway   repurchase   GBP 39,233/month   commodity capability, SaaS likely cheaper
claims-portal    refactor     GBP 2,185/month    high value, poor technical health
data-lake        retire       GBP 1,744/month    low value relative to run cost
```

## Modules and tools

| Module | MCP tools |
|---|---|
| Cost | `ingest`, `cost_summary`, `app_costs`, `find_savings`, `plan_actions` |
| CRM (Salesforce) | `licence_snapshot` |
| App modernisation | `portfolio`, `recommend` |

Rules: idle compute (FM-001), rightsizing (FM-002), non-prod 24x7 (FM-003), unattached disks (FM-004), cold object storage (FM-005), missing cost allocation tags (FM-006), inactive SaaS licences (FM-007).

## Deploy

| Cloud | IaC | Runtime |
|---|---|---|
| AWS | [`infra/aws`](infra/aws/main.tf) | ALB, ECS Fargate across 2 AZs, RDS PostgreSQL Multi-AZ, Bedrock via IAM role |
| Azure | [`infra/azure`](infra/azure/main.tf) | Container Apps (zone redundant), PostgreSQL Flexible Server HA, Azure OpenAI via managed identity |

## Status and roadmap

**v0.1 (now):** core model, rules engine, risk policy, three MCP modules, orchestrator, five LLM providers, FastAPI, tests, CI, Terraform for both clouds.

**Next:**
- [ ] AWS and Azure connectors completed (CloudWatch utilisation, Resource Graph inventory)
- [ ] OpenTelemetry tracing of every MCP call; LLM groundedness evals in CI
- [ ] Approval gated remediation executor (schedule, rightsize, archive)
- [ ] Tool calling agent mode for free form questions
- [ ] A2A interface so external agents can request a review
- [ ] More modules: ServiceNow CMDB, Oracle ERP, database consolidation

## Licence

Apache 2.0
