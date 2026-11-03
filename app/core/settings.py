"""pydantic-settings config. Nothing else reads os.environ directly."""

from __future__ import annotations

from pathlib import Path

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.security.service_auth_keys import parse_trusted_issuers

_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    # hide_input_in_errors: a validation error must never echo a secret.
    model_config = SettingsConfigDict(env_file=_ENV_FILE, extra="ignore", hide_input_in_errors=True)

    # development | staging | production
    env: str = "development"
    # DEBUG | INFO | WARNING | ERROR
    log_level: str = "INFO"
    # Error-only Sentry is opt-in. The DSN is injected by the deployment and
    # is never required for local work.
    sentry_dsn: SecretStr = Field(default=SecretStr(""), validation_alias="SENTRY_DSN")

    database_url: str = ""
    redis_url: str = "redis://localhost:6379"
    # Its own arq queue, so another service's worker on the same Redis never
    # takes an intelligence job. arq's shared default is refused below.
    arq_queue_name: str = "arq:intelligence"

    # A-03: who may call this service. Public keys only; empty means every
    # authenticated route answers 503. Malformed refuses to start.
    service_auth_trusted_issuers: str = ""
    intelligence_callers: list[str] = Field(default_factory=list)
    admin_callers: list[str] = Field(default_factory=list)

    # A-03: this service's own identity, for calling inroad-sourcing.
    sourcing_base_url: str = ""
    sourcing_timeout_seconds: float = Field(default=15.0, gt=0, le=60)
    service_token_issuer: str = "inroad-intelligence"
    service_token_key_id: str = ""
    service_token_private_key: SecretStr = SecretStr("")
    service_token_lifetime_seconds: int = Field(default=120, ge=60, le=900)

    # The ingest-and-match cron does nothing unless this is true.
    opportunity_matching_enabled: bool = False

    @model_validator(mode="after")
    def _service_auth_keys_parse(self) -> Settings:
        # Raises ServiceAuthSettingsError (not ValueError) so pydantic cannot
        # wrap it with the input attached.
        parse_trusted_issuers(self.service_auth_trusted_issuers)
        return self

    @model_validator(mode="after")
    def _require_own_queue(self) -> Settings:
        if self.arq_queue_name in ("", "arq:queue"):
            raise ValueError("ARQ_QUEUE_NAME must be set, and not to arq's shared default")
        return self

    @model_validator(mode="after")
    def _require_database_url_outside_development(self) -> Settings:
        if self.env != "development" and not self.database_url:
            raise ValueError("DATABASE_URL is required when ENV is not 'development'")
        return self


settings = Settings()
