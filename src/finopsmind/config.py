"""Runtime configuration, read from environment variables so the same code runs locally, on AWS and on Azure."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Settings:
    database_url: str = field(
        default_factory=lambda: os.getenv("FINOPSMIND_DATABASE_URL", "sqlite:///finopsmind.db")
    )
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
