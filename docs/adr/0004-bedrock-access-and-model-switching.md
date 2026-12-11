# ADR 0004: Bedrock access by IAM role, model chosen by configuration

**Status:** accepted

## Context
FinOpsMind sends cost facts to an LLM for explanation. Access to the model must be controlled and
audited, the data must stay private and in region, and the team must be able to change models as
better or cheaper ones appear without risking behaviour changes.

## Decision
* No Bedrock API keys. The ECS task role is the only identity, with `bedrock:InvokeModel` on an
  explicit allow list of model and inference profile ARNs.
* Bedrock is reached through a `bedrock-runtime` VPC endpoint whose policy repeats the allow list.
* Models are referenced by EU cross region inference profiles.
* The active model id lives in SSM Parameter Store and is checked against an application allow list.
* A Bedrock Guardrail and model invocation logging apply to every call.
* Models are compared with `finopsmind-eval` (groundedness, coverage, latency, cost) on identical facts
  before promotion.

## Consequences
* Switching models is a parameter change, not a release; rolling back is the same.
* Two independent allow lists (app and IAM) mean a misconfiguration fails closed.
* Because rules decide actions (ADR 0002), a new model can only change wording, which the
  groundedness check and evals measure.
* Adding a model needs an IAM change (a reviewed Terraform change), which is the intended governance.
