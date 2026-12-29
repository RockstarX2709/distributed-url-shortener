from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Sequence,
    String,
    Text,
    text,
)
from sqlalchemy.orm import relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# Monotonic sequence used for collision-free Base62 short code generation
short_code_seq = Sequence("short_code_id_seq", start=1000000, increment=1)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(64), unique=True, index=True, nullable=False)
    email = Column(String(255), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    role = Column(String(20), default="user", nullable=False)  # 'admin' | 'user'
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    urls = relationship("URLMap", back_populates="creator", cascade="all, delete-orphan")
    api_keys = relationship("APIKey", back_populates="user", cascade="all, delete-orphan")
    settings = relationship(
        "UserSettings", back_populates="user", uselist=False, cascade="all, delete-orphan"
    )


class UserSettings(Base):
    __tablename__ = "user_settings"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    default_redirect_type = Column(Integer, default=307, nullable=False)
    default_expiration_minutes = Column(Integer, nullable=True)
    analytics_retention_days = Column(Integer, default=90, nullable=False)
    timezone = Column(String(64), default="UTC", nullable=False)
    email_notifications = Column(Boolean, default=True, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    user = relationship("User", back_populates="settings")


class APIKey(Base):
    __tablename__ = "api_keys"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(100), nullable=False)
    key_prefix = Column(String(24), nullable=False, index=True)
    key_hash = Column(String(64), unique=True, nullable=False)
    scopes = Column(String(255), default="urls:read,urls:write,analytics:read", nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    last_used_at = Column(DateTime(timezone=True), nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=True)

    user = relationship("User", back_populates="api_keys")


class URLMap(Base):
    __tablename__ = "url_mappings"

    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, index=True)
    long_url = Column(Text, nullable=False)
    short_code = Column(String(64), nullable=False, index=True)
    is_custom_alias = Column(Boolean, default=False, nullable=False)
    redirect_type = Column(Integer, default=307, nullable=False)  # 301, 302, 307, 308
    title = Column(String(255), nullable=True)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=True, index=True)
    is_active = Column(Boolean, default=True, nullable=False, index=True)
    click_count = Column(BigInteger().with_variant(Integer, "sqlite"), default=0, nullable=False)
    last_clicked_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
    deleted_at = Column(DateTime(timezone=True), nullable=True, index=True)

    creator = relationship("User", back_populates="urls")
    clicks = relationship("ClickAnalytic", back_populates="url_mapping", cascade="all, delete-orphan")

    __table_args__ = (
        Index(
            "uq_url_mappings_active_short_code",
            "short_code",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
            sqlite_where=text("deleted_at IS NULL"),
        ),
        Index("ix_url_mappings_user_created", "created_by", "created_at"),
        Index("ix_url_mappings_active_expires", "is_active", "expires_at"),
    )


class ClickAnalytic(Base):
    __tablename__ = "click_analytics"

    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, index=True)
    event_id = Column(String(64), unique=True, nullable=False)
    url_map_id = Column(
        BigInteger().with_variant(Integer, "sqlite"),
        ForeignKey("url_mappings.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    clicked_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    visitor_hash = Column(String(64), nullable=False)
    referrer_domain = Column(String(255), nullable=True)
    referrer_raw = Column(String(512), nullable=True)
    device_category = Column(String(32), default="Other", nullable=False)
    browser_category = Column(String(64), default="Other", nullable=False)
    os_category = Column(String(64), default="Other", nullable=False)
    country_code = Column(String(8), nullable=True)

    url_mapping = relationship("URLMap", back_populates="clicks")

    __table_args__ = (
        Index("ix_click_analytics_url_clicked", "url_map_id", "clicked_at"),
        Index("ix_click_analytics_url_visitor", "url_map_id", "visitor_hash"),
    )
