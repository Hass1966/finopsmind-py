# ADR 0001: MCP as the module boundary

**Status:** accepted

## Context
The platform must combine cloud cost, SaaS licence cost and application portfolio data, and individual modules must be reusable by other tools (for example an app modernisation assessment) without a shared database.

## Decision
Every module is an MCP server with a typed tool contract. Agents and other modules consume modules only through MCP, over stdio locally and streamable HTTP in the cloud. Shared types live in `finopsmind.models`.

## Consequences
* Any MCP capable client (Claude, Copilot, a custom agent) can use a module directly.
* Modules deploy and scale independently (one ECS service or Container App each).
* Cross module calls add network hops; acceptable for batch reviews, revisit for interactive use.
* Contract changes need versioning discipline; tool schemas are covered by tests.

## Alternatives considered
* **Shared database with direct queries:** fastest, but couples every module to one schema.
* **REST APIs per module:** workable, but loses native agent tool discovery and descriptions.
