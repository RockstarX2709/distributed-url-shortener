from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from app.db.database import get_db
from app.models.models import User, ShortURL
from app.models.schemas import URLCreate, URLUpdate, URLResponse, URLAnalyticsResponse
from app.services.url_service import url_service
from app.services.analytics_service import analytics_service
from app.api.deps import get_current_user, get_optional_user, rate_limiter

router = APIRouter(prefix="/urls", tags=["URL Management"])

@router.post("", response_model=URLResponse, status_code=status.HTTP_201_CREATED, dependencies=[Depends(rate_limiter)])
async def shorten_url(
    payload: URLCreate,
    user: Optional[User] = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db)
):
    """Shortens a URL using Base62 encoding or user-provided custom alias with expiration date."""
    return await url_service.create_short_url(db, payload, user)

@router.get("", response_model=List[URLResponse])
async def list_user_urls(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Lists shortened URLs owned by the authenticated user."""
    stmt = (
        select(ShortURL)
        .where(ShortURL.user_id == current_user.id)
        .order_by(ShortURL.created_at.desc())
        .offset(skip)
        .limit(limit)
    )
    res = await db.execute(stmt)
    urls = res.scalars().all()
    return [url_service.format_url_response(u) for u in urls]

@router.get("/{short_code}", response_model=URLResponse)
async def get_url_details(
    short_code: str,
    db: AsyncSession = Depends(get_db)
):
    """Fetches metadata for a specific short code."""
    stmt = select(ShortURL).where(ShortURL.short_code == short_code)
    res = await db.execute(stmt)
    url_obj = res.scalar_one_or_none()
    if not url_obj:
        raise HTTPException(status_code=404, detail="Short URL not found")
    return url_service.format_url_response(url_obj)

@router.put("/{short_code}", response_model=URLResponse)
async def update_url(
    short_code: str,
    payload: URLUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Updates URL target, active state, or expiration timestamp."""
    return await url_service.update_short_url(db, short_code, payload, current_user)

@router.delete("/{short_code}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_url(
    short_code: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Deletes short URL and invalidates Redis cache."""
    await url_service.delete_short_url(db, short_code, current_user)
    return None

@router.get("/{short_code}/analytics", response_model=URLAnalyticsResponse)
async def get_url_analytics(
    short_code: str,
    days: int = Query(30, ge=1, le=90),
    db: AsyncSession = Depends(get_db)
):
    """Fetches detailed click analytics including timeseries, device types, browsers, OS, and referrers."""
    stmt = select(ShortURL).where(ShortURL.short_code == short_code)
    res = await db.execute(stmt)
    url_obj = res.scalar_one_or_none()
    if not url_obj:
        raise HTTPException(status_code=404, detail="Short URL not found")
    return await analytics_service.get_url_analytics(url_obj, db, days=days)
