from functools import lru_cache
from typing import List

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "Distributed URL Shortener"
    APP_VERSION: str = "2.0.0"
    APP_ENV: str = "development"  # development | test | production
    DEBUG: bool = False
    BASE_URL: str = "http://localhost:8000"

    # PostgreSQL
    DATABASE_URL: str = (
        "postgresql://postgres:postgres_secure_password_123!@localhost:5432/url_shortener"
    )
    DB_POOL_SIZE: int = 20
    DB_MAX_OVERFLOW: int = 30
    DB_POOL_TIMEOUT: int = 10
    DB_POOL_RECYCLE: int = 1800

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"
    REDIS_SOCKET_TIMEOUT: float = 0.5
    REDIS_CONNECT_TIMEOUT: float = 0.5
    REDIS_CACHE_TTL_SECONDS: int = 3600
    REDIS_NEGATIVE_TTL_SECONDS: int = 15
    REDIS_CIRCUIT_BREAKER_SECONDS: float = 5.0
    REDIS_LOCK_TTL_SECONDS: int = 2

    # Security & Auth
    JWT_SECRET: str = "dev_only_jwt_secret_key_change_in_production_32bytes!"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440
    API_KEY_PEPPER: str = "dev_only_api_key_pepper_change_in_production!"
    ANALYTICS_SALT: str = "dev_only_analytics_privacy_salt_change_in_prod!"
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"

    # URL Validation & Short Code Generation
    ALLOW_PRIVATE_NETWORK_URLS: bool = False
    BLOCKED_DOMAINS: str = ""
    MAX_URL_LENGTH: int = 4096
    DEFAULT_REDIRECT_TYPE: int = 307
    SHORT_CODE_MIN_LENGTH: int = 6

    # Rate Limiting
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_AUTH_PER_MIN: int = 30
    RATE_LIMIT_WRITE_PER_MIN: int = 120
    RATE_LIMIT_READ_PER_MIN: int = 300
    RATE_LIMIT_REDIRECT_PER_MIN: int = 1200

    # Analytics Streams & Privacy
    ANALYTICS_STREAM_KEY: str = "analytics:clicks"
    ANALYTICS_DLQ_KEY: str = "analytics:clicks:dlq"
    ANALYTICS_CONSUMER_GROUP: str = "analytics_workers"
    ANALYTICS_STREAM_MAXLEN: int = 100000
    ANALYTICS_RETENTION_DAYS: int = 90
    ANALYTICS_MAX_RETRIES: int = 3
    TRUST_PROXY_HEADERS: bool = False
    GEOIP_HEADER: str = ""
    EMBEDDED_WORKER: bool = False

    # Startup Admin Seed
    ADMIN_SEED_ENABLED: bool = True
    ADMIN_USERNAME: str = "admin"
    ADMIN_EMAIL: str = "admin@shortener.com"
    ADMIN_PASSWORD: str = "admin_secure_pass"

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def blocked_domains_set(self) -> set[str]:
        return {d.strip().lower() for d in self.BLOCKED_DOMAINS.split(",") if d.strip()}

    @model_validator(mode="after")
    def validate_production_secrets(self) -> "Settings":
        if self.APP_ENV == "production":
            if "dev_only" in self.JWT_SECRET or len(self.JWT_SECRET) < 32:
                raise ValueError(
                    "Production requires a strong JWT_SECRET (>= 32 chars, not dev default)"
                )
            if "dev_only" in self.API_KEY_PEPPER or len(self.API_KEY_PEPPER) < 16:
                raise ValueError("Production requires a custom API_KEY_PEPPER")
            if "dev_only" in self.ANALYTICS_SALT or len(self.ANALYTICS_SALT) < 16:
                raise ValueError("Production requires a custom ANALYTICS_SALT")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
