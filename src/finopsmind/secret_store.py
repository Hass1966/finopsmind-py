"""Resolve secrets at runtime without baking them into config or images.

Lookup order for a setting called NAME:

1. ``NAME`` in the environment. Used locally (a .env file) and when ECS injects the value from
   Secrets Manager through the task definition's ``secrets`` block.
2. ``NAME_SECRET_ARN`` in the environment. The app fetches the value from AWS Secrets Manager using
   the task role, so no credential is ever stored to fetch a credential. Append ``#key`` to the ARN to
   read one field of a JSON secret, e.g. ``...:secret:finopsmind/salesforce#token``.

Values fetched at runtime are cached for ``FINOPSMIND_SECRET_TTL`` seconds (default 300), so a secret
rotated in Secrets Manager is picked up without a restart. Values are never logged.
"""

from __future__ import annotations

import json
import os
import threading
import time
from typing import Any

_cache: dict[str, tuple[float, str]] = {}
_lock = threading.Lock()
_client: Any = None


def _secrets_client() -> Any:
    global _client
    if _client is None:
        import boto3  # optional dependency: pip install finopsmind[aws]

        _client = boto3.client("secretsmanager", region_name=os.getenv("AWS_REGION", "eu-west-2"))
    return _client


def set_client(client: Any) -> None:
    """Inject a Secrets Manager client (tests use a botocore Stubber)."""
    global _client
    _client = client
    clear_cache()


def clear_cache() -> None:
    with _lock:
        _cache.clear()


def _fetch(ref: str) -> str:
    arn, _, key = ref.partition("#")
    value = _secrets_client().get_secret_value(SecretId=arn)["SecretString"]
    if key:
        return str(json.loads(value)[key])
    return value


def get_secret(name: str, default: str | None = None) -> str | None:
    """Return the secret called ``name``, or ``default`` when it is not configured anywhere."""
    if (direct := os.getenv(name)) is not None:
        return direct
    ref = os.getenv(f"{name}_SECRET_ARN")
    if not ref:
        return default
    ttl = float(os.getenv("FINOPSMIND_SECRET_TTL", "300"))
    now = time.monotonic()
    with _lock:
        hit = _cache.get(ref)
        if hit and now - hit[0] < ttl:
            return hit[1]
    value = _fetch(ref)
    with _lock:
        _cache[ref] = (now, value)
    return value


def require_secret(name: str) -> str:
    value = get_secret(name)
    if value is None:
        raise RuntimeError(f"Secret {name} is not configured (set {name} or {name}_SECRET_ARN).")
    return value


def database_url_from_rds_secret() -> str | None:
    """Build a PostgreSQL URL from the RDS managed master secret (JSON with username and password).

    RDS creates and rotates that secret itself (manage_master_user_password), so the password is never
    written into Terraform state, the task definition or this repo.
    """
    if not os.getenv("FINOPSMIND_DB_SECRET_ARN"):
        return None
    creds = json.loads(require_secret("FINOPSMIND_DB"))
    host = os.environ["FINOPSMIND_DB_HOST"]
    name = os.getenv("FINOPSMIND_DB_NAME", "finopsmind")
    from urllib.parse import quote

    return (f"postgresql+psycopg://{quote(creds['username'], safe='')}:{quote(creds['password'], safe='')}"
            f"@{host}:5432/{name}?sslmode=require")
