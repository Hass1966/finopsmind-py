# ADR 0002: Rules decide, the LLM explains

**Status:** accepted

## Context
FinOps recommendations change infrastructure and money. A hallucinated saving or resource ID destroys trust, and an LLM choosing to delete a resource is an unacceptable risk.

## Decision
* Findings are produced only by deterministic rules, each with evidence and a risk score.
* A risk policy, not the model, decides whether an action is auto applied, dry run, or sent for approval. Deletes always need approval.
* The LLM receives only the structured facts from the run, at temperature 0, and must cite rule and resource IDs or say "not in the data".

## Consequences
* Every number in a narrative can be traced to a rule and a cost record.
* The model can be swapped (Bedrock, Azure OpenAI, local Llama) without changing behaviour.
* Evals focus on faithfulness of the narrative to the facts (roadmap: automated groundedness checks).
