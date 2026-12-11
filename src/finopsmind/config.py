"""Runtime configuration, read from environment variables so the same code runs locally, on AWS and on Azure."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _database_url() -> str:
    """Local: FINOPSMIND_DATABASE_URL or SQLite. AWS: built from the RDS managed secret (see secret_store)."""
    from .secret_store import database_url_from_rds_secret, get_secret

    return (database_url_from_rds_secret() or get_secret("FINOPSMIND_DATABASE_URL")
            or "sqlite:///finopsmind.db")


@dataclass(frozen=True)
class Settings:
    database_url: str = field(default_factory=lambda: _database_url())
    # ollama | bedrock | azure_openai | anthropic | fake
    llm_provider: str = field(default_factory=lambda: os.getenv("FINOPSMIND_LLM_PROVIDER", "fake"))
    llm_model: str = field(default_factory=lambda: os.getenv("FINOPSMIND_LLM_MODEL", "llama3.1"))
    # Findings at or below this risk score may be auto applied; above it they need human approval.
    auto_apply_max_risk: int = field(
        default_factory=lambda: int(os.getenv("FINOPSMIND_AUTO_APPLY_MAX_RISK", "2"))
    )
    dry_run: bool = field(
        default_factory=lambda: os.getenv("FINOPSMIND_DRY_RUN", "true").lower() == "true"
    )


def get_settings() -> Settings:
    return Settings()
