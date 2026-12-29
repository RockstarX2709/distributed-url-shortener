"""High-performance short URL redirection router with cache-aside and graceful DB fallback."""

import time
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse

from app import models
from app.config import get_settings
from app.database import SessionLocal
from app.middleware.rate_limit import get_client_ip, rate_limit
from app.routers.urls import build_cache_payload
from app.services.analytics import dispatch_click_event
from app.services.cache import cache
from app.services.metrics import metrics

router = APIRouter(tags=["Redirection"])


def _parse_iso_utc(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _to_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _make_redirect_response(long_url: str, redirect_type: int) -> RedirectResponse:
    headers = {}
    if redirect_type in (302, 307):
        headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
    return RedirectResponse(url=long_url, status_code=redirect_type, headers=headers)


@router.get(
    "/{short_code}",
    response_class=RedirectResponse,
    dependencies=[Depends(rate_limit("redirect"))],
)
def redirect_to_long_url(
    short_code: str,
    request: Request,
    background_tasks: BackgroundTasks,
):
    req_start = time.perf_counter()
    metrics.inc("redirect_total")
    settings = get_settings()

    ip = get_client_ip(request)
    ua = request.headers.get("user-agent")
    ref = request.headers.get("referer")
    country = request.headers.get(settings.GEOIP_HEADER) if settings.GEOIP_HEADER else None

    try:
        # 1. Fast Cache Lookup (Redis) — allocates zero DB connections on cache hit
        record, cache_status = cache.get_url_record(short_code)

        if cache_status == "negative_hit":
            metrics.inc("redirect_404")
            raise HTTPException(status_code=404, detail="Short URL not found")

        if cache_status == "hit" and record is not None:
            if not record.get("is_active", True):
                metrics.inc("redirect_410")
                raise HTTPException(status_code=410, detail="Short URL is disabled")

            exp_dt = _parse_iso_utc(record.get("expires_at"))
            if exp_dt and exp_dt <= datetime.now(timezone.utc):
                cache.invalidate_url(short_code)
                db = SessionLocal()
                try:
                    db_row = (
                        db.query(models.URLMap)
                        .filter(
                            models.URLMap.short_code == short_code,
                            models.URLMap.deleted_at.is_(None),
                        )
                        .first()
                    )
                    if db_row and db_row.is_active:
                        db_row.is_active = False
                        db.commit()
                finally:
                    db.close()
                metrics.inc("redirect_410")
                raise HTTPException(status_code=410, detail="Short URL has expired")

            metrics.inc("redirect_success")
            dispatch_click_event(
                background_tasks=background_tasks,
                url_map_id=int(record["url_map_id"]),
                short_code=short_code,
                ip=ip,
                user_agent=ua,
                referrer=ref,
                country_code=country,
            )
            return _make_redirect_response(record["long_url"], int(record.get("redirect_type", 307)))

        # 2. Cache Miss or Redis Outage -> Stampede-protected PostgreSQL Lookup
        if cache_status == "error":
            metrics.inc("db_fallbacks")

        lock_token: Optional[str] = None
        if cache_status == "miss":
            lock_token = cache.acquire_lock(short_code)
            if lock_token is None:
                time.sleep(0.015)
                warm_rec, warm_status = cache.get_url_record(short_code)
                if warm_status == "hit" and warm_rec is not None and warm_rec.get("is_active", True):
                    exp_dt = _parse_iso_utc(warm_rec.get("expires_at"))
                    if not exp_dt or exp_dt > datetime.now(timezone.utc):
                        metrics.inc("redirect_success")
                        dispatch_click_event(
                            background_tasks=background_tasks,
                            url_map_id=int(warm_rec["url_map_id"]),
                            short_code=short_code,
                            ip=ip,
                            user_agent=ua,
                            referrer=ref,
                            country_code=country,
                        )
                        return _make_redirect_response(
                            warm_rec["long_url"], int(warm_rec.get("redirect_type", 307))
                        )

        db = SessionLocal()
        try:
            db_start = time.perf_counter()
            url_map = (
                db.query(models.URLMap)
                .filter(
                    models.URLMap.short_code == short_code,
                    models.URLMap.deleted_at.is_(None),
                )
                .first()
            )
            metrics.observe_latency("db_lookup_ms", (time.perf_counter() - db_start) * 1000)

            if not url_map:
                if cache_status == "miss":
                    cache.set_negative_cache(short_code)
                metrics.inc("redirect_404")
                raise HTTPException(status_code=404, detail="Short URL not found")

            if not url_map.is_active:
                cache.invalidate_url(short_code)
                metrics.inc("redirect_410")
                raise HTTPException(status_code=410, detail="Short URL is disabled")

            now = datetime.now(timezone.utc)
            exp = _to_utc(url_map.expires_at)
            if exp and exp <= now:
                url_map.is_active = False
                db.commit()
                cache.invalidate_url(short_code)
                metrics.inc("redirect_410")
                raise HTTPException(status_code=410, detail="Short URL has expired")

            ttl_seconds: Optional[int] = None
            if exp:
                ttl_seconds = max(1, int((exp - now).total_seconds()))

            cache.set_url_record(
                short_code, build_cache_payload(url_map), ttl_seconds=ttl_seconds
            )
            metrics.inc("redirect_success")
            dispatch_click_event(
                background_tasks=background_tasks,
                url_map_id=int(url_map.id),
                short_code=short_code,
                ip=ip,
                user_agent=ua,
                referrer=ref,
                country_code=country,
            )
            return _make_redirect_response(url_map.long_url, int(url_map.redirect_type))
        finally:
            db.close()
            cache.release_lock(short_code, lock_token)
    finally:
        metrics.observe_latency("redirect_request_ms", (time.perf_counter() - req_start) * 1000)
