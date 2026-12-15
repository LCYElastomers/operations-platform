from functools import lru_cache
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

# Exact database name used by production. Development and test settings must
# never point here; use operations_platform_dev / operations_platform_test.
PRODUCTION_SHAPED_DATABASE_NAME = "operations_platform"

# Identifiers that appear in logs (connector IDs, source systems, batch IDs)
# are restricted to characters that cannot break log lines.
SAFE_NAME_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:\-]{0,99}$"
MAX_SECRETS_PER_CONNECTOR = 5

SecretDigest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
SafeName = Annotated[str, Field(pattern=SAFE_NAME_PATTERN)]


class ConnectorCredentials(BaseModel):
    """Verification data for one machine connector. Holds digests, never secrets.

    Several digests may be active at once so a secret can be rotated without
    downtime: add the new digest, switch the connector, remove the old one.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    secret_sha256: Annotated[
        list[SecretDigest], Field(min_length=1, max_length=MAX_SECRETS_PER_CONNECTOR)
    ]
    source_systems: Annotated[list[SafeName], Field(min_length=1)]


class Settings(BaseSettings):
    # Validation errors must not echo raw values such as DATABASE_URL credentials.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    app_name: str = "operations-platform-api"
    app_version: str = "0.1.0"
    environment: Literal["development", "test", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # SQLAlchemy URL for the host-managed PostgreSQL instance, e.g.
    # postgresql+psycopg://user:password@host.docker.internal:5432/operations
    # Kept as SecretStr so it is never rendered in logs or reprs.
    database_url: SecretStr | None = None

    # Read-only OperatorHub (operator_exam) connector URL. Must use a
    # SELECT-only role on Sop / SopPlantArea / PlantArea — never the writable
    # operator_exam_app application account. Refused if unset when OH import runs.
    operatorhub_database_url: SecretStr | None = None

    # Where the moisture API reads from. "fixture" serves the labeled
    # development fixture (refused in production); "database" reads current
    # versions from quality.finishing_measurements.
    moisture_data_source: Literal["fixture", "database"] = "fixture"

    # A Corrective Action Report not closed whose due date is within this many
    # days (today included) is "due soon".
    car_due_soon_days: Annotated[int, Field(ge=0, le=365)] = 14

    # Machine ingestion endpoints:
    #   disabled                     every request is refused (default)
    #   connector                    connector ID + secret, verified against
    #                                INGESTION_CONNECTORS
    #   development-unauthenticated  no credentials; refused in production
    ingestion_auth_mode: Literal["disabled", "connector", "development-unauthenticated"] = (
        "disabled"
    )
    # JSON object: connector ID -> {"secret_sha256": [...], "source_systems": [...]}
    ingestion_connectors: dict[SafeName, ConnectorCredentials] = {}

    # Interactive sign-in. Users, roles and permissions live in the database
    # (core.users, core.roles...), never in settings. A session ends after this
    # long without a request, and in any case this long after sign-in.
    session_idle_minutes: Annotated[int, Field(ge=5, le=24 * 60)] = 8 * 60
    session_absolute_hours: Annotated[int, Field(ge=1, le=7 * 24)] = 16
    # Send the session cookie over HTTPS only. Required in production; may be
    # turned off for local development over plain http://localhost.
    session_cookie_secure: bool = True
    # How long a password setup or reset link stays valid.
    password_link_hours: Annotated[int, Field(ge=1, le=7 * 24)] = 72
    # Failed sign-ins before an account is locked, and for how long.
    login_max_failures: Annotated[int, Field(ge=3, le=20)] = 5
    login_lock_minutes: Annotated[int, Field(ge=1, le=24 * 60)] = 15

    # Outgoing email (Process Safety Management notifications). Off unless
    # SMTP_HOST and SMTP_FROM are set; notifications then stay queued and the
    # application says so. The password is a secret and never logged.
    smtp_host: str | None = None
    smtp_port: Annotated[int, Field(ge=1, le=65535)] = 587
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_from: Annotated[str, Field(max_length=254)] | None = None
    # "starttls" upgrades a plain connection (port 587); "tls" connects over TLS
    # (port 465); "none" only for a trusted relay on the local network.
    smtp_security: Literal["starttls", "tls", "none"] = "starttls"
    smtp_timeout_seconds: Annotated[int, Field(ge=1, le=120)] = 20
    # The address users open the application at, for links in emails.
    app_public_url: Annotated[str, Field(max_length=300)] | None = None

    # Shared Notifications / Email Management (Resend). Default is disabled:
    # events and outbox rows may still be written; the provider is never called
    # until EMAIL_ENABLED and a valid EMAIL_DELIVERY_MODE allow it. The API key
    # is a secret and is never logged, returned by an API, or stored in PostgreSQL.
    resend_api_key: SecretStr | None = None
    email_provider: Literal["none", "resend"] = "none"
    email_enabled: bool = False
    # Invalid or missing values are treated as disabled (never silently "live").
    email_delivery_mode: Literal["disabled", "redirect", "live"] = "disabled"
    email_redirect_to: Annotated[str, Field(max_length=254)] | None = None
    email_from_name: Annotated[str, Field(max_length=200)] | None = None
    email_from_address: Annotated[str, Field(max_length=254)] | None = None
    email_reply_to: Annotated[str, Field(max_length=254)] | None = None
    # Worker: abandon a claimed outbox row after this many seconds.
    email_outbox_lock_seconds: Annotated[int, Field(ge=30, le=3600)] = 300
    email_outbox_max_attempts: Annotated[int, Field(ge=1, le=20)] = 5

    # Document Control packet evidence (SOP uploads). Absolute or relative path
    # to a directory the API can write. Binaries are never stored in PostgreSQL.
    # Empty / unset refuses uploads until configured.
    documents_evidence_dir: Annotated[str, Field(max_length=500)] | None = None
    documents_sop_upload_max_bytes: Annotated[int, Field(ge=1024, le=50_000_000)] = 20_000_000
    documents_docx_convert_timeout_seconds: Annotated[int, Field(ge=5, le=300)] = 60

    @field_validator(
        "smtp_host",
        "smtp_username",
        "smtp_from",
        "app_public_url",
        "email_redirect_to",
        "email_from_name",
        "email_from_address",
        "email_reply_to",
        "documents_evidence_dir",
        mode="before",
    )
    @classmethod
    def _blank_is_unset(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value.strip() if isinstance(value, str) else value

    @field_validator("smtp_password", "resend_api_key", mode="before")
    @classmethod
    def _blank_password_is_unset(cls, value: object) -> object:
        if isinstance(value, str) and not value:
            return None
        return value

    @field_validator("email_delivery_mode", mode="before")
    @classmethod
    def _invalid_delivery_mode_is_disabled(cls, value: object) -> object:
        if value is None or (isinstance(value, str) and not value.strip()):
            return "disabled"
        if isinstance(value, str) and value.strip().lower() not in (
            "disabled",
            "redirect",
            "live",
        ):
            return "disabled"
        return value.strip().lower() if isinstance(value, str) else value

    @property
    def mail_enabled(self) -> bool:
        return self.smtp_host is not None and self.smtp_from is not None

    @property
    def resend_configured(self) -> bool:
        return self.resend_api_key is not None and bool(
            self.resend_api_key.get_secret_value().strip()
        )

    @property
    def email_live_ready(self) -> bool:
        """True when live delivery has every required non-secret and secret setting."""
        return (
            self.email_enabled
            and self.email_delivery_mode == "live"
            and self.email_provider == "resend"
            and self.resend_configured
            and self.email_from_address is not None
        )

    @property
    def email_redirect_ready(self) -> bool:
        return (
            self.email_enabled
            and self.email_delivery_mode == "redirect"
            and self.email_provider == "resend"
            and self.resend_configured
            and self.email_from_address is not None
            and self.email_redirect_to is not None
        )

    @field_validator("database_url", "operatorhub_database_url", mode="before")
    @classmethod
    def _blank_database_url_is_unset(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("ingestion_connectors", mode="before")
    @classmethod
    def _blank_connectors_are_empty(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return {}
        return value

    @model_validator(mode="after")
    def _session_cookie_is_safe(self) -> Self:
        if not self.session_cookie_secure and self.environment == "production":
            raise ValueError("SESSION_COOKIE_SECURE=false is not allowed in production")
        if self.session_idle_minutes > self.session_absolute_hours * 60:
            raise ValueError("SESSION_IDLE_MINUTES cannot exceed SESSION_ABSOLUTE_HOURS")
        return self

    @model_validator(mode="after")
    def _development_database_is_isolated(self) -> Self:
        """Refuse the production-shaped database name outside production."""
        if self.environment == "production" or self.database_url is None:
            return self
        database_name = make_url(self.database_url.get_secret_value()).database
        if database_name == PRODUCTION_SHAPED_DATABASE_NAME:
            raise ValueError(
                "DATABASE_URL must not target operations_platform when "
                f"ENVIRONMENT={self.environment}; use operations_platform_dev"
            )
        return self

    @model_validator(mode="after")
    def _operatorhub_database_is_source_only(self) -> Self:
        """OperatorHub URL must target operator_exam, never Operations Platform DBs."""
        if self.operatorhub_database_url is None:
            return self
        parsed = make_url(self.operatorhub_database_url.get_secret_value())
        if parsed.database != "operator_exam":
            raise ValueError(
                "OPERATORHUB_DATABASE_URL must target database operator_exam "
                f"(got {parsed.database!r})"
            )
        if parsed.database in {PRODUCTION_SHAPED_DATABASE_NAME, "operations_platform_dev"}:
            raise ValueError("OPERATORHUB_DATABASE_URL must not target Operations Platform")
        username = (parsed.username or "").casefold()
        if username == "operator_exam_app":
            raise ValueError(
                "OPERATORHUB_DATABASE_URL must not use writable account operator_exam_app; "
                "use operations_platform_oh_readonly"
            )
        if username != "operations_platform_oh_readonly":
            raise ValueError(
                "OPERATORHUB_DATABASE_URL must use role operations_platform_oh_readonly "
                f"(got {parsed.username!r})"
            )
        return self

    @model_validator(mode="after")
    def _moisture_source_is_safe(self) -> Self:
        if self.moisture_data_source == "fixture" and self.environment == "production":
            raise ValueError(
                "MOISTURE_DATA_SOURCE=fixture is not allowed in production; use database"
            )
        if self.moisture_data_source == "database" and self.database_url is None:
            raise ValueError("MOISTURE_DATA_SOURCE=database requires DATABASE_URL")
        return self

    @model_validator(mode="after")
    def _ingestion_mode_is_safe(self) -> Self:
        digests = [d for c in self.ingestion_connectors.values() for d in c.secret_sha256]
        if len(digests) != len(set(digests)):
            raise ValueError("INGESTION_CONNECTORS must not reuse a secret digest")
        if self.ingestion_auth_mode == "disabled":
            return self
        if self.ingestion_auth_mode == "development-unauthenticated":
            if self.environment == "production":
                raise ValueError(
                    "INGESTION_AUTH_MODE=development-unauthenticated is not allowed in production"
                )
        elif not self.ingestion_connectors:
            raise ValueError("INGESTION_AUTH_MODE=connector requires INGESTION_CONNECTORS")
        if self.database_url is None:
            raise ValueError("Enabling ingestion requires DATABASE_URL")
        return self

    @property
    def docs_enabled(self) -> bool:
        return self.environment != "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
