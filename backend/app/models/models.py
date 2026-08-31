import uuid
import enum
from datetime import datetime
from sqlalchemy import (
    Column, String, Text, DateTime, ForeignKey, Integer, Boolean, Enum as SQLEnum, Index
)
from sqlalchemy.orm import relationship
from app.db.database import Base

def generate_uuid() -> str:
    return str(uuid.uuid4())

class UserRole(str, enum.Enum):
    USER = "USER"
    ADMIN = "ADMIN"

class User(Base):
    __tablename__ = "users"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    email = Column(String(255), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    role = Column(SQLEnum(UserRole), default=UserRole.USER, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    urls = relationship("ShortURL", back_populates="user", cascade="all, delete-orphan")

class ShortURL(Base):
    __tablename__ = "short_urls"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    short_code = Column(String(50), unique=True, index=True, nullable=False)
    original_url = Column(Text, nullable=False)
    custom_alias = Column(String(50), nullable=True)
    is_active = Column(Boolean, default=True, nullable=False, index=True)
    expires_at = Column(DateTime, nullable=True, index=True)
    click_count = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    user = relationship("User", back_populates="urls")
    clicks = relationship("ClickEvent", back_populates="short_url", cascade="all, delete-orphan", order_by="desc(ClickEvent.timestamp)")

class ClickEvent(Base):
    __tablename__ = "click_events"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    short_url_id = Column(String(36), ForeignKey("short_urls.id", ondelete="CASCADE"), nullable=False, index=True)
    timestamp = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    ip_address = Column(String(45), nullable=True)
    referrer = Column(String(255), nullable=True)
    user_agent = Column(Text, nullable=True)
    browser = Column(String(50), nullable=True)
    os = Column(String(50), nullable=True)
    device_type = Column(String(50), nullable=True) # Desktop, Mobile, Tablet, Bot
    country = Column(String(100), nullable=True)

    short_url = relationship("ShortURL", back_populates="clicks")

# Performance indexes
Index("idx_short_urls_user_created", ShortURL.user_id, ShortURL.created_at.desc())
Index("idx_click_events_url_time", ClickEvent.short_url_id, ClickEvent.timestamp.desc())
