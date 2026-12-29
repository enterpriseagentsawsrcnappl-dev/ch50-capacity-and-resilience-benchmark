"""Runtime settings, read from environment variables (12-factor)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="BENCH_", extra="ignore")

    database_url: str | None = None          # None: in-memory store (tests, local demo)
    model_provider: str = "offline"          # "offline" or "bedrock" (report writing only)
    bedrock_model_id: str = "anthropic.claude-3-5-haiku-20241022-v1:0"
    aws_region: str = "us-east-1"
    slo_p95_ms: float = 2000.0               # a level breaches the SLO above this p95
    error_limit: float = 0.01                # or above this error rate
    recovery_budget_s: float = 120.0         # PRD: recovery after an injected fault under 2 minutes


@lru_cache
def get_settings() -> Settings:
    return Settings()
