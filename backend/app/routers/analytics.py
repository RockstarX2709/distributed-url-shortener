"""Click analytics, dashboard overview, and admin system analytics routes."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import models, schemas
from app.database import get_db
from app.middleware.rate_limit import rate_limit
from app.services.analytics import (
    get_url_analytics_data,
    get_user_overview_data,
    get_worker_health,
)
from app.services.auth import RoleChecker, get_current_user
from app.services.cache import cache
from app.services.metrics import metrics

router = APIRouter(tags=["Analytics"])


@router.get(
    "/api/urls/{short_code}/analytics",
    response_model=schemas.URLAnalyticsOut,
    dependencies=[Depends(rate_limit("read"))],
)
def get_url_analytics(
    short_code: str,
    days: int = Query(30, ge=1, le=365),
    limit: int = Query(50, ge=1, le=200),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    url_map = (
        db.query(models.URLMap)
        .filter(models.URLMap.short_code == short_code, models.URLMap.deleted_at.is_(None))
        .first()
    )
    if not url_map:
        raise HTTPException(status_code=404, detail="Short URL mapping not found")

    if current_user.role != "admin" and url_map.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized to access analytics for this URL")

    return get_url_analytics_data(db, url_map, days=days, limit=limit)


@router.get(
    "/api/analytics/overview",
    response_model=schemas.AnalyticsOverviewOut,
    dependencies=[Depends(rate_limit("read"))],
)
def get_analytics_overview(
    days: int = Query(30, ge=1, le=365),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return get_user_overview_data(db, current_user, days=days)


@router.get(
    "/api/admin/analytics",
    dependencies=[Depends(rate_limit("read"))],
)
def get_admin_system_analytics(
    days: int = Query(30, ge=1, le=365),
    current_user: models.User = Depends(RoleChecker(["admin"])),
    db: Session = Depends(get_db),
):
    overview = get_user_overview_data(db, current_user, days=days)
    total_users = db.query(func.count(models.User.id)).scalar() or 0
    total_api_keys = (
        db.query(func.count(models.APIKey.id))
        .filter(models.APIKey.is_active.is_(True))
        .scalar()
        or 0
    )
    return {
        "system_status": "Operational",
        "total_users": int(total_users),
        "active_api_keys": int(total_api_keys),
        "overview": overview,
        "metrics": metrics.snapshot(),
        "redis": cache.check_health(),
        "worker": get_worker_health(),
    }
