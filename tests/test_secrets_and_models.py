"""Secrets, model switching and model evaluation, all offline (botocore Stubber, no AWS calls)."""

import json

import boto3
import pytest
from botocore.stub import Stubber

from finopsmind import secret_store
from finopsmind.agents import check_grounded
from finopsmind.evals.compare import QUESTIONS, capture_facts, evaluate_model, to_markdown
from finopsmind.llm import registry
from finopsmind.llm.providers import BedrockLLM, FakeLLM, get_llm

ARN = "arn:aws:secretsmanager:eu-west-2:111111111111:secret:finopsmind/salesforce-AbCdEf"


def _client(service):
    return boto3.client(service, region_name="eu-west-2", aws_access_key_id="x", aws_secret_access_key="x")


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for var in ("FINOPSMIND_SFDC_TOKEN", "FINOPSMIND_SFDC_TOKEN_SECRET_ARN", "FINOPSMIND_LLM_MODEL_PARAM",
                "FINOPSMIND_LLM_ALLOWED_MODELS", "FINOPSMIND_DB_SECRET_ARN", "FINOPSMIND_DB"):
        monkeypatch.delenv(var, raising=False)
    yield
    secret_store.set_client(None)
    registry.set_ssm_client(None)


# ---------- secrets ----------

def test_plain_env_wins_and_nothing_is_fetched(monkeypatch):
    monkeypatch.setenv("FINOPSMIND_SFDC_TOKEN", "local-dev-token")
    assert secret_store.get_secret("FINOPSMIND_SFDC_TOKEN") == "local-dev-token"


def test_secret_fetched_by_arn_with_json_key_and_cached(monkeypatch):
    sm = _client("secretsmanager")
    stub = Stubber(sm)
    stub.add_response("get_secret_value", {"SecretString": json.dumps({"token": "s3cr3t"})}, {"SecretId": ARN})
    secret_store.set_client(sm)
    monkeypatch.setenv("FINOPSMIND_SFDC_TOKEN_SECRET_ARN", f"{ARN}#token")
    with stub:
        assert secret_store.get_secret("FINOPSMIND_SFDC_TOKEN") == "s3cr3t"
        assert secret_store.get_secret("FINOPSMIND_SFDC_TOKEN") == "s3cr3t"  # second call served from cache
    stub.assert_no_pending_responses()


def test_rotated_secret_is_picked_up_after_ttl(monkeypatch):
    sm = _client("secretsmanager")
    stub = Stubber(sm)
    stub.add_response("get_secret_value", {"SecretString": "old"}, {"SecretId": ARN})
    stub.add_response("get_secret_value", {"SecretString": "new"}, {"SecretId": ARN})
    secret_store.set_client(sm)
    monkeypatch.setenv("FINOPSMIND_SFDC_TOKEN_SECRET_ARN", ARN)
    monkeypatch.setenv("FINOPSMIND_SECRET_TTL", "0")
    with stub:
        assert secret_store.get_secret("FINOPSMIND_SFDC_TOKEN") == "old"
        assert secret_store.get_secret("FINOPSMIND_SFDC_TOKEN") == "new"


def test_missing_secret_fails_loudly_without_leaking():
    assert secret_store.get_secret("FINOPSMIND_SFDC_TOKEN") is None
    with pytest.raises(RuntimeError, match="FINOPSMIND_SFDC_TOKEN_SECRET_ARN"):
        secret_store.require_secret("FINOPSMIND_SFDC_TOKEN")


def test_database_url_built_from_rds_managed_secret(monkeypatch):
    sm = _client("secretsmanager")
    stub = Stubber(sm)
    rds_arn = "arn:aws:secretsmanager:eu-west-2:111111111111:secret:rds!db-123"
    stub.add_response("get_secret_value",
                      {"SecretString": json.dumps({"username": "finops", "password": "p@ss/word"})},
                      {"SecretId": rds_arn})
    secret_store.set_client(sm)
    monkeypatch.setenv("FINOPSMIND_DB_SECRET_ARN", rds_arn)
    monkeypatch.setenv("FINOPSMIND_DB_HOST", "db.internal")
    with stub:
        url = secret_store.database_url_from_rds_secret()
    assert url == "postgresql+psycopg://finops:p%40ss%2Fword@db.internal:5432/finopsmind?sslmode=require"


# ---------- model switching ----------

def test_active_model_comes_from_parameter_store(monkeypatch):
    ssm = _client("ssm")
    stub = Stubber(ssm)
    stub.add_response("get_parameter",
                      {"Parameter": {"Name": "/finopsmind/llm/active-model", "Value": "eu.amazon.nova-lite-v1:0"}},
                      {"Name": "/finopsmind/llm/active-model"})
    registry.set_ssm_client(ssm)
    monkeypatch.setenv("FINOPSMIND_LLM_MODEL_PARAM", "/finopsmind/llm/active-model")
    with stub:
        assert registry.active_model("ignored-default") == "eu.amazon.nova-lite-v1:0"


def test_model_outside_allow_list_is_refused(monkeypatch):
    monkeypatch.setenv("FINOPSMIND_LLM_ALLOWED_MODELS", "eu.amazon.nova-lite-v1:0, eu.amazon.nova-pro-v1:0")
    assert registry.active_model("eu.amazon.nova-pro-v1:0") == "eu.amazon.nova-pro-v1:0"
    with pytest.raises(registry.ModelNotAllowed):
        get_llm("bedrock", "some.unapproved-model-v1:0")


def _converse_response(text, tin=1200, tout=80):
    return {"output": {"message": {"role": "assistant", "content": [{"text": text}]}},
            "stopReason": "end_turn", "usage": {"inputTokens": tin, "outputTokens": tout, "totalTokens": tin + tout},
            "metrics": {"latencyMs": 420}}


def test_bedrock_uses_converse_records_usage_and_applies_guardrail(monkeypatch):
    rt = _client("bedrock-runtime")
    stub = Stubber(rt)
    monkeypatch.setenv("FINOPSMIND_BEDROCK_GUARDRAIL_ID", "gr-123")
    monkeypatch.setenv("FINOPSMIND_BEDROCK_GUARDRAIL_VERSION", "1")
    stub.add_response("converse", _converse_response("All good."))
    llm = BedrockLLM("eu.amazon.nova-lite-v1:0", client=rt)
    with stub:
        assert llm.complete("q", {"summary": {}}) == "All good."
    assert llm.last_usage == {"input_tokens": 1200, "output_tokens": 80, "latency_ms": 420}


# ---------- model evaluation ----------

@pytest.fixture(scope="module")
def facts():
    return capture_facts()


def test_fake_model_is_fully_grounded(facts):
    result = evaluate_model("fake:fake", FakeLLM(), facts)
    assert result.groundedness == 1.0
    assert len(result.answers) == len(QUESTIONS)


def test_eval_scores_a_stubbed_bedrock_model_and_catches_hallucination(facts):
    """Two Bedrock candidates on the same facts: one answers from the data, one invents a figure."""
    s = facts["summary"]
    top = max((d for ds in facts["plan"]["decisions"].values() for d in ds),
              key=lambda d: d["finding"]["monthly_saving"])["finding"]
    good = [
        f"{s['needs_approval']} actions need your approval.",
        f"Total monthly saving is GBP {s['total_monthly_saving']}.",
        f"{top['rule_id']} on {top['resource_id']}.",
        f"Monthly spend is GBP {s['monthly_spend']}.",
        "That is not in the data.",
    ]
    rt = _client("bedrock-runtime")
    stub = Stubber(rt)
    for text in good:
        stub.add_response("converse", _converse_response(text))
    with stub:
        honest = evaluate_model("bedrock:eu.amazon.nova-lite-v1:0",
                                BedrockLLM("eu.amazon.nova-lite-v1:0", client=rt), facts)
    assert honest.groundedness == 1.0 and honest.coverage == 1.0
    assert honest.tokens == (6000, 400) and honest.est_cost_usd == pytest.approx(0.000456)

    rt2 = _client("bedrock-runtime")
    stub2 = Stubber(rt2)
    for _ in QUESTIONS:
        stub2.add_response("converse", _converse_response("Kubernetes in Tokyo costs GBP 48213.77 a month (FM-999)."))
    with stub2:
        liar = evaluate_model("bedrock:liar", BedrockLLM("liar", client=rt2), facts)
    assert liar.groundedness == 0.0
    assert check_grounded(liar.answers[0].answer, facts)
    assert "| bedrock:liar | 0% |" in to_markdown([honest, liar])
