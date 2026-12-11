# FinOpsMind architecture

## 1. Principles

1. **Modules are MCP servers.** Every capability (cost, each spend source, app modernisation, remediation) is a separate MCP server. Modules share no database and talk only through MCP tool contracts, so any module can be swapped, scaled or reused by another product. See [ADR 0001](adr/0001-mcp-as-module-boundary.md).
2. **One contract for every spend source.** Salesforce, Oracle Fusion and SAP S/4HANA each expose the same tool, `spend_snapshot(days)`, returning normalised resources and daily costs. Adding ServiceNow or Workday is one connector plus a five line server.
3. **Rules decide, the LLM explains.** Findings come from a deterministic rules engine with evidence attached. The model only narrates facts it is handed, and the supervisor rejects any narrative that cites figures not in the data. See [ADR 0002](adr/0002-rules-decide-llm-explains.md).
4. **Agents are small and supervised.** Five worker agents each do one job; a supervisor agent runs them, isolates failures and polices their behaviour. See [ADR 0003](adr/0003-supervised-agents.md).
5. **Humans stay in the loop.** A risk policy gates every action; deletes and high risk changes always need a named approver; dry run is the default.
6. **Cloud native on both clouds, one codebase.** Bedrock and RDS on AWS, Azure OpenAI and Azure PostgreSQL on Azure, Ollama and SQLite or Postgres locally.

## 2. Logical view

```mermaid
flowchart LR
  user([FinOps analyst / consultant]) --> api[API<br/>FastAPI]
  api --> sup

  subgraph agents[Agent layer]
    sup[Supervisor agent<br/>guardrails + alerts]
    ing[Ingestion agent]
    det[Detection agent]
    lrn[Learning loop agent]
    rem[Remediation agent]
    mod[Modernisation agent]
    sup --> ing & det & lrn & rem & mod
  end

  subgraph sources[Source modules: same MCP contract]
    sf[Salesforce MCP]
    ora[Oracle Fusion MCP]
    sap[SAP S/4HANA MCP]
  end

  subgraph core[Core modules]
    cost[Cost MCP<br/>store, rules, risk policy,<br/>anomalies, learned patterns]
    appmod[App modernisation MCP<br/>portfolio + 6R]
    remmcp[Remediation MCP<br/>approval queue + executors]
  end

  ing -- spend_snapshot --> sf & ora & sap
  ing -- ingest --> cost
  det -- plan_actions --> cost
  lrn -- spend_anomalies, learn --> cost
  mod -- app_costs --> cost
  mod -- recommend --> appmod
  rem -- submit, pending --> remmcp
  sup --> llm[(LLM<br/>Bedrock / Azure OpenAI / Ollama)]
  cost --> db[(PostgreSQL)]
  sup -. alerts .-> hook[Teams / Slack webhook]

  awsc[AWS Cost Explorer] --> cost
  azc[Azure Cost Management] --> cost
  sfapi[Salesforce REST API] --> sf
  oraapi[Fusion Payables REST API] --> ora
  sapapi[S/4HANA OData<br/>API_JOURNALENTRYITEMBASIC_SRV] --> sap
```

## 3. The agents

| Agent | Job | MCP tools used | Guardrail |
|---|---|---|---|
| **Supervisor** (master orchestration) | Runs the workers in order, polices their behaviour, raises alerts | all, via workers | Isolation, circuit breaker, plausibility check, narrative groundedness, webhook escalation |
| **Ingestion** | Pulls spend from every source module and loads it into the cost module | `spend_snapshot`, `ingest` | One failing source is skipped with an alert; ingest is idempotent |
| **Detection** | Runs the rules engine and risk policy | `plan_actions`, `cost_summary` | Deterministic; no LLM involvement |
| **Learning loop** | Finds new spend patterns (spikes, new spend) and remembers them across runs; recurring patterns are confirmed and escalated as candidate rules | `spend_anomalies`, `learn`, `patterns` | Learned patterns are reported, never auto actioned; humans can dismiss them |
| **Remediation** (auto fix) | Executes what policy allows, queues the rest for approval | `submit`, `pending`, `approve`, `reject`, `history` | Dry run default; deletes and contract actions become tickets; approver recorded |
| **Modernisation** | Links total run cost (cloud + SaaS + ERP) to applications and recommends a 6R disposition | `app_costs`, `recommend` | Rule based dispositions with rationale |

## 4. Agent flow (one review run)

```mermaid
sequenceDiagram
  participant S as Supervisor
  participant I as Ingestion
  participant SRC as Source MCPs (SFDC, Oracle, SAP)
  participant C as Cost MCP
  participant L as Learning loop
  participant M as Modernisation
  participant A as AppMod MCP
  participant R as Remediation MCP
  participant LLM as LLM

  S->>I: run
  loop each source
    I->>SRC: spend_snapshot(30)
    I->>C: ingest(resources, costs)
  end
  S->>C: plan_actions() via Detection
  S->>S: circuit breaker on auto actions
  S->>L: run
  L->>C: spend_anomalies() then learn()
  S->>M: run
  M->>C: app_costs()
  M->>A: recommend(app_costs)
  S->>S: plausibility check (saving vs spend)
  S->>R: submit(decisions) via Remediation
  R-->>S: executed / pending approval
  S->>LLM: explain(question, facts only)
  S->>S: groundedness check; replace narrative if it cites unknown figures
  S-->>S: escalate alerts to webhook
```

Every MCP call is recorded in a trace (agent, module, tool, latency, success) returned with the result.

## 5. AWS deployment (eu-west-2)

![AWS deployment](images/aws-deployment.png)

```mermaid
flowchart TB
  internet([Users]) --> alb[Application Load Balancer, HTTPS<br/>public subnets, 2 AZs]
  subgraph wl[Workload account]
    subgraph vpc[VPC 10.20.0.0/16]
      subgraph aza[AZ a: private subnet]
        api1[Fargate: API + agents]
        core1[Fargate: Cost, AppMod,<br/>Remediation MCP]
        src1[Fargate: Salesforce, Oracle,<br/>SAP MCP]
      end
      subgraph azb[AZ b: private subnet]
        api2[Fargate: API + agents]
        core2[Fargate: Cost, AppMod,<br/>Remediation MCP]
        src2[Fargate: Salesforce, Oracle,<br/>SAP MCP]
      end
      vpce[VPC interface endpoints<br/>bedrock-runtime, secretsmanager,<br/>ssm, ecr, logs, sts]
      subgraph data[Database subnets]
        rdsp[(RDS PostgreSQL primary)]
        rdss[(RDS standby, Multi-AZ)]
      end
    end
    ssm[SSM parameter<br/>active model id]
    bedrock[Amazon Bedrock<br/>approved models, guardrail,<br/>invocation logging]
    rdssecret[RDS managed secret]
  end
  subgraph sec[Security account]
    sm[Secrets Manager<br/>integration tokens, webhook]
    kms[KMS customer managed key]
  end
  alb --> api1 & api2
  api1 & api2 --> core1 & core2
  api1 & api2 --> src1 & src2
  core1 & core2 --> rdsp
  rdsp -. sync replication .- rdss
  api1 & api2 & core1 & src1 --> vpce
  vpce --> bedrock
  vpce --> ssm
  vpce --> sm
  vpce --> rdssecret
  sm -. encrypted by .- kms
  src1 & src2 --> nat[NAT gateways] --> saas[Salesforce, Oracle Fusion,<br/>S/4HANA APIs]
```

| Tier | Service | Resilience and security |
|---|---|---|
| Edge | ALB with TLS 1.3 policy (add AWS WAF per environment) | Multi-AZ |
| Compute | ECS Fargate, one service per module (7 services), one image from ECR | 2 tasks per service, one per AZ |
| Data | RDS PostgreSQL 16 | Multi-AZ, encrypted, 7 day backups, password managed and rotated by RDS |
| AI | Amazon Bedrock via EU inference profiles | Task role allow list, VPC endpoint, guardrail, invocation logging |
| Model choice | SSM Parameter Store | Changed after `finopsmind-eval`; app and IAM allow lists |
| Secrets | Secrets Manager in a separate security account | Customer managed KMS key; readable only by the task role through the VPC endpoint |
| Private AWS access | Interface endpoints and S3 gateway endpoint | Bedrock, secrets, parameters and images never cross the internet |
| Egress | NAT gateway per AZ | Outbound to SaaS and ERP APIs only |
| Ops | CloudWatch Logs, Container Insights, CloudTrail | 30 day app logs, 90 day model invocation logs |

Bedrock access, secrets and model switching are explained in detail in
[aws-bedrock-and-secrets.md](aws-bedrock-and-secrets.md), with decisions in ADR 0004 and ADR 0005.

## 6. Azure deployment (uksouth)

```mermaid
flowchart TB
  internet([Users]) --> fd[Front Door + WAF] --> ingress[Container Apps ingress<br/>API only, external]
  subgraph vnet[VNet 10.30.0.0/16]
    subgraph cae[Container Apps environment, zone redundant]
      api[API + agents x2+]
      core[Cost, AppMod, Remediation MCP<br/>x2+ each, internal]
      src[Salesforce, Oracle, SAP MCP<br/>x2+ each, internal]
    end
    pg[(PostgreSQL Flexible Server<br/>zone redundant HA, private)]
  end
  ingress --> api
  api --> core & src
  core --> pg
  api --> aoai[Azure OpenAI<br/>Entra ID auth, no keys]
  core --> cm[Cost Management API]
  src --> saas[Salesforce, Oracle Fusion,<br/>S/4HANA APIs]
  mi[User assigned managed identity] -.-> cae
  kv[Key Vault<br/>source API credentials] -.-> cae
  law[Log Analytics] -.-> cae
```

| Tier | AWS | Azure |
|---|---|---|
| Edge | ALB (add WAF) | Front Door + WAF, Container Apps ingress |
| Compute | ECS Fargate | Azure Container Apps |
| Database | RDS PostgreSQL Multi-AZ | PostgreSQL Flexible Server, zone redundant HA |
| LLM | Bedrock | Azure OpenAI (or Microsoft Foundry) |
| Identity | IAM task role | User assigned managed identity |
| Secrets | Secrets Manager, separate security account | Key Vault |
| Observability | CloudWatch | Log Analytics / Application Insights |
| IaC | `infra/aws` (Terraform) | `infra/azure` (Terraform) |

## 7. Source system integration

| Source | API | What is read | Normalised as |
|---|---|---|---|
| Salesforce | REST, SOQL on `UserLicense` and `User.LastLoginDate` | Seats assigned vs active in 90 days | `saas` licence resource with seat counts |
| Oracle Fusion | REST, Payables `invoices` resource | Invoices from IT suppliers | `erp` contract per supplier, cost amortised over service period |
| SAP S/4HANA | OData, `API_JOURNALENTRYITEMBASIC_SRV` | Journal lines on IT GL accounts, by cost centre | `erp` contract per supplier, mapped to apps via cost centre |

All three are read only. Credentials live in Secrets Manager or Key Vault and are injected per module, so a compromised module cannot read another source's credentials.

## 8. Security and governance

* Read only access to clouds, SaaS and ERPs; only the remediation module can change anything, and only within policy.
* Only the API is internet facing; MCP modules are internal to the VPC or VNet.
* The LLM sees aggregated findings only, never credentials; its narrative is checked against the facts before anyone sees it.
* No API keys for AWS services: the task role is the only identity. Integration secrets live in a separate security account and are fetched at runtime by ARN (`secret_store.py`); nothing secret is in code, images, task definitions or Terraform state.
* Models are switched by configuration and compared with `finopsmind-eval` first; app and IAM allow lists both have to agree.
* Full audit trail: trace of every MCP call, every remediation action with approver and timestamp.
* All data in this repository is synthetic.

## 9. Non functional targets

| Concern | Target |
|---|---|
| Availability | 99.9% (two AZs, managed DB HA) |
| RPO / RTO | 5 min / 1 hour (PITR, redeploy from IaC) |
| Review run latency | under 30 s for 10k resources, excluding LLM |
| Cost of the platform itself | tracked by its own cost module |
