from typing import List
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import func
from app.db.database import get_db
from app.models.models import User, ShortURL, ClickEvent
from app.models.schemas import AdminStatsResponse, URLResponse
from app.services.url_service import url_service
from app.services.cache_service import cache_service
from app.api.deps import require_admin

router = APIRouter(prefix="/admin", tags=["Admin Oversight & Global Analytics"])

@router.get("/stats", response_model=AdminStatsResponse)
async def get_admin_stats(
    admin_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    """Global system-wide stats for admin dashboard."""
    # Count users
    user_count_stmt = select(func.count(User.id))
    user_res = await db.execute(user_count_stmt)
    total_users = user_res.scalar() or 0

    # Count URLs
    url_count_stmt = select(func.count(ShortURL.id))
    url_res = await db.execute(url_count_stmt)
    total_urls = url_res.scalar() or 0

    # Active URLs
    active_url_stmt = select(func.count(ShortURL.id)).where(ShortURL.is_active == True)
    active_res = await db.execute(active_url_stmt)
    active_urls = active_res.scalar() or 0

    # Total Clicks
    total_clicks_stmt = select(func.sum(ShortURL.click_count))
    clicks_res = await db.execute(total_clicks_stmt)
    total_clicks = clicks_res.scalar() or 0

    redis_ok = await cache_service.is_healthy()

    return AdminStatsResponse(
        total_users=total_users,
        total_urls=total_urls,
        active_urls=active_urls,
        total_clicks=int(total_clicks),
        redis_cache_status="CONNECTED" if redis_ok else "FALLBACK_IN_MEMORY"
    )

@router.get("/urls", response_model=List[URLResponse])
async def get_all_urls(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    admin_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    """Admin endpoint to inspect all URLs across all system users."""
    stmt = select(ShortURL).order_by(ShortURL.created_at.desc()).offset(skip).limit(limit)
    res = await db.execute(stmt)
    urls = res.scalars().all()
    return [url_service.format_url_response(u) for u in urls]

@router.delete("/urls/{short_code}", status_code=status.HTTP_204_NO_CONTENT)
async def admin_revoke_url(
    short_code: str,
    admin_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    """Admin force-revocation of any short URL."""
    stmt = select(ShortURL).where(ShortURL.short_code == short_code)
    res = await db.execute(stmt)
    url_obj = res.scalar_one_or_none()
    if not url_obj:
        raise HTTPException(status_code=404, detail="Short URL not found")

    await db.delete(url_obj)
    await db.commit()
    await cache_service.delete_url(short_code)
    return None
