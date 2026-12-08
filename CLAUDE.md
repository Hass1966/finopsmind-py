# Working on FinOpsMind (instructions for Claude Code)

Python 3.11+, MCP SDK 2.x (`from mcp.server.mcpserver import MCPServer`; `from mcp.client.client import Client`).

## Rules
* All data is synthetic. Never add real client, employer or personal data.
* Rules decide, the LLM explains (docs/adr/0002). Never let model output choose an action.
* Modules communicate only through MCP tools (docs/adr/0001). No cross module imports of stores.
* Every change: `ruff check src tests` and `pytest` must pass. Add tests with every feature.
* Keep docs/architecture.md and README in step with the code.

## Overnight backlog (do in order, one commit each)
1. Finish `connectors/aws.py`: CloudWatch average CPU per instance, EBS volumes (attached state), S3 last access via storage lens or access logs. Unit test with `botocore.stub.Stubber`.
2. Finish `connectors/azure.py`: Resource Graph for VMs, disks, storage accounts; Azure Monitor CPU. Test with mocks.
3. `telemetry.py`: OpenTelemetry spans around every `Orchestrator._call` and LLM call, OTLP exporter when `OTEL_EXPORTER_OTLP_ENDPOINT` is set.
4. `evals/`: groundedness check that every number and rule ID in the narrative exists in the facts; run in CI with the fake LLM and optionally Ollama.
5. Tool calling agent mode: `Orchestrator.ask(question)` that lists tools from all modules and lets the LLM pick tools (Ollama and Bedrock Converse tool use), with the risk policy still gating actions.
6. Minimal UI: single page served by FastAPI showing cost summary, findings by approval status, and 6R table.
7. `remediation` module (MCP): approval queue, `approve(finding_id)`, executor stubs for schedule, rightsize, archive; dry run by default.
