"""Short URL CRUD, listing, filtering, pagination, status toggle, and cache invalidation."""

import math
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import asc, desc, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models, schemas
from app.config import get_settings
from app.database import get_db
from app.middleware.rate_limit import rate_limit
from app.services.auth import get_current_user
from app.services.cache import cache
from app.services.shortcode import AliasValidationError, next_short_code, validate_custom_alias
from app.services.url_validator import URLValidationError, validate_destination_url

router = APIRouter(prefix="/api/urls", tags=["URLs"])


def _to_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _serialize_url(url_map: models.URLMap) -> schemas.URLOut:
    settings = get_settings()
    base = settings.BASE_URL.rstrip("/")
    return schemas.URLOut(
        id=url_map.id,
        long_url=url_map.long_url,
        short_code=url_map.short_code,
        short_url=f"{base}/{url_map.short_code}",
        is_custom_alias=url_map.is_custom_alias,
        redirect_type=url_map.redirect_type,
        title=url_map.title,
        expires_at=url_map.expires_at,
        is_active=url_map.is_active,
        click_count=int(url_map.click_count or 0),
        last_clicked_at=url_map.last_clicked_at,
        created_at=url_map.created_at,
        updated_at=url_map.updated_at,
    )


def build_cache_payload(url_map: models.URLMap) -> dict:
    return {
        "url_map_id": int(url_map.id),
        "long_url": url_map.long_url,
        "redirect_type": int(url_map.redirect_type),
        "is_active": bool(url_map.is_active),
        "expires_at": _to_utc(url_map.expires_at).isoformat() if url_map.expires_at else None,
    }


def _sync_cache(url_map: models.URLMap) -> None:
    if url_map.deleted_at is not None or not url_map.is_active:
        cache.invalidate_url(url_map.short_code)
        return
    now = datetime.now(timezone.utc)
    ttl_seconds: Optional[int] = None
    if url_map.expires_at is not None:
        exp = _to_utc(url_map.expires_at)
        assert exp is not None
        if exp <= now:
            cache.invalidate_url(url_map.short_code)
            return
        ttl_seconds = max(1, int((exp - now).total_seconds()))
    cache.set_url_record(url_map.short_code, build_cache_payload(url_map), ttl_seconds=ttl_seconds)


def _get_owned_url(db: Session, short_code: str, user: models.User) -> models.URLMap:
    url_map = (
        db.query(models.URLMap)
        .filter(models.URLMap.short_code == short_code, models.URLMap.deleted_at.is_(None))
        .first()
    )
    if not url_map:
        raise HTTPException(status_code=404, detail="Short URL mapping not found")
    if user.role != "admin" and url_map.created_by != user.id:
        raise HTTPException(status_code=403, detail="Not authorized to access this URL mapping")
    return url_map


@router.post(
    "",
    response_model=schemas.URLOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit("write"))],
)
def create_short_url(
    url_req: schemas.URLCreate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    try:
        clean_long_url = validate_destination_url(url_req.long_url)
    except URLValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    user_settings = (
        db.query(models.UserSettings).filter(models.UserSettings.user_id == current_user.id).first()
    )

    redirect_type = url_req.redirect_type or (
        user_settings.default_redirect_type if user_settings else settings.DEFAULT_REDIRECT_TYPE
    )

    now = datetime.now(timezone.utc)
    expires_at: Optional[datetime] = None
    if url_req.expires_at is not None:
        expires_at = _to_utc(url_req.expires_at)
        assert expires_at is not None
        if expires_at <= now:
            raise HTTPException(status_code=400, detail="Expiration time must be in the future")
    elif url_req.expires_in_minutes is not None:
        expires_at = now + timedelta(minutes=url_req.expires_in_minutes)
    elif user_settings and user_settings.default_expiration_minutes:
        expires_at = now + timedelta(minutes=user_settings.default_expiration_minutes)

    if url_req.custom_alias:
        try:
            short_code = validate_custom_alias(url_req.custom_alias)
        except AliasValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

        url_map = models.URLMap(
            long_url=clean_long_url,
            short_code=short_code,
            is_custom_alias=True,
            redirect_type=redirect_type,
            title=url_req.title.strip() if url_req.title else None,
            created_by=current_user.id,
            expires_at=expires_at,
        )
        db.add(url_map)
        try:
            db.commit()
            db.refresh(url_map)
        except IntegrityError:
            db.rollback()
            raise HTTPException(status_code=409, detail="Custom alias already in use")
    else:
        url_map = None
        for _ in range(5):
            candidate = next_short_code(db)
            candidate_row = models.URLMap(
                long_url=clean_long_url,
                short_code=candidate,
                is_custom_alias=False,
                redirect_type=redirect_type,
                title=url_req.title.strip() if url_req.title else None,
                created_by=current_user.id,
                expires_at=expires_at,
            )
            try:
                with db.begin_nested():
                    db.add(candidate_row)
                    db.flush()
                url_map = candidate_row
                break
            except IntegrityError:
                continue

        if url_map is None:
            db.rollback()
            raise HTTPException(status_code=500, detail="Could not allocate unique short code")
        db.commit()
        db.refresh(url_map)

    _sync_cache(url_map)
    return _serialize_url(url_map)


@router.get("", response_model=schemas.PaginatedURLsOut, dependencies=[Depends(rate_limit("read"))])
def list_urls(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    search: Optional[str] = Query(None, max_length=200),
    status_filter: Literal["all", "active", "disabled", "expired"] = Query("all", alias="status"),
    sort_by: Literal["created_at", "click_count", "expires_at"] = Query("created_at"),
    sort_order: Literal["asc", "desc"] = Query("desc"),
    mine: bool = Query(False),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    query = db.query(models.URLMap).filter(models.URLMap.deleted_at.is_(None))
    if current_user.role != "admin" or mine:
        query = query.filter(models.URLMap.created_by == current_user.id)

    if search:
        term = f"%{search.strip()}%"
        query = query.filter(
            or_(
                models.URLMap.short_code.ilike(term),
                models.URLMap.long_url.ilike(term),
                models.URLMap.title.ilike(term),
            )
        )

    if status_filter == "active":
        query = query.filter(
            models.URLMap.is_active.is_(True),
            or_(models.URLMap.expires_at.is_(None), models.URLMap.expires_at > now),
        )
    elif status_filter == "disabled":
        query = query.filter(models.URLMap.is_active.is_(False))
    elif status_filter == "expired":
        query = query.filter(
            models.URLMap.expires_at.isnot(None),
            models.URLMap.expires_at <= now,
        )

    total = query.count()
    sort_col = {
        "created_at": models.URLMap.created_at,
        "click_count": models.URLMap.click_count,
        "expires_at": models.URLMap.expires_at,
    }[sort_by]
    order_expr = desc(sort_col) if sort_order == "desc" else asc(sort_col)

    rows = (
        query.order_by(order_expr, models.URLMap.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    return schemas.PaginatedURLsOut(
        items=[_serialize_url(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/{short_code}", response_model=schemas.URLOut, dependencies=[Depends(rate_limit("read"))])
def get_url_detail(
    short_code: str,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    url_map = _get_owned_url(db, short_code, current_user)
    return _serialize_url(url_map)


@router.patch("/{short_code}", response_model=schemas.URLOut, dependencies=[Depends(rate_limit("write"))])
def update_url(
    short_code: str,
    payload: schemas.URLUpdate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    url_map = _get_owned_url(db, short_code, current_user)

    if payload.long_url is not None:
        try:
            url_map.long_url = validate_destination_url(payload.long_url)
        except URLValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

    if payload.title is not None:
        url_map.title = payload.title.strip() or None

    if payload.redirect_type is not None:
        url_map.redirect_type = payload.redirect_type

    if payload.is_active is not None:
        url_map.is_active = payload.is_active

    now = datetime.now(timezone.utc)
    if payload.clear_expiration:
        url_map.expires_at = None
    elif payload.expires_at is not None:
        exp = _to_utc(payload.expires_at)
        assert exp is not None
        if exp <= now:
            raise HTTPException(status_code=400, detail="Expiration time must be in the future")
        url_map.expires_at = exp
    elif payload.expires_in_minutes is not None:
        url_map.expires_at = now + timedelta(minutes=payload.expires_in_minutes)

    db.commit()
    db.refresh(url_map)

    # Immediately invalidate and re-sync cache to prevent stale mappings
    cache.invalidate_url(short_code)
    _sync_cache(url_map)
    return _serialize_url(url_map)


@router.patch(
    "/{short_code}/status",
    response_model=schemas.URLOut,
    dependencies=[Depends(rate_limit("write"))],
)
def toggle_url_status(
    short_code: str,
    payload: schemas.URLStatusUpdate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    url_map = _get_owned_url(db, short_code, current_user)
    url_map.is_active = payload.is_active
    db.commit()
    db.refresh(url_map)

    cache.invalidate_url(short_code)
    _sync_cache(url_map)
    return _serialize_url(url_map)


@router.delete("/{short_code}", dependencies=[Depends(rate_limit("write"))])
def delete_short_url(
    short_code: str,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    url_map = _get_owned_url(db, short_code, current_user)
    url_map.deleted_at = datetime.now(timezone.utc)
    url_map.is_active = False
    db.commit()

    cache.invalidate_url(short_code)
    return {"detail": "Short URL mapping deleted successfully"}
