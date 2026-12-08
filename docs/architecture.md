# FinOpsMind architecture

## 1. Principles

1. **Modules are MCP servers.** Cost, CRM (Salesforce) and App Modernisation are separate MCP servers. They share no database and talk only through MCP tool contracts, so any module can be swapped, scaled or reused by another product.
2. **Rules decide, the LLM explains.** Findings come from a deterministic rules engine with evidence attached. The model only narrates facts it is handed, at temperature 0, and must cite rule and resource IDs. This is the anti-hallucination design.
3. **Humans stay in the loop.** A risk policy gates every action: low risk actions can be auto applied, anything above the threshold (and every delete) needs approval. Dry run is the default.
4. **Cloud native on both clouds, one codebase.** The model, database and identity are abstracted behind configuration: Bedrock and RDS on AWS, Azure OpenAI and Azure PostgreSQL on Azure, Ollama and SQLite or Postgres locally.
5. **Least privilege, no secrets in code.** IAM task roles on AWS, managed identity on Azure. The platform reads cost data; it has no write access to the estate by default.

## 2. Logical view

```mermaid
flowchart LR
  user([FinOps analyst / consultant]) --> api[API + UI<br/>FastAPI]
  api --> orch[Orchestrator agent]
  orch -- MCP --> crm[CRM module<br/>Salesforce licences]
  orch -- MCP --> cost[Cost module<br/>store + rules + risk policy]
  orch -- MCP --> appmod[App modernisation module<br/>portfolio + 6R]
  orch --> llm[(LLM<br/>Bedrock / Azure OpenAI / Ollama)]
  crm -. normalised resources + costs .-> cost
  cost -. app_costs .-> appmod
  cost --> db[(PostgreSQL)]
  awsc[AWS Cost Explorer] --> cost
  azc[Azure Cost Management] --> cost
  sfdc[Salesforce REST API] --> crm
```

## 3. Agent flow (one review run)

```mermaid
sequenceDiagram
  participant O as Orchestrator
  participant CRM as CRM MCP
  participant C as Cost MCP
  participant A as AppMod MCP
  participant L as LLM
  O->>CRM: licence_snapshot(days=30)
  CRM-->>O: resources + daily costs (normalised)
  O->>C: ingest(resources, costs)
  O->>C: plan_actions()
  C-->>O: findings + policy decisions (auto / approval)
  O->>C: app_costs()
  C-->>O: run cost per application
  O->>A: recommend(app_costs)
  A-->>O: 6R disposition per app
  O->>L: explain(question, facts only)
  L-->>O: grounded narrative with rule IDs
```

Every tool call is recorded in a trace (server, tool, latency, success) and returned with the result, so a run is auditable end to end. OpenTelemetry export of the same spans is on the roadmap.

## 4. AWS deployment (eu-west-2)

```mermaid
flowchart TB
  internet([Users]) --> waf[AWS WAF] --> alb[Application Load Balancer<br/>public subnets, 2 AZs]
  subgraph vpc[VPC 10.20.0.0/16]
    subgraph aza[AZ a: private subnet]
      api1[ECS Fargate: API]
      cost1[ECS: Cost MCP]
      crm1[ECS: CRM MCP]
      app1[ECS: AppMod MCP]
    end
    subgraph azb[AZ b: private subnet]
      api2[ECS Fargate: API]
      cost2[ECS: Cost MCP]
      crm2[ECS: CRM MCP]
      app2[ECS: AppMod MCP]
    end
    subgraph data[Database subnets]
      rdsp[(RDS PostgreSQL primary)]
      rdss[(RDS standby, Multi-AZ)]
    end
  end
  alb --> api1 & api2
  cost1 & cost2 --> rdsp
  rdsp -. sync replication .- rdss
  api1 & api2 --> bedrock[Amazon Bedrock<br/>via VPC endpoint, IAM role]
  cost1 & cost2 --> ce[Cost Explorer / CloudWatch]
  crm1 & crm2 --> sfdc[Salesforce API]
  sm[Secrets Manager] -.-> api1 & cost1
  cw[CloudWatch Logs + Container Insights] -.-> vpc
```

| Tier | Service | Resilience |
|---|---|---|
| Edge | WAF, ALB | Multi-AZ |
| Compute | ECS Fargate, one service per module | 2 tasks per service, one per AZ, autoscaling |
| Data | RDS PostgreSQL 16 | Multi-AZ, encrypted, 7 day backups |
| AI | Amazon Bedrock | Regional managed service, invoked by task role |
| Secrets | Secrets Manager | DB password managed and rotated by RDS |
| Ops | CloudWatch Logs, Container Insights | 30 day retention |

## 5. Azure deployment (uksouth)

```mermaid
flowchart TB
  internet([Users]) --> fd[Front Door + WAF] --> ingress[Container Apps ingress<br/>API only, external]
  subgraph vnet[VNet 10.30.0.0/16]
    subgraph cae[Container Apps environment, zone redundant]
      api[API x2+]
      cost[Cost MCP x2+, internal]
      crm[CRM MCP x2+, internal]
      app[AppMod MCP x2+, internal]
    end
    pg[(PostgreSQL Flexible Server<br/>zone redundant HA, private)]
  end
  ingress --> api
  cost --> pg
  api --> aoai[Azure OpenAI<br/>Entra ID auth, no keys]
  cost --> cm[Cost Management API]
  crm --> sfdc[Salesforce API]
  mi[User assigned managed identity] -.-> cae
  kv[Key Vault] -.-> cae
  law[Log Analytics] -.-> cae
```

| Tier | AWS | Azure |
|---|---|---|
| Edge | WAF + ALB | Front Door + WAF, Container Apps ingress |
| Compute | ECS Fargate | Azure Container Apps |
| Database | RDS PostgreSQL Multi-AZ | PostgreSQL Flexible Server, zone redundant HA |
| LLM | Bedrock | Azure OpenAI (or Microsoft Foundry) |
| Identity | IAM task role | User assigned managed identity |
| Secrets | Secrets Manager | Key Vault |
| Observability | CloudWatch | Log Analytics / Application Insights |
| IaC | `infra/aws` (Terraform) | `infra/azure` (Terraform) |

## 6. Security and governance

* Read only cloud permissions by default; remediation runs through a separate, approval gated executor (roadmap).
* Only the API is internet facing; MCP modules are internal to the VNet or VPC.
* LLM sees aggregated findings only, never credentials; prompts and responses can be logged for audit.
* All data in this repository is synthetic.

## 7. Non functional targets

| Concern | Target |
|---|---|
| Availability | 99.9% (two AZs, managed DB HA) |
| RPO / RTO | 5 min / 1 hour (PITR, redeploy from IaC) |
| Review run latency | under 30 s for 10k resources, excluding LLM |
| Cost of the platform itself | tracked by its own cost module (it eats its own dog food) |
