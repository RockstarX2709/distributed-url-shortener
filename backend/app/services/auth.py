"""Authentication, password hashing, JWT tokens, API keys, and RBAC dependencies."""

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Tuple

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request, Security, status
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app import models
from app.config import get_settings
from app.database import get_db

bearer_scheme = HTTPBearer(auto_error=False)
api_key_header_scheme = APIKeyHeader(name="X-API-Key", auto_error=False)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            hashed_password.encode("utf-8"),
        )
    except Exception:
        return False


def get_password_hash(password: str) -> str:
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> Tuple[str, int]:
    settings = get_settings()
    to_encode = data.copy()
    ttl = expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    expire = datetime.now(timezone.utc) + ttl
    to_encode.update({"exp": expire, "iat": datetime.now(timezone.utc)})
    token = jwt.encode(to_encode, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)
    return token, int(ttl.total_seconds())


def hash_api_key(raw_key: str) -> str:
    settings = get_settings()
    return hmac.new(
        settings.API_KEY_PEPPER.encode("utf-8"),
        raw_key.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def generate_api_key() -> Tuple[str, str, str]:
    """Generate (raw_key, key_prefix, key_hash)."""
    settings = get_settings()
    env_tag = "live" if settings.APP_ENV == "production" else "dev"
    secret_part = secrets.token_urlsafe(32)
    raw_key = f"dus_{env_tag}_{secret_part}"
    prefix = raw_key[:16]
    return raw_key, prefix, hash_api_key(raw_key)


def _authenticate_api_key(raw_key: str, db: Session) -> Optional[models.User]:
    prefix = raw_key[:16]
    candidate_hash = hash_api_key(raw_key)
    keys = (
        db.query(models.APIKey)
        .filter(
            models.APIKey.key_prefix == prefix,
            models.APIKey.is_active.is_(True),
            models.APIKey.revoked_at.is_(None),
        )
        .all()
    )
    now = datetime.now(timezone.utc)
    for key_rec in keys:
        if hmac.compare_digest(key_rec.key_hash, candidate_hash):
            if key_rec.expires_at:
                exp = key_rec.expires_at
                if exp.tzinfo is None:
                    exp = exp.replace(tzinfo=timezone.utc)
                if exp <= now:
                    return None
            user = (
                db.query(models.User)
                .filter(models.User.id == key_rec.user_id, models.User.is_active.is_(True))
                .first()
            )
            if user is None:
                return None
            key_rec.last_used_at = now
            db.commit()
            return user
    return None


async def get_current_user(
    request: Request,
    bearer: Optional[HTTPAuthorizationCredentials] = Security(bearer_scheme),
    x_api_key: Optional[str] = Security(api_key_header_scheme),
    db: Session = Depends(get_db),
) -> models.User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    # 1. Explicit X-API-Key header
    if x_api_key:
        user = _authenticate_api_key(x_api_key.strip(), db)
        if user is not None:
            request.state.user_id = user.id
            return user
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid, expired, or revoked API key",
        )

    # 2. Authorization: Bearer <jwt or api_key>
    if bearer and bearer.credentials:
        token = bearer.credentials.strip()
        if token.startswith("dus_"):
            user = _authenticate_api_key(token, db)
            if user is not None:
                request.state.user_id = user.id
                return user
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid, expired, or revoked API key",
            )

        settings = get_settings()
        try:
            payload = jwt.decode(
                token,
                settings.JWT_SECRET,
                algorithms=[settings.JWT_ALGORITHM],
            )
            username: Optional[str] = payload.get("sub")
            if username is None:
                raise credentials_exception
        except jwt.PyJWTError:
            raise credentials_exception

        user = (
            db.query(models.User)
            .filter(models.User.username == username, models.User.is_active.is_(True))
            .first()
        )
        if user is None:
            raise credentials_exception
        request.state.user_id = user.id
        return user

    raise credentials_exception


class RoleChecker:
    def __init__(self, allowed_roles: List[str]):
        self.allowed_roles = allowed_roles

    def __call__(self, user: models.User = Depends(get_current_user)) -> models.User:
        if user.role not in self.allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Operation not permitted for your security role",
            )
        return user
