# FinOpsMind on AWS: Bedrock access, secrets and model switching

This note explains three design questions and shows where each answer lives in the code.

1. How access to Amazon Bedrock is controlled.
2. How secrets are managed, including keeping them outside the workload's own network and account.
3. How the LLM can be changed and tested without changing behaviour.

![AWS deployment](images/aws-deployment.png)

## 1. Bedrock access: an identity, not a key

FinOpsMind holds no Bedrock API key. Each ECS Fargate task runs as an IAM task role. AWS issues that
role short lived credentials, which the SDK refreshes automatically, so there is no long lived key to
store, leak or rotate. Access is then controlled in layers.

| Layer | Control | Where |
|---|---|---|
| Identity | Task role may call `bedrock:InvokeModel` only on the approved model ARNs. The Converse API is authorised by `InvokeModel`; there is no separate Converse permission. | `infra/aws/iam.tf` |
| Network | Calls go through a `bedrock-runtime` VPC interface endpoint, so prompts containing cost data never cross the internet. The endpoint policy repeats the allow list for the task role only. | `infra/aws/endpoints.tf` |
| Data residency | Models are referenced by EU cross region inference profiles (`eu.` prefix), so requests stay in EU regions. | `infra/aws/bedrock.tf` |
| Content | A Bedrock Guardrail is applied on every call: it blocks prompt injection and masks names and email addresses in answers. | `bedrock.tf`, `llm/providers.py` |
| Audit | Model invocation logging writes every prompt and response to CloudWatch; CloudTrail records who invoked which model and when. | `bedrock.tf` |
| Behaviour | Rules decide every action and the model only explains (ADR 0002), so even a misbehaving model cannot change what the platform does. | `agents/supervisor.py` |

Bedrock does offer API keys, but they are intended for exploration. For a workload an IAM role is
the stronger control: it is scoped, short lived, auditable, and can be revoked centrally. An
organisation can add a service control policy that restricts Bedrock to approved models across every
account.

## 2. Secrets

### What counts as a secret here

Anything the app needs that IAM cannot provide:

| Secret | Used by | Stored in |
|---|---|---|
| Salesforce, Oracle Fusion and S/4HANA API tokens | Source MCP modules | Security account, Secrets Manager |
| Teams or Slack alert webhook URL (it carries a token) | Supervisor | Security account, Secrets Manager |
| Keys for non AWS models (Anthropic, Azure OpenAI), only if used | LLM provider | Security account, Secrets Manager |
| PostgreSQL master password | All modules via `database_url` | Workload account, created and rotated by RDS |

Bedrock, Cost Explorer, CloudWatch and SSM need no secret at all: the task role covers them.

### Why a separate account, not just a separate VPC

AWS Secrets Manager is a regional service. It does not live inside a VPC, so "putting the vault in
another VPC" does not isolate it. What a VPC gives you is a private path to it (an interface endpoint).
The real isolation boundary in AWS is the account. The design therefore uses both:

* **Security account owns the secrets.** Secrets are encrypted with a customer managed KMS key in that
  account. The security team owns the key and the values; the workload team can read, never change.
* **Resource policy names one reader.** Each secret's policy allows `GetSecretValue` only to the
  workload's task role, and only when the request arrives through the workload VPC's Secrets Manager
  endpoint (`aws:SourceVpce`). An explicit deny blocks any other path from the workload account.
* **KMS policy matches.** The task role may decrypt only via Secrets Manager (`kms:ViaService`), so it
  cannot use the key directly.
* **No credential to fetch a credential.** The task proves who it is through its role. Identity is the
  root of trust, so there is no bootstrap secret anywhere.
* **Values never enter Terraform.** Terraform creates empty secrets and the policies; values are set by
  the security team out of band, so they never appear in Terraform state. Rotation can be attached
  per secret with a rotation Lambda.

The RDS master password stays in the workload account because RDS manages it there. It is generated
and rotated by RDS and never appears in Terraform, the image or the repository.

### How the app reads secrets

`src/finopsmind/secret_store.py` resolves each setting in this order:

1. `NAME` in the environment (local development, or ECS injecting the value from Secrets Manager).
2. `NAME_SECRET_ARN`: the app fetches the value from Secrets Manager with the task role. `#key`
   selects a field of a JSON secret.

Fetched values are cached for five minutes, so a rotated secret is picked up without a restart, and
values are never logged. The task definition only ever contains ARNs.

### If a HashiCorp Vault is required

Some organisations standardise on Vault. The same principles apply:

* Run Vault in a shared services VPC, ideally in the security account.
* Expose it to workload VPCs through PrivateLink (a Network Load Balancer endpoint service) or a
  Transit Gateway, never over the internet.
* Use Vault's AWS IAM auth method. The task signs an STS request with its role, and Vault maps that role
  to a narrow policy. Again there is no bootstrap token.
* Only `secret_store.py` would change; the rest of the app is unaffected.

## 3. Changing and testing the model

### Changing

* The live model id is held in an SSM parameter, `/finopsmind/llm/active-model`.
* The Converse API is the same call for Claude, Amazon Nova, Llama and Mistral, so a switch is a
  configuration change with no code change and no redeploy (`llm/registry.py` re-reads it every minute).
* Two allow lists guard it. The app refuses any model outside `FINOPSMIND_LLM_ALLOWED_MODELS`, and IAM
  refuses anything outside the approved ARNs. A wrong parameter value therefore fails closed.
* The same abstraction covers other providers (Azure OpenAI, Anthropic, local Ollama) through
  `llm/providers.py`.

### Testing before promotion

`finopsmind-eval` runs one supervised review over synthetic data, captures the exact facts the LLM
would see, and asks every candidate the same questions on those facts.

```bash
finopsmind-eval --models \
  bedrock:eu.amazon.nova-lite-v1:0,bedrock:eu.anthropic.claude-haiku-4-5-20251001-v1:0 \
  --json results.json
```

| Metric | Meaning |
|---|---|
| Grounded | Share of answers citing no figure or rule id that is not in the facts (the same check the supervisor enforces at run time) |
| Coverage | Share of answers that mention the key fact asked about, or say "not in the data" when the facts cannot answer |
| Latency, tokens, est. cost | From the Converse response, priced per model |

A model is promoted (champion and challenger) by updating the parameter:

```bash
aws ssm put-parameter --name /finopsmind/llm/active-model \
  --value eu.amazon.nova-lite-v1:0 --overwrite
```

CI runs the same harness with a deterministic fake model on every push and fails if groundedness drops
below 100%. Bedrock's own model evaluation jobs can be added for larger, human rated test sets.

## 4. One request, end to end

```mermaid
sequenceDiagram
  participant T as Fargate task (task role)
  participant S as SSM Parameter Store
  participant SM as Secrets Manager (security account)
  participant B as Bedrock (via VPC endpoint)
  participant L as CloudWatch / CloudTrail
  T->>T: credentials from the task role (short lived, auto refreshed)
  T->>S: GetParameter active-model (via endpoint)
  S-->>T: eu.anthropic.claude-haiku-4-5...
  T->>T: check allow list
  T->>SM: GetSecretValue salesforce (via endpoint, cross account)
  SM-->>T: token (decrypted with security account KMS key)
  T->>T: rules produce findings, policy decides actions
  T->>B: Converse(model, facts, guardrail)
  B-->>T: narrative + token usage
  T->>T: groundedness check, fall back to deterministic text if it fails
  B-->>L: invocation log, CloudTrail event
```

## 5. What happens if something leaks

| Scenario | Impact | Why |
|---|---|---|
| Container image or repository is exposed | None | No secrets in either; only ARNs and parameter names |
| Terraform state is exposed | None for integration secrets | Secret values are never written by Terraform |
| A task is compromised | Limited to that role's read access, for as long as it runs | Credentials are short lived; secrets readable only from inside the VPC; no write access to the estate |
| A developer copies the task role credentials outside the VPC | Secrets and Bedrock calls refused | `aws:SourceVpce` conditions and the endpoint policy |
| Someone points the app at an unapproved model | Refused | App allow list and IAM allow list |

All data in this repository is synthetic.
