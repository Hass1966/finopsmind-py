# Working on FinOpsMind (instructions for Claude Code)

Python 3.11+, MCP SDK 2.x (`from mcp.server.mcpserver import MCPServer`; `from mcp.client.client import Client`).

AWS security design (Bedrock via task role, secrets in a security account, model switching and evals): docs/aws-bedrock-and-secrets.md, ADR 0004 and 0005. Never add secret values to code, Terraform or task definitions; use secret_store.get_secret.

## Rules
* All data is synthetic. Never add real client, employer or personal data.
* Rules decide, the LLM explains (docs/adr/0002). Never let model output choose an action.
* Modules communicate only through MCP tools (docs/adr/0001). No cross module imports of stores.
* Every change: `ruff check src tests`, `pytest` and (for ui/) `npm run build` must pass. Add tests with every feature.
* Keep docs/architecture.md and README in step with the code.

## Architecture in one breath
Source modules (Salesforce, Oracle Fusion, S/4HANA) share one MCP contract, `spend_snapshot`. The supervisor
(`agents/supervisor.py`) runs five worker agents (`agents/workers.py`) and enforces guardrails. Only the
remediation module may change anything. See docs/architecture.md and docs/adr/.

## Overnight backlog (do in order, one commit each)
1. Finish `connectors/aws.py`: CloudWatch average CPU per instance, EBS volumes (attached state), S3 last access. Unit test with `botocore.stub.Stubber`.
2. Finish `connectors/azure.py`: Resource Graph for VMs, disks, storage accounts; Azure Monitor CPU. Test with mocks.
3. Contract tests for Oracle Fusion and S/4HANA connectors using `httpx.MockTransport` with sample payloads (pagination, OData `/Date()/` dates, `__next` paging).
4. `telemetry.py`: OpenTelemetry spans around every `RunContext.call` and LLM call; OTLP exporter when `OTEL_EXPORTER_OTLP_ENDPOINT` is set.
5. `evals/`: run `check_grounded` over a set of questions with Ollama; report a groundedness score in CI (fake LLM in CI, Ollama locally).
6. Persist the remediation queue and learned patterns in Postgres (own schema per module).
7. ServiceNow MCP module: create change requests for approved remediation actions.
8. Tool calling agent mode: `Supervisor.ask(question)` lets the LLM pick read only tools; the risk policy still gates actions.
9. UI: add a spend trend chart, a learned patterns screen with dismiss, and run history. Keep `ui/` building with `npm run build`.
