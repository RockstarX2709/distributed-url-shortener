import os
from typing import Optional
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    PROJECT_NAME: str = "Distributed URL Shortener"
    API_V1_STR: str = "/api/v1"
    
    # Server & Host
    BASE_URL: str = os.getenv("BASE_URL", "http://localhost:8000")
    
    # Security
    JWT_SECRET: str = os.getenv("JWT_SECRET", "super-secret-jwt-key-distributed-url-shortener-2026")
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7  # 7 days
    
    # Database
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL", 
        "sqlite+aiosqlite:///./shortener.db"
    )
    
    # Redis Cache & Rate Limiting
    REDIS_URL: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    REDIS_ENABLED: bool = os.getenv("REDIS_ENABLED", "true").lower() in ("true", "1", "yes")
    DEFAULT_CACHE_TTL_SECONDS: int = 86400  # 24 hours
    
    # Rate Limiting
    RATE_LIMIT_PER_MINUTE: int = int(os.getenv("RATE_LIMIT_PER_MINUTE", "120"))
    
    # URL Generator
    SHORT_CODE_LENGTH: int = 7
    RESERVED_ALIASES: list[str] = [
        "api", "docs", "redoc", "openapi.json", "health", 
        "admin", "login", "register", "static", "favicon.ico"
    ]

    class Config:
        case_sensitive = True
        env_file = ".env"

settings = Settings()
