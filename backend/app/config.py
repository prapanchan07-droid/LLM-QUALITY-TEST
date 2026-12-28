"""Settings read from environment variables and the repo-root .env file."""

import os
import uuid
from functools import lru_cache
from pathlib import Path

from dotenv import dotenv_values
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE, env_file_encoding="utf-8", extra="ignore"
    )

    # SecretStr keeps values out of logs and tracebacks (NFR-7).
    database_url: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    groq_api_key: SecretStr | None = None
    openrouter_api_key: SecretStr | None = None
    nvidia_api_key: SecretStr | None = None  # off without it, and only used when named
    # Paid. Without it the Claude judge is off. A name of our own, so that a
    # key which other tools left in the environment is never spent.
    qe_anthropic_key: SecretStr | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()


def operator_id() -> str | None:
    """The account of who runs the platform, with sign-in (QE_OPERATOR_ID)."""
    try:
        return str(uuid.UUID((get_secret("QE_OPERATOR_ID") or "").strip()))
    except ValueError:
        return None


def get_secret(name: str) -> str | None:
    """A variable chosen at run time: the environment first, then .env."""
    if name in os.environ:
        return os.environ[name] or None
    return dotenv_values(ENV_FILE, encoding="utf-8").get(name) or None
