from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


# --- Auth & User Schemas ---
class UserCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)


class UserLogin(BaseModel):
    username: str = Field(..., min_length=1, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    email: EmailStr
    role: str
    is_active: bool
    created_at: datetime


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut


# --- User Settings Schemas ---
class UserSettingsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    default_redirect_type: int
    default_expiration_minutes: Optional[int] = None
    analytics_retention_days: int
    timezone: str
    email_notifications: bool
    updated_at: datetime


class UserSettingsUpdate(BaseModel):
    default_redirect_type: Optional[Literal[301, 302, 307, 308]] = None
    default_expiration_minutes: Optional[int] = Field(default=None, ge=1, le=5256000)
    analytics_retention_days: Optional[int] = Field(default=None, ge=7, le=3650)
    timezone: Optional[str] = Field(default=None, min_length=1, max_length=64)
    email_notifications: Optional[bool] = None


# --- API Key Schemas ---
class APIKeyCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    expires_in_days: Optional[int] = Field(default=None, ge=1, le=3650)
    scopes: List[str] = Field(default_factory=lambda: ["urls:read", "urls:write", "analytics:read"])


class APIKeyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    key_prefix: str
    scopes: str
    is_active: bool
    last_used_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None
    created_at: datetime
    revoked_at: Optional[datetime] = None


class APIKeyCreatedOut(APIKeyOut):
    api_key: str  # Returned once on creation


# --- URL Schemas ---
class URLCreate(BaseModel):
    long_url: str = Field(..., min_length=4, max_length=4096)
    custom_alias: Optional[str] = Field(default=None, min_length=3, max_length=32)
    expires_in_minutes: Optional[int] = Field(default=None, ge=1, le=5256000)
    expires_at: Optional[datetime] = None
    redirect_type: Optional[Literal[301, 302, 307, 308]] = None
    title: Optional[str] = Field(default=None, max_length=255)

    @field_validator("custom_alias")
    @classmethod
    def strip_alias(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        stripped = v.strip()
        return stripped or None


class URLUpdate(BaseModel):
    long_url: Optional[str] = Field(default=None, min_length=4, max_length=4096)
    title: Optional[str] = Field(default=None, max_length=255)
    expires_in_minutes: Optional[int] = Field(default=None, ge=1, le=5256000)
    expires_at: Optional[datetime] = None
    clear_expiration: bool = False
    redirect_type: Optional[Literal[301, 302, 307, 308]] = None
    is_active: Optional[bool] = None


class URLStatusUpdate(BaseModel):
    is_active: bool


class URLOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    long_url: str
    short_code: str
    short_url: Optional[str] = None
    is_custom_alias: bool
    redirect_type: int
    title: Optional[str] = None
    expires_at: Optional[datetime] = None
    is_active: bool
    click_count: int
    last_clicked_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class PaginatedURLsOut(BaseModel):
    items: List[URLOut]
    total: int
    page: int
    page_size: int
    total_pages: int


# --- Analytics Schemas ---
class ClickOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event_id: str
    clicked_at: datetime
    visitor_id: str
    referrer_domain: Optional[str] = None
    device_category: str
    browser_category: str
    os_category: str
    country_code: Optional[str] = None


class TimeSeriesPoint(BaseModel):
    bucket: str
    clicks: int
    unique_visitors: int = 0


class BreakdownItem(BaseModel):
    label: str
    count: int
    percentage: float


class TopLinkItem(BaseModel):
    short_code: str
    long_url: str
    title: Optional[str] = None
    click_count: int
    is_active: bool
    created_at: datetime


class URLAnalyticsOut(BaseModel):
    short_code: str
    long_url: str
    title: Optional[str] = None
    is_active: bool
    expires_at: Optional[datetime] = None
    created_at: datetime
    total_clicks: int
    unique_visitors: int
    unique_visitors_method: str
    clicks_over_time: List[TimeSeriesPoint]
    referrers: List[BreakdownItem]
    devices: List[BreakdownItem]
    browsers: List[BreakdownItem]
    operating_systems: List[BreakdownItem]
    recent_clicks: List[ClickOut]


class AnalyticsOverviewOut(BaseModel):
    total_urls: int
    active_urls: int
    disabled_urls: int
    expired_urls: int
    total_clicks: int
    unique_visitors: int
    unique_visitors_method: str
    traffic_trends: List[TimeSeriesPoint]
    top_links: List[TopLinkItem]
    referrers: List[BreakdownItem]
    devices: List[BreakdownItem]
    browsers: List[BreakdownItem]
    recent_activity: List[dict]
