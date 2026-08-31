from pydantic import BaseModel, EmailStr, HttpUrl
from typing import Optional, List
from datetime import datetime

# User Schemas
class UserCreate(BaseModel):
    username: str
    email: EmailStr
    password: str

class UserOut(BaseModel):
    id: int
    username: str
    email: EmailStr
    role: str
    created_at: datetime

    class Config:
        from_attributes = True

# Token Schemas
class Token(BaseModel):
    access_token: str
    token_type: str

class TokenData(BaseModel):
    username: Optional[str] = None
    role: Optional[str] = None

# URL Schemas
class URLCreate(BaseModel):
    long_url: str
    custom_alias: Optional[str] = None
    expires_in_minutes: Optional[int] = None # Link expiration offset

class URLOut(BaseModel):
    id: int
    long_url: str
    short_code: str
    expires_at: Optional[datetime] = None
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True

# Click Analytics Schemas
class ClickOut(BaseModel):
    clicked_at: datetime
    ip_address: Optional[str] = None
    user_agent: Optional[str] = None
    referrer: Optional[str] = None

    class Config:
        from_attributes = True

class URLAnalytics(BaseModel):
    short_code: str
    long_url: str
    click_count: int
    clicks: List[ClickOut]
