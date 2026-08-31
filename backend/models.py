import datetime
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, Boolean
from sqlalchemy.orm import relationship
from database import Base

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True, nullable=False)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    role = Column(String, default="user") # 'admin', 'user'
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    urls = relationship("URLMap", back_populates="creator", cascade="all, delete-orphan")

class URLMap(Base):
    __tablename__ = "url_mappings"

    id = Column(Integer, primary_key=True, index=True)
    long_url = Column(Text, nullable=False)
    short_code = Column(String, unique=True, index=True, nullable=False) # 6-char slug or custom alias
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    expires_at = Column(DateTime, nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    creator = relationship("User", back_populates="urls")
    clicks = relationship("ClickAnalytic", back_populates="url_mapping", cascade="all, delete-orphan")

class ClickAnalytic(Base):
    __tablename__ = "click_analytics"

    id = Column(Integer, primary_key=True, index=True)
    url_map_id = Column(Integer, ForeignKey("url_mappings.id"), nullable=False)
    clicked_at = Column(DateTime, default=datetime.datetime.utcnow)
    ip_address = Column(String, nullable=True)
    user_agent = Column(String, nullable=True)
    referrer = Column(String, nullable=True)

    url_mapping = relationship("URLMap", back_populates="clicks")
