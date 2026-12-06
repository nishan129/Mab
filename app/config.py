from typing import List
from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    PROJECT_NAME: str = "7E.GAME Enterprise Backend API"
    VERSION: str = "13.5.7"
    API_V1_STR: str = "/api"
    WS_STR: str = "/ws"
    
    # Security & JWT
    SECRET_KEY: SecretStr
    WITHDRAWAL_ENCRYPTION_KEY: SecretStr | None = None
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30
    STEP_UP_TOKEN_EXPIRE_MINUTES: int = 5
    
    # Database
    DATABASE_URL: SecretStr
    REDIS_URL: SecretStr | None = None
    AUTH_COOKIE_NAME: str = "sat_access_token"
    REFRESH_COOKIE_NAME: str = "sat_refresh_token"
    AUTH_COOKIE_SECURE: bool = True
    PAYMENT_WEBHOOK_SECRET: SecretStr | None = None
    PAYMENT_STUB_ENABLED: bool = False
    LOTTERY_CRON_SECRET: SecretStr | None = None
    ENABLE_BACKGROUND_CLOCK: bool = False
    DB_ECHO: bool = False
    TESTING: bool = False
    ENVIRONMENT: str = "development"
    DB_POOL_SIZE: int = 3
    DB_MAX_OVERFLOW: int = 2
    DB_POOL_TIMEOUT: int = 10
    DB_POOL_RECYCLE: int = 1800
    DB_POOL_PRE_PING: bool = True
    LOTTERY_WORKER_INTERVAL_SECONDS: float = 1.0
    CRICKET_WORKER_INTERVAL_SECONDS: int = 1800
    
    # CORS
    BACKEND_CORS_ORIGINS: List[str] = [
        "http://localhost:3000",
        "http://localhost:5173",
        "http://localhost:8000",
        "https://mab-sigma.vercel.app",
        "https://mab-47ftpmloy-nishant-borkars-projects.vercel.app",
        "https://mab-7lc3.vercel.app",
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
    CRICKET_API_KEY: str = ""
    # Keep provider usage inside a 100-unit/day plan by default. Raise via env for
    # subscriptions with a larger quota.
    CRICKET_SYNC_INTERVAL_SECONDS: int = 1800
    CRICKET_FANTASY_CACHE_SECONDS: int = 7200

    # Hybrid cricket exchange limits. Monetary values are parsed as Decimal by consumers.
    EXCHANGE_MIN_STAKE: str = "50.00"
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

    @field_validator("DATABASE_URL")
    @classmethod
    def require_postgresql(cls, value: SecretStr) -> SecretStr:
        url = value.get_secret_value().strip().lower()
        if not url.startswith(("postgres://", "postgresql://", "postgresql+psycopg://", "postgresql+psycopg2://","postgresql","postgresql+asyncpg://")):
            raise ValueError("DATABASE_URL must point to PostgreSQL")
        return value
    
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="allow"
    )


settings = Settings()
