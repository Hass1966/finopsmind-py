"""Model abstraction. One interface, swappable per cloud: Bedrock on AWS, Azure OpenAI on Azure, Ollama locally.

The LLM is only ever asked to explain facts it is given. It never decides an action.
"""

from __future__ import annotations

import json
import os
from typing import Any, Protocol

import httpx

from ..secret_store import require_secret

SYSTEM_PROMPT = (
    "You are a FinOps analyst. Answer ONLY from the JSON facts provided. "
    "Quote figures exactly as given, cite rule IDs (e.g. FM-003) and resource IDs, "
    "and say 'not in the data' if the facts do not answer the question. Never invent numbers."
)


class LLM(Protocol):
    name: str

    def complete(self, question: str, facts: dict) -> str: ...


def _user_msg(question: str, facts: dict) -> str:
    return f"FACTS:\n{json.dumps(facts, default=str)[:60000]}\n\nQUESTION: {question}"


class FakeLLM:
    """Deterministic stand-in for tests and offline demos: summarises facts without a model."""

    name = "fake"
    last_usage: dict = {"input_tokens": 0, "output_tokens": 0, "latency_ms": 0}

    def complete(self, question: str, facts: dict) -> str:
        s = facts.get("summary", {})
        return (
            f"{s.get('findings', 0)} findings, total monthly saving GBP {s.get('total_monthly_saving', 0)} "
            f"against monthly spend of GBP {s.get('monthly_spend', 0)}. "
            f"Needs approval: {s.get('needs_approval', 0)}. Spend anomalies: {s.get('anomalies', 0)}."
        )


class OllamaLLM:
    name = "ollama"

    def __init__(self, model: str, host: str | None = None):
        self.model, self.host = model, host or os.getenv("OLLAMA_HOST", "http://localhost:11434")

    def complete(self, question: str, facts: dict) -> str:
        r = httpx.post(
            f"{self.host}/api/chat",
            json={
                "model": self.model,
                "stream": False,
                "options": {"temperature": 0},
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": _user_msg(question, facts)},
                ],
            },
            timeout=300,
        )
        r.raise_for_status()
        return r.json()["message"]["content"]


class BedrockLLM:
    """Amazon Bedrock through the Converse API, which is the same call for Claude, Nova, Llama and Mistral.

    No API key: boto3 picks up short lived credentials from the ECS task role, and the role's IAM policy
    decides which model ids may be invoked. ``model`` can be a foundation model id or a cross region
    inference profile id (e.g. ``eu.anthropic...``) so traffic stays in EU regions.
    """

    name = "bedrock"

    def __init__(self, model: str, client: Any = None):
        self.model = model
        if client is None:
            import boto3

            client = boto3.client("bedrock-runtime", region_name=os.getenv("AWS_REGION", "eu-west-2"))
        self.client = client
        self.last_usage: dict = {}

    def complete(self, question: str, facts: dict) -> str:
        kwargs: dict[str, Any] = {
            "modelId": self.model,
            "system": [{"text": SYSTEM_PROMPT}],
            "messages": [{"role": "user", "content": [{"text": _user_msg(question, facts)}]}],
            "inferenceConfig": {"temperature": 0, "maxTokens": 1500},
        }
        if guardrail := os.getenv("FINOPSMIND_BEDROCK_GUARDRAIL_ID"):
            kwargs["guardrailConfig"] = {
                "guardrailIdentifier": guardrail,
                "guardrailVersion": os.getenv("FINOPSMIND_BEDROCK_GUARDRAIL_VERSION", "DRAFT"),
            }
        resp = self.client.converse(**kwargs)
        usage = resp.get("usage", {})
        self.last_usage = {
            "input_tokens": usage.get("inputTokens", 0),
            "output_tokens": usage.get("outputTokens", 0),
            "latency_ms": resp.get("metrics", {}).get("latencyMs"),
        }
        return resp["output"]["message"]["content"][0]["text"]


class AzureOpenAILLM:
    name = "azure_openai"

    def __init__(self, deployment: str):
        from azure.identity import DefaultAzureCredential, get_bearer_token_provider
        from openai import AzureOpenAI

        token = get_bearer_token_provider(
            DefaultAzureCredential(), "https://cognitiveservices.azure.com/.default"
        )
        self.deployment = deployment
        self.client = AzureOpenAI(
            azure_endpoint=os.environ["AZURE_OPENAI_ENDPOINT"],
            azure_ad_token_provider=token,
            api_version=os.getenv("AZURE_OPENAI_API_VERSION", "2024-10-21"),
        )

    def complete(self, question: str, facts: dict) -> str:
        resp = self.client.chat.completions.create(
            model=self.deployment,
            temperature=0,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": _user_msg(question, facts)},
            ],
        )
        return resp.choices[0].message.content or ""


class AnthropicLLM:
    name = "anthropic"

    def __init__(self, model: str):
        self.model = model

    def complete(self, question: str, facts: dict) -> str:
        r = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": require_secret("ANTHROPIC_API_KEY"),
                "anthropic-version": "2023-06-01",
            },
            json={
                "model": self.model,
                "max_tokens": 1500,
                "temperature": 0,
                "system": SYSTEM_PROMPT,
                "messages": [{"role": "user", "content": _user_msg(question, facts)}],
            },
            timeout=120,
        )
        r.raise_for_status()
        return r.json()["content"][0]["text"]


def get_llm(provider: str, model: str) -> LLM:
    """Build the provider. The model id is checked against FINOPSMIND_LLM_ALLOWED_MODELS (and, for Bedrock,
    may come from Parameter Store via FINOPSMIND_LLM_MODEL_PARAM): see llm/registry.py."""
    from .registry import active_model

    if provider != "fake":
        model = active_model(model)
    return {
        "fake": lambda: FakeLLM(),
        "ollama": lambda: OllamaLLM(model),
        "bedrock": lambda: BedrockLLM(model),
        "azure_openai": lambda: AzureOpenAILLM(model),
        "anthropic": lambda: AnthropicLLM(model),
    }[provider]()
