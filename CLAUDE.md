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
