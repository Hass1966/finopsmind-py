# FinOpsMind

**Agentic technology cost platform (FinOps plus TBM), built from MCP modules and supervised agents, deployable natively on AWS or Azure.**

FinOpsMind brings cloud spend (AWS, Azure), SaaS licence spend (Salesforce) and IT supplier spend from ERPs (Oracle Fusion, SAP S/4HANA) into one model. Five worker agents ingest it, find savings, learn new spend patterns, fix what policy allows and link cost to the application portfolio for modernisation decisions. A supervisor agent polices them all. An LLM explains the results in plain English, and is checked against the data before anyone reads it.

> Open source Python rewrite of my original FinOpsMind (Rust). All data in this repo is synthetic: a fictional insurer, *Northwind Mutual*, with an Oracle Fusion ledger and an acquired broker on S/4HANA.

## Why it is built this way

| Design choice | Why |
|---|---|
| Every module is an **MCP server** | Modules share no database; any MCP client (Claude, Copilot, a custom agent) can use them, and other products can reuse them. [ADR 0001](docs/adr/0001-mcp-as-module-boundary.md) |
| **One contract for every spend source** | Salesforce, Oracle Fusion and S/4HANA all expose `spend_snapshot`. A new source is one connector and a five line server. |
| **Rules decide, the LLM explains** | No hallucinated savings. Every number traces to a rule ID and cost records. [ADR 0002](docs/adr/0002-rules-decide-llm-explains.md) |
| **Small agents under a supervisor** | Isolation, circuit breaker, plausibility and groundedness checks, alert escalation. [ADR 0003](docs/adr/0003-supervised-agents.md) |
| **Human in the loop** | Deletes and high risk changes always need a named approver. Dry run by default. |
| **One codebase, two clouds** | Bedrock, ECS and RDS on AWS; Azure OpenAI, Container Apps and PostgreSQL Flexible Server on Azure; Ollama locally. |

## Architecture

```mermaid
flowchart LR
  api[API] --> sup[Supervisor agent]
  sup --> ing[Ingestion] & det[Detection] & lrn[Learning loop] & rem[Remediation] & mod[Modernisation]
  ing -- MCP --> sf[Salesforce] & ora[Oracle Fusion] & sap[S/4HANA]
  ing & det & lrn & mod -- MCP --> cost[Cost module<br/>rules, policy, patterns]
  mod -- MCP --> appmod[App modernisation]
  rem -- MCP --> remmcp[Remediation<br/>approval queue]
  sup --> llm[(Bedrock / Azure OpenAI / Ollama)]
  cost --> db[(PostgreSQL)]
```

Full logical view, agent table, agent sequence, source integration details, and AWS and Azure deployment diagrams: **[docs/architecture.md](docs/architecture.md)**.

## Screens

| Overview | Findings and approvals |
|---|---|
| ![Overview](docs/images/overview.png) | ![Approvals](docs/images/approvals.png) |
| **Agent run (trace and supervisor alerts)** | **Modernisation (6R)** |
| ![Agent run](docs/images/agent-run.png) | ![Modernisation](docs/images/modernisation.png) |

React 19 + TypeScript + Vite, in [`ui/`](ui). The UI only talks to the API, and the API only talks to modules through MCP, so approving an action in the browser goes through the same `approve` tool an agent would use.

## Quick start (local, no cloud account needed)

```bash
pip install -e ".[dev]"
finopsmind-seed                 # synthetic cloud estate (SaaS and ERP spend arrive via source modules)
pytest                          # rules, policy, MCP contracts, agents and supervisor guardrails
finopsmind-api                  # API on http://localhost:8080 (docs at /docs)
cd ui && npm install && npm run dev   # UI on http://localhost:5173, proxies /api to :8080
```

Then click **Load demo estate** and **Run agents**. `npm run build` in `ui/` makes the API serve the UI itself on :8080, which is how the container runs.

With a local model: `docker compose up` (Postgres + Ollama + API), then `FINOPSMIND_LLM_PROVIDER=ollama`.

Use a module from any MCP client, for example Claude Desktop:

```json
{ "mcpServers": { "finopsmind-cost": { "command": "finopsmind-cost-mcp" } } }
```

## Example review (synthetic data)

```
41 findings, total monthly saving GBP 19,271.66 against monthly spend of GBP 71,888.94.
Needs approval: 16. Spend anomalies: 1.

Sources:    salesforce (1 licence pool), oracle_fusion (3 IT suppliers), s4hana (2 IT suppliers)
Anomaly:    aws-vm-004 daily cost up 3.0x on its baseline (learning loop candidate)
Supervisor: 8 auto actions over the limit of 25; sent for approval instead
6R:         broker-gateway repurchase, claims-portal refactor, data-lake retire
```

## Modules and tools

| Module | MCP tools |
|---|---|
| Cost | `ingest`, `cost_summary`, `app_costs`, `find_savings`, `plan_actions`, `spend_anomalies`, `learn`, `patterns` |
| Salesforce | `spend_snapshot` |
| Oracle Fusion | `spend_snapshot` |
| SAP S/4HANA | `spend_snapshot` |
| App modernisation | `portfolio`, `recommend` |
| Remediation | `submit`, `pending`, `approve`, `reject`, `history` |

Each source module runs on synthetic data until its credentials are set (see the module docstrings), then switches to live.

Rules: idle compute (FM-001), rightsizing (FM-002), non-prod 24x7 (FM-003), unattached disks (FM-004), cold object storage (FM-005), missing cost allocation tags (FM-006), inactive SaaS licences (FM-007), contract renewal due (FM-008), same supplier contracted in more than one ERP (FM-009).

## Bedrock, secrets and switching models

* **Bedrock with no keys.** The ECS task role may invoke only an approved list of models, through a private VPC endpoint, with a guardrail and invocation logging on every call.
* **Secrets in a separate security account.** Integration tokens are encrypted with that account's KMS key and readable only by the task role from inside the VPC. Nothing secret is in the code, image, task definition or Terraform state.
* **Models are configuration.** The live model id sits in SSM Parameter Store. `finopsmind-eval` compares candidates on identical facts (groundedness, coverage, latency, cost) before one is promoted.

```bash
finopsmind-eval --models fake:fake,ollama:llama3.1            # locally
finopsmind-eval --models bedrock:eu.amazon.nova-lite-v1:0,bedrock:eu.anthropic.claude-haiku-4-5-20251001-v1:0
```

Full explanation: [docs/aws-bedrock-and-secrets.md](docs/aws-bedrock-and-secrets.md), ADR [0004](docs/adr/0004-bedrock-access-and-model-switching.md) and [0005](docs/adr/0005-secrets-in-a-security-account.md).

## Deploy

| Cloud | IaC | Runtime |
|---|---|---|
| AWS | [`infra/aws`](infra/aws/main.tf) | ALB (HTTPS), ECS Fargate across 2 AZs from ECR, RDS PostgreSQL Multi-AZ, Bedrock via IAM role and VPC endpoint, secrets in a separate security account |
| Azure | [`infra/azure`](infra/azure/main.tf) | Container Apps (zone redundant), PostgreSQL Flexible Server HA, Azure OpenAI via managed identity |

## Status and roadmap

**v0.2 (now):** React UI (overview, approvals, agent trace, 6R), seven MCP modules (cost, Salesforce, Oracle Fusion, S/4HANA, app modernisation, remediation), supervisor plus five worker agents, self-learning loop, approval queue, nine rules, five LLM providers, FastAPI, tests, CI, Terraform for both clouds.

**Next:**
- [ ] AWS and Azure connectors completed (CloudWatch utilisation, Resource Graph inventory)
- [x] LLM groundedness evals in CI and a model comparison harness (`finopsmind-eval`)
- [ ] OpenTelemetry tracing of every MCP call
- [ ] Live executors behind the approval queue (schedule, rightsize, archive) and a ServiceNow change module
- [ ] Tool calling agent mode for free form questions
- [ ] A2A interface so external agents can request a review
- [ ] More modules: ServiceNow CMDB, Oracle ERP, database consolidation

## Licence

Apache 2.0
