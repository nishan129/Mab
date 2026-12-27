from typing import List
from urllib.parse import urlsplit
from decimal import Decimal
from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    PROJECT_NAME: str = "7E.GAME Enterprise Backend API"
    VERSION: str = "13.5.7"
    API_V1_STR: str = "/api"
    WS_STR: str = "/ws"
    
    # Security & JWT
    SECRET_KEY: SecretStr | None = None
    MONITORING_TOKEN: SecretStr | None = None
    WITHDRAWAL_ENCRYPTION_KEY: SecretStr | None = None
    DATA_ENCRYPTION_KEYS: dict[str, SecretStr] | None = None
    DATA_ENCRYPTION_ACTIVE_KEY_ID: str | None = None
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30
    AUTH_ABSOLUTE_SESSION_DAYS: int = Field(default=30, ge=1, le=365)
    FIREBASE_PROJECT_ID: str | None = Field(default=None, min_length=1, max_length=100)
    STEP_UP_TOKEN_EXPIRE_MINUTES: int = 5
    SMS_OTP_ENABLED: bool = False
    SMS_OTP_PROVIDER_URL: str | None = None
    SMS_OTP_PROVIDER_TOKEN: SecretStr | None = None
    SPIN_WHEEL_ENABLED: bool = False
    FANTASY_FREE_PASS_ENABLED: bool = False
    
    # Database
    DATABASE_URL: SecretStr | None = None
    MIGRATION_DATABASE_URL: SecretStr | None = None
    MIGRATION_MODE: bool = False
    REDIS_URL: SecretStr | None = None
    SENTRY_DSN: SecretStr | None = None
    SENTRY_RELEASE: str | None = None
    AUTH_COOKIE_NAME: str = "sat_access_token"
    REFRESH_COOKIE_NAME: str = "sat_refresh_token"
    AUTH_COOKIE_SECURE: bool = True
    AUTH_COOKIE_SAMESITE: str = "lax"
    PAYMENT_WEBHOOK_SECRET: SecretStr | None = None
    PAYMENT_STUB_ENABLED: bool = False
    LOTTERY_CRON_SECRET: SecretStr | None = None
    LOTTERY_TICK_OWNER: str = "vercel"
    LOTTERY_RENDER_CRON_ENABLED: bool = False
    LOTTERY_TICK_API_URL: str | None = None
    WALLET_RECONCILIATION_OWNER: str = "off"
    MARKET_REPORT_OWNER: str = "off"
    ENABLE_BACKGROUND_CLOCK: bool = False
    OUTBOX_ENABLED: bool = False
    OUTBOX_LOTTERY_SETTLEMENT_ENABLED: bool | None = None
    OUTBOX_CRICKET_SETTLEMENT_ENABLED: bool = False
    OUTBOX_WALLET_STATUS_ENABLED: bool = False
    # API lifespans never run the engine; this setting is for the standalone worker.
    AVIATOR_ENGINE_MODE: str = "worker"
    AVIATOR_WALLET_MODE: str = "main"
    AVIATOR_BETTING_SECONDS: int = Field(default=10, ge=1, le=60)
    AVIATOR_CONNECT_DB_READ_CONCURRENCY: int = Field(default=16, ge=1, le=256)
    AVIATOR_MIN_BET: Decimal = Field(default=Decimal("1.00"), ge=1, le=5000)
    AVIATOR_MAX_BET: Decimal = Field(default=Decimal("5000.00"), ge=1, le=5000)
    MINI_ROULETTE_WAGERING_ENABLED: bool = False
    OUTBOX_MINI_ROULETTE_ENABLED: bool = False
    ROAD_CROSSING_WAGERING_ENABLED: bool = False
    # Arcade mode is the released default. Operators can explicitly pause it.
    ROAD_CROSSING_FREE_PLAY_ENABLED: bool = True
    OUTBOX_ROAD_CROSSING_ENABLED: bool = False
    EPOCH_ENFORCEMENT_ENABLED: bool = False
    IDEMPOTENCY_ENABLED: bool = False
    IDEMPOTENCY_RETENTION_HOURS: int = 24 * 7
    DB_ECHO: bool = False
    TESTING: bool = False
    ENVIRONMENT: str = "staging"
    DB_POOL_SIZE: int = 3
    DB_MAX_OVERFLOW: int = 2
    DB_POOL_TIMEOUT: int = 10
    DB_POOL_RECYCLE: int = 1800
    DB_POOL_PRE_PING: bool = True
    READINESS_REQUIRED_WORKERS: List[str] = Field(
        default_factory=lambda: ["aviator", "aviator_wallet_repair", "cricket", "lottery", "outbox"]
    )
    LOTTERY_WORKER_INTERVAL_SECONDS: float = 1.0
    CRICKET_WORKER_INTERVAL_SECONDS: int = 1800

    @field_validator("AVIATOR_ENGINE_MODE", mode="before")
    @classmethod
    def validate_aviator_engine_mode(cls, value):
        mode = str(value).strip().lower()
        if mode not in {"api", "worker", "off"}:
            raise ValueError(
                f"AVIATOR_ENGINE_MODE={value!r} is invalid; allowed values: api, worker, off"
            )
        return mode

    @field_validator("AVIATOR_WALLET_MODE", mode="before")
    @classmethod
    def validate_aviator_wallet_mode(cls, value):
        mode = str(value).strip().lower()
        if mode not in {"legacy", "main"}:
            raise ValueError(
                f"AVIATOR_WALLET_MODE={value!r} is invalid; allowed values: legacy, main"
            )
        return mode
    
    # CORS
    BACKEND_CORS_ORIGINS: List[str] = [
        "http://localhost:3000",
        "http://localhost:5173",
        "https://mab-beige.vercel.app/"
    ]
    
    # Risk & Regulatory Compliance
    TURNSTILE_SECRET_KEY: str = "0x4AAAAAAABcDeF123456789"
    DEFAULT_COUNTRY_CODE: str = "91"
    MIN_AGE_REQUIREMENT: int = 18
    RESTRICTED_INDIAN_STATES: List[str] = [
        "Sikkim"
    ]
    
    # Content and MD5 cache hashes for client syncing
    HOME_GAME_DATA_MD5: str = "e9a08f5d72c1409f8725b84c8a514d3b"
    BANNER_DATA_MD5: str = "7b2190cd1234ea568910fedcba987654"
    SPORTS_BATTLE_MD5: str = "c389f412ab45de678901bcdef4321098"
    PWA_CASH_REWARD: float = 20.0
    CRICKET_API_KEY: str = Field(
        default="", validation_alias=AliasChoices("CRICKETDATA_API_KEY", "CRICKET_API_KEY")
    )

    # Keep provider usage inside a 100-unit/day plan by default. Raise via env for
    # subscriptions with a larger quota.
    CRICKET_SYNC_INTERVAL_SECONDS: int = 1800
    CRICKET_LIVE_SYNC_INTERVAL_SECONDS: int = Field(15, ge=5)
    CRICKET_MAX_DISCOVERY_PAGES: int = Field(10, ge=1)
    CRICKET_MAX_DETAIL_LOOKUPS: int = Field(5, ge=0)
    CRICKET_DAILY_HIT_LIMIT: int = Field(1000, ge=1)
    CRICKET_QUOTA_RESERVE: int = Field(5, ge=0)
    CRICKET_LOW_QUOTA_MODE: bool = False
    CRICKET_SCORE_POLL_SECONDS: int = Field(45, ge=15, le=50)
    CRICKET_FANTASY_CACHE_SECONDS: int = 7200
    CRICKET_SSE_REDIS_ENABLED: bool = False
    CRICKET_SSE_MAX_CONNECTIONS_PER_PROCESS: int = 1000
    CRICKET_SSE_CLIENT_QUEUE_SIZE: int = 200
    CRICKET_SSE_PUBLISH_QUEUE_SIZE: int = 1000
    API_WEBSOCKET_ROUTES_ENABLED: bool = True
    WS_ALLOWED_ORIGINS: List[str] = []
    WS_MAX_CONNECTIONS_PER_PROCESS: int = 2000
    WS_MAX_CONNECTIONS_PER_USER: int = 5
    WS_OUTBOUND_QUEUE_SIZE: int = 100
    WS_MAX_MESSAGE_BYTES: int = 65536
    WS_IDLE_TIMEOUT_SECONDS: int = 90
    WS_HEARTBEAT_INTERVAL_SECONDS: int = 22
    LIVE_WINS_POLL_SECONDS: float = 2.0
    LIVE_WINS_MAX_STREAMS: int = 100

    # Hybrid cricket exchange limits. Monetary values are parsed as Decimal by consumers.
    EXCHANGE_MIN_STAKE: str = "50.00"
    EXCHANGE_BETTING_ENABLED: bool = False
    QUOTE_TTL_SECONDS: int = Field(8, ge=1)
    PRICE_TOLERANCE: Decimal = Field(Decimal("0.00"), ge=0)
    CRICKET_EXCHANGE_MAX_ODDS: Decimal = Field(Decimal("50.00"), gt=Decimal("1.01"))
    CRICKET_TOSS_ODDS: dict[str, tuple[Decimal, Decimal]] = {}
    CRICKET_MATCH_ODDS: dict[str, tuple[Decimal, Decimal]] = {}
    EXCHANGE_MAX_STAKE: str = "50000.00"
    EXCHANGE_MIN_ODDS: str = "1.01"
    EXCHANGE_MAX_ODDS: str = "1000.000"
    EXCHANGE_TICK_SIZE: str = "0.01"
    EXCHANGE_MAX_LIABILITY_PER_ORDER: str = "100000.00"
    EXCHANGE_MAX_USER_MARKET_EXPOSURE: str = "250000.00"
    EXCHANGE_HOUSE_MARKET_EXPOSURE_CAP: str = "500000.00"
    EXCHANGE_MAX_OPEN_ORDERS_PER_USER: int = 100
    EXCHANGE_COMMISSION_RATE: str = "0"
    EXCHANGE_CANCEL_UNMATCHED_AT_START: bool = True
    EXCHANGE_ORDERS_PER_MINUTE: int = 30
    EXCHANGE_HOUSE_LIQUIDITY_ENABLED: bool = False

    @field_validator("DATABASE_URL", "MIGRATION_DATABASE_URL")
    @classmethod
    def require_postgresql(cls, value: SecretStr | None, info) -> SecretStr | None:
        if value is None:
            return None
        from sqlalchemy.engine import make_url
        try:
            url = make_url(value.get_secret_value().strip())
        except Exception:
            raise ValueError(f"{info.field_name} must be a valid PostgreSQL URL") from None
        if not url.drivername.startswith("postgresql"):
            raise ValueError(f"{info.field_name} must point to PostgreSQL")
        return value

    def require_runtime_database_url(self) -> str:
        if self.DATABASE_URL is None:
            raise RuntimeError("DATABASE_URL is required by runtime services")
        return self.DATABASE_URL.get_secret_value()

    def require_migration_database_url(self) -> str:
        if self.MIGRATION_DATABASE_URL is None:
            raise RuntimeError("MIGRATION_DATABASE_URL is required for Alembic; runtime DATABASE_URL is never used")
        return self.MIGRATION_DATABASE_URL.get_secret_value()

    @field_validator("ENVIRONMENT", mode="before")
    @classmethod
    def normalize_environment(cls, value: str) -> str:
        environment = str(value).strip().lower()
        aliases = {"dev": "development", "prod": "production", "test": "testing"}
        environment = aliases.get(environment, environment)
        if environment not in {"development", "testing", "staging", "production"}:
            raise ValueError("ENVIRONMENT must be development, testing, staging, or production")
        return environment

    @field_validator("LOTTERY_TICK_OWNER")
    @classmethod
    def validate_lottery_tick_owner(cls, value: str) -> str:
        owner = str(value).strip().lower()
        if owner not in {"off", "vercel", "render", "worker"}:
            raise ValueError("LOTTERY_TICK_OWNER must be off, vercel, render, or worker")
        return owner

    @field_validator("BACKEND_CORS_ORIGINS")
    @classmethod
    def normalize_origins(cls, values: List[str]) -> List[str]:
        return cls._normalize_exact_origins(values, "BACKEND_CORS_ORIGINS")

    @field_validator("WS_ALLOWED_ORIGINS")
    @classmethod
    def normalize_ws_origins(cls, values: List[str]) -> List[str]:
        return cls._normalize_exact_origins(values, "WS_ALLOWED_ORIGINS")

    @staticmethod
    def _normalize_exact_origins(values: List[str], name: str) -> List[str]:
        origins = [value.strip().rstrip("/") for value in values if value and value.strip()]
        for origin in origins:
            parsed = urlsplit(origin)
            if (parsed.scheme not in {"http", "https"} or not parsed.hostname
                    or parsed.username or parsed.password or parsed.path or parsed.query
                    or parsed.fragment or "*" in origin):
                raise ValueError(f"{name} must contain only exact HTTP(S) origins")
        return origins

    @field_validator("AUTH_COOKIE_SAMESITE", mode="before")
    @classmethod
    def normalize_cookie_samesite(cls, value: str) -> str:
        normalized = str(value).strip().lower()
        if normalized not in {"lax", "strict", "none"}:
            raise ValueError("AUTH_COOKIE_SAMESITE must be lax, strict, or none")
        return normalized

    @model_validator(mode="after")
    def validate_production_settings(self):
        if self.MIGRATION_MODE:
            if self.ENVIRONMENT == "production":
                if self.DATABASE_URL is not None:
                    raise ValueError("Migration jobs must not receive runtime DATABASE_URL")
                self._validate_production_postgresql_url(self.MIGRATION_DATABASE_URL, "MIGRATION_DATABASE_URL")
            return self

        if self.DATABASE_URL is None:
            raise ValueError("DATABASE_URL is required by runtime services")
        if self.SECRET_KEY is None:
            raise ValueError("SECRET_KEY is required by runtime services")
        if self.MIGRATION_DATABASE_URL is not None and self.ENVIRONMENT == "production":
            raise ValueError("MIGRATION_DATABASE_URL is reserved for the separate migration job")

        if self.AVIATOR_MAX_BET < self.AVIATOR_MIN_BET:
            raise ValueError("AVIATOR_MAX_BET must be greater than or equal to AVIATOR_MIN_BET")
        if self.LIVE_WINS_MAX_STREAMS < 1 or self.LIVE_WINS_POLL_SECONDS <= 0:
            raise ValueError("Live-wins stream cap and poll interval must be positive")
        if self.WS_ALLOWED_ORIGINS:
            if set(self.WS_ALLOWED_ORIGINS) != set(self.BACKEND_CORS_ORIGINS):
                raise ValueError("WS_ALLOWED_ORIGINS must match BACKEND_CORS_ORIGINS")
        else:
            self.WS_ALLOWED_ORIGINS = list(self.BACKEND_CORS_ORIGINS)
        if self.DATA_ENCRYPTION_KEYS:
            if not self.DATA_ENCRYPTION_ACTIVE_KEY_ID or self.DATA_ENCRYPTION_ACTIVE_KEY_ID not in self.DATA_ENCRYPTION_KEYS:
                raise ValueError("DATA_ENCRYPTION_ACTIVE_KEY_ID must name a key in DATA_ENCRYPTION_KEYS")
            for key_id, key in self.DATA_ENCRYPTION_KEYS.items():
                if not key_id or ":" in key_id or len(key_id) > 64 or not key_id.isascii():
                    raise ValueError("DATA_ENCRYPTION_KEYS IDs must be 1-64 ASCII characters without ':'")
                if len(key.get_secret_value().encode("utf-8")) < 32:
                    raise ValueError(f"DATA_ENCRYPTION_KEYS[{key_id!r}] must contain at least 32 bytes")
        elif self.DATA_ENCRYPTION_ACTIVE_KEY_ID:
            raise ValueError("DATA_ENCRYPTION_ACTIVE_KEY_ID requires DATA_ENCRYPTION_KEYS")
        if self.ENVIRONMENT != "production":
            return self

        if not self.DATA_ENCRYPTION_KEYS:
            raise ValueError("DATA_ENCRYPTION_KEYS must contain a dedicated production data-encryption keyring")
        encryption_values = {key.get_secret_value() for key in self.DATA_ENCRYPTION_KEYS.values()}
        if self.SECRET_KEY.get_secret_value() in encryption_values:
            raise ValueError("Data-encryption keys must be separate from the signing key")
        if (self.WITHDRAWAL_ENCRYPTION_KEY and
                self.WITHDRAWAL_ENCRYPTION_KEY.get_secret_value() in encryption_values):
            raise ValueError("Data-encryption keys must be separate from the legacy payout key")

        secret_key = self.SECRET_KEY.get_secret_value().strip()
        insecure_secrets = {"secret", "changeme", "change-me", "password", "replace_with_a_random_secret_key"}
        if len(secret_key) < 32 or secret_key.lower() in insecure_secrets:
            raise ValueError("SECRET_KEY must be a strong, non-default secret in production")
        turnstile_secret = self.TURNSTILE_SECRET_KEY.strip()
        if turnstile_secret in {
            "",
            "0x4AAAAAAABcDeF123456789",
            "0x4AAAAAAAbcDeF123456789",
            "1x0000000000000000000000000000000AA",
        }:
            raise ValueError("TURNSTILE_SECRET_KEY must be explicitly configured in production")

        self._validate_production_postgresql_url(self.DATABASE_URL, "DATABASE_URL")
        if self.DB_ECHO:
            raise ValueError("DB_ECHO must be false in production")

        if not self.REDIS_URL:
            raise ValueError("REDIS_URL is required in production")
        from urllib.parse import parse_qs
        redis_url = urlsplit(self.REDIS_URL.get_secret_value())
        if redis_url.scheme != "rediss" or not redis_url.hostname:
            raise ValueError("REDIS_URL must use rediss in production")
        redis_options = parse_qs(redis_url.query, keep_blank_values=True)
        if (redis_options.get("ssl_cert_reqs", ["required"]) != ["required"]
                or redis_options.get("ssl_check_hostname", ["true"]) != ["true"]):
            raise ValueError("REDIS_URL must verify the certificate and hostname in production")
        if redis_url.hostname.lower() in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError("REDIS_URL must use a non-local Redis host in production")

        if not self.BACKEND_CORS_ORIGINS:
            raise ValueError("BACKEND_CORS_ORIGINS must contain at least one HTTPS origin in production")
        for origin in self.BACKEND_CORS_ORIGINS:
            parsed = urlsplit(origin)
            if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
                    or parsed.path or parsed.query or parsed.fragment or "*" in origin
                    or parsed.hostname.lower() in {"localhost", "127.0.0.1", "::1"}):
                raise ValueError("BACKEND_CORS_ORIGINS must contain only valid HTTPS origins in production")

        if not self.AUTH_COOKIE_SECURE:
            raise ValueError("AUTH_COOKIE_SECURE must be true in production")
        if self.PAYMENT_STUB_ENABLED:
            raise ValueError("PAYMENT_STUB_ENABLED must be false in production")
        return self

    @staticmethod
    def _validate_production_postgresql_url(value: SecretStr | None, name: str) -> None:
        if value is None:
            raise ValueError(f"{name} is required in production")
        from sqlalchemy.engine import make_url
        database = make_url(value.get_secret_value().strip())
        if not database.host or database.host.lower() in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError(f"{name} must use a non-local PostgreSQL host in production")
        if database.query.get("sslmode") not in ("require", "verify-ca", "verify-full"):
            raise ValueError(f"{name} must require PostgreSQL TLS in production")
        if database.query.get("gssencmode") != "disable":
            raise ValueError(f"{name} must set gssencmode=disable to enforce TLS in production")
    
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        hide_input_in_errors=True,
        extra="allow"
    )


settings = Settings()
