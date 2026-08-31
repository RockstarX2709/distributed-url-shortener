from pydantic import BaseModel, EmailStr, Field, HttpUrl, field_validator
from typing import Optional, List, Dict, Any
from datetime import datetime
from app.models.models import UserRole

# ================================
# Auth Schemas
# ================================
class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=6, description="Password at least 6 characters")
    role: Optional[UserRole] = UserRole.USER

class UserLogin(BaseModel):
    email: EmailStr
    password: str

class UserResponse(BaseModel):
    id: str
    email: EmailStr
    role: UserRole
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True

class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse

# ================================
# URL Schemas
# ================================
class URLCreate(BaseModel):
    url: str = Field(..., description="Target long destination URL")
    custom_alias: Optional[str] = Field(None, min_length=3, max_length=50, pattern=r"^[a-zA-Z0-9_-]+$")
    expires_at: Optional[datetime] = None

    @field_validator("url")
    @classmethod
    def validate_url(cls, v: str) -> str:
        v = v.strip()
        if not (v.startswith("http://") or v.startswith("https://")):
            v = "https://" + v
        return v

class URLUpdate(BaseModel):
    is_active: Optional[bool] = None
    expires_at: Optional[datetime] = None
    original_url: Optional[str] = None

class URLResponse(BaseModel):
    id: str
    short_code: str
    short_url: str
    original_url: str
    custom_alias: Optional[str] = None
    is_active: bool
    expires_at: Optional[datetime] = None
    click_count: int
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True

# ================================
# Analytics Schemas
# ================================
class ClickEventItem(BaseModel):
    id: str
    timestamp: datetime
    ip_address: Optional[str] = None
    referrer: Optional[str] = None
    browser: Optional[str] = None
    os: Optional[str] = None
    device_type: Optional[str] = None
    country: Optional[str] = None

    class Config:
        from_attributes = True

class TimeseriesPoint(BaseModel):
    date: str
    clicks: int

class BreakdownItem(BaseModel):
    name: str
    count: int
    percentage: float

class URLAnalyticsResponse(BaseModel):
    short_code: str
    original_url: str
    total_clicks: int
    is_active: bool
    created_at: datetime
    expires_at: Optional[datetime] = None
    timeseries: List[TimeseriesPoint]
    devices: List[BreakdownItem]
    browsers: List[BreakdownItem]
    operating_systems: List[BreakdownItem]
    top_referrers: List[BreakdownItem]
    recent_clicks: List[ClickEventItem]

# ================================
# Admin Schemas
# ================================
class AdminStatsResponse(BaseModel):
    total_users: int
    total_urls: int
    active_urls: int
    total_clicks: int
    redis_cache_status: str
