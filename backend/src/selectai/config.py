from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/src/selectai/config.py -> parents[3] is the repo root, where .env lives.
REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    # extra="ignore": .env also holds Docker-only variables (e.g. TARGET_PG_PASSWORD).
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    # App database
    app_db_url: str = "postgresql+psycopg://selectai:selectai@localhost:5434/selectai"
    test_app_db_url: str = "postgresql+psycopg://selectai:selectai@localhost:5434/selectai_test"

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # Target databases
    plant_db_admin_url: str = ""
    plant_db_ro_url: str = ""
    quality_db_admin_url: str = ""
    quality_db_ro_url: str = ""
    ro_password: SecretStr = SecretStr("")

    # Model
    openrouter_api_key: SecretStr = SecretStr("")
    openrouter_base_url: str = "https://openrouter.ai/api"
    agent_model: str = "anthropic/claude-sonnet-5.5"
    agent_fallback_model: str = "anthropic/claude-opus-5"
    agent_effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    agent_max_tokens: int = 32000
    agent_max_model_calls: int = 25
    max_prompt_examples: int = 30  # verified examples in the system prompt, the newest ones

    # Sessions and secrets
    session_secret: SecretStr = SecretStr("")
    session_max_age_s: int = 43200
    fernet_key: SecretStr = SecretStr("")

    # Query limits
    row_cap: int = 1000
    preview_rows: int = 50
    normal_timeout_s: int = 30
    approved_timeout_s: int = 300
    default_scan_limit: int = 5_000_000
    default_rows_per_second: float = 500_000.0

    # Retention
    result_cache_ttl_s: int = 14400
    retention_days: int = 30

    # Dashboards
    app_timezone: str = "UTC"  # refresh schedules are read in it, for example "Asia/Kolkata"
    refresh_stale_after_s: int = 600  # after this, a report still refreshing can be claimed again
    insight_effort: Literal["low", "medium", "high"] = "low"
    insight_max_tokens: int = 2000

    # Tracing
    otlp_endpoint: str = "http://localhost:4317"
    tracing_enabled: bool = True

    # Synthetic data
    synth_seed: int = 42
    generated_dir: str = "../data/generated"
    fixed_today: date | None = None  # when set, the app treats this as today's date

    # Prices in $ per million tokens
    price_input_per_mtok: float = 4.0
    price_output_per_mtok: float = 20.0
    price_cache_read_per_mtok: float = 0.20
    price_cache_write_per_mtok: float = 5.0

    @property
    def today(self) -> date:
        return self.fixed_today or date.today()


@lru_cache
def get_settings() -> Settings:
    return Settings()
