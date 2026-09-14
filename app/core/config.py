"""
app/core/config.py

Centralised application settings loaded from environment variables (or a
``.env`` file at the project root).

Uses ``pydantic-settings`` so every setting is validated at startup and
documented via type hints.  Add new settings here — never read
``os.environ`` directly in router or service code.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """MS2 runtime configuration.

    All fields have safe defaults so the service starts without any env
    file during development.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ------------------------------------------------------------------
    # Authentication (§13 — disabled by default for the prototype)
    # ------------------------------------------------------------------
    auth_enabled: bool = False
    """Set to ``True`` to require an ``X-API-Key`` header on every
    ``/api/v1/*`` request.  When ``False`` the dependency is a no-op."""

    api_key: str = ""
    """Expected API key value.  Only checked when ``auth_enabled`` is
    ``True``.  Must be a non-empty string in production."""


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the singleton :class:`Settings` instance.

    Cached so the ``.env`` file is read at most once per process.
    """
    return Settings()
