"""Which model is active, and which models are allowed.

Swapping a model is a configuration change, not a code change:

* ``FINOPSMIND_LLM_MODEL_PARAM`` names an SSM Parameter Store parameter holding the active model id.
  Changing that parameter (after the model passes the eval harness) promotes a new model.
* Otherwise ``FINOPSMIND_LLM_MODEL`` is used, which suits local runs.
* ``FINOPSMIND_LLM_ALLOWED_MODELS`` (comma separated) is the application side allow list. On AWS the
  same list is enforced again by the task role's IAM policy, so a wrong parameter value fails closed.

Because rules decide every action (ADR 0002), changing the model can only change the wording of
explanations, never what FinOpsMind does.
"""

from __future__ import annotations

import os
import time
from typing import Any

_param_cache: dict[str, tuple[float, str]] = {}
_ssm: Any = None


def set_ssm_client(client: Any) -> None:
    global _ssm
    _ssm = client
    _param_cache.clear()


def _ssm_client() -> Any:
    global _ssm
    if _ssm is None:
        import boto3

        _ssm = boto3.client("ssm", region_name=os.getenv("AWS_REGION", "eu-west-2"))
    return _ssm


def allowed_models() -> set[str] | None:
    raw = os.getenv("FINOPSMIND_LLM_ALLOWED_MODELS", "").strip()
    return {m.strip() for m in raw.split(",") if m.strip()} or None


class ModelNotAllowed(ValueError):
    pass


def check_allowed(model: str) -> str:
    allowed = allowed_models()
    if allowed is not None and model not in allowed:
        raise ModelNotAllowed(f"Model {model!r} is not on the approved list {sorted(allowed)}.")
    return model


def active_model(default: str) -> str:
    """Return the model id to use now, checked against the allow list."""
    param = os.getenv("FINOPSMIND_LLM_MODEL_PARAM")
    if not param:
        return check_allowed(default)
    ttl = float(os.getenv("FINOPSMIND_MODEL_PARAM_TTL", "60"))
    now = time.monotonic()
    hit = _param_cache.get(param)
    if hit and now - hit[0] < ttl:
        return check_allowed(hit[1])
    value = _ssm_client().get_parameter(Name=param)["Parameter"]["Value"].strip()
    _param_cache[param] = (now, value)
    return check_allowed(value)
