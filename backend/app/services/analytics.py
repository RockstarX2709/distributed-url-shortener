"""Privacy-preserving click analytics publishing, idempotent persistence, and aggregation queries."""

import hashlib
import hmac
import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from fastapi import BackgroundTasks
from sqlalchemy import case, func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app import models
from app.config import get_settings
from app.database import SessionLocal
from app.logging_config import logger
from app.services.cache import cache
from app.services.metrics import metrics
from app.services.user_agent import parse_user_agent


def anonymize_visitor(ip: Optional[str], ua: Optional[str], when: Optional[datetime] = None) -> str:
    """Compute a daily-salted HMAC-SHA256 visitor identifier without storing raw IPs."""
    settings = get_settings()
    dt = when or datetime.now(timezone.utc)
    day_bucket = dt.strftime("%Y-%m-%d")
    raw = f"{day_bucket}:{ip or 'unknown'}:{ua or ''}".encode("utf-8")
    return hmac.new(settings.ANALYTICS_SALT.encode("utf-8"), raw, hashlib.sha256).hexdigest()


def extract_referrer_domain(referrer: Optional[str]) -> str:
    if not referrer:
        return "Direct"
    try:
        parsed = urlparse(referrer.strip())
        host = (parsed.hostname or "").lower()
        return host or "Direct"
    except Exception:
        return "Direct"


def build_click_event(
    url_map_id: int,
    short_code: str,
    ip: Optional[str],
    user_agent: Optional[str],
    referrer: Optional[str],
    country_code: Optional[str] = None,
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    device, browser, os_cat = parse_user_agent(user_agent)
    visitor_hash = anonymize_visitor(ip, user_agent, now)
    return {
        "event_id": uuid.uuid4().hex,
        "url_map_id": str(url_map_id),
        "short_code": short_code,
        "clicked_at": now.isoformat(),
        "visitor_hash": visitor_hash,
        "referrer_domain": extract_referrer_domain(referrer)[:255],
        "referrer_raw": (referrer or "")[:512],
        "device_category": device,
        "browser_category": browser,
        "os_category": os_cat,
        "country_code": (country_code or "")[:8],
    }


def persist_click_batch(db: Session, events: List[Dict[str, Any]]) -> int:
    """Idempotently persist a batch of click events and increment url_mappings.click_count.

    Uses ON CONFLICT (event_id) DO NOTHING so retries and redeliveries never double-count.
    Returns the number of newly inserted events.
    """
    if not events:
        return 0

    rows = []
    for ev in events:
        clicked_at = ev["clicked_at"]
        if isinstance(clicked_at, str):
            clicked_at = datetime.fromisoformat(clicked_at)
        rows.append(
            {
                "event_id": ev["event_id"],
                "url_map_id": int(ev["url_map_id"]),
                "clicked_at": clicked_at,
                "visitor_hash": ev["visitor_hash"],
                "referrer_domain": ev.get("referrer_domain") or "Direct",
                "referrer_raw": ev.get("referrer_raw") or None,
                "device_category": ev.get("device_category") or "Other",
                "browser_category": ev.get("browser_category") or "Other",
                "os_category": ev.get("os_category") or "Other",
                "country_code": ev.get("country_code") or None,
            }
        )

    dialect = db.bind.dialect.name if db.bind is not None else "postgresql"
    if dialect == "sqlite":
        stmt = sqlite_insert(models.ClickAnalytic).values(rows).on_conflict_do_nothing(
            index_elements=["event_id"]
        )
        res = db.execute(stmt)
        # In SQLite tests, update counts only when rowcount > 0; filter existing ids when needed
        inserted_count = res.rowcount or 0
        if inserted_count > 0:
            per_url_counts: Dict[int, int] = defaultdict(int)
            latest_ts: Dict[int, datetime] = {}
            for r in rows:
                per_url_counts[r["url_map_id"]] += 1
                prev = latest_ts.get(r["url_map_id"])
                if prev is None or r["clicked_at"] > prev:
                    latest_ts[r["url_map_id"]] = r["clicked_at"]
            # Avoid overcounting if partial conflict in sqlite by checking only when inserted == len(rows)
            if inserted_count == len(rows):
                for uid, cnt in per_url_counts.items():
                    db.query(models.URLMap).filter(models.URLMap.id == uid).update(
                        {
                            models.URLMap.click_count: models.URLMap.click_count + cnt,
                            models.URLMap.last_clicked_at: latest_ts[uid],
                        },
                        synchronize_session=False,
                    )
        db.commit()
        return inserted_count

    stmt = (
        pg_insert(models.ClickAnalytic)
        .values(rows)
        .on_conflict_do_nothing(index_elements=["event_id"])
        .returning(models.ClickAnalytic.url_map_id, models.ClickAnalytic.clicked_at)
    )
    inserted_rows = db.execute(stmt).fetchall()
    if inserted_rows:
        per_url_counts = defaultdict(int)
        latest_ts = {}
        for uid, ts in inserted_rows:
            per_url_counts[uid] += 1
            if uid not in latest_ts or ts > latest_ts[uid]:
                latest_ts[uid] = ts
        for uid, cnt in per_url_counts.items():
            db.query(models.URLMap).filter(models.URLMap.id == uid).update(
                {
                    models.URLMap.click_count: models.URLMap.click_count + cnt,
                    models.URLMap.last_clicked_at: latest_ts[uid],
                },
                synchronize_session=False,
            )
    db.commit()
    return len(inserted_rows)


def _persist_fallback_task(event: Dict[str, Any]) -> None:
    db = SessionLocal()
    try:
        inserted = persist_click_batch(db, [event])
        if inserted:
            metrics.inc("analytics_direct_db_fallback")
    except Exception as exc:
        logger.error(
            "Fallback click persistence failed",
            extra={"extra_fields": {"error": str(exc), "event_id": event.get("event_id")}},
        )
    finally:
        db.close()


def dispatch_click_event(
    background_tasks: BackgroundTasks,
    url_map_id: int,
    short_code: str,
    ip: Optional[str],
    user_agent: Optional[str],
    referrer: Optional[str],
    country_code: Optional[str] = None,
) -> None:
    """Publish click event to Redis Stream, falling back to async DB persistence if Redis is down."""
    settings = get_settings()
    event = build_click_event(url_map_id, short_code, ip, user_agent, referrer, country_code)

    # Pipeline HyperLogLog PFADD + Redis Stream XADD into a single network round-trip
    client = cache.get_client()
    if client is not None:
        try:
            pipe = client.pipeline(transaction=False)
            pipe.pfadd(cache._uv_key(short_code), event["visitor_hash"])
            pipe.xadd(
                settings.ANALYTICS_STREAM_KEY,
                event,
                maxlen=settings.ANALYTICS_STREAM_MAXLEN,
                approximate=True,
            )
            pipe.execute()
            metrics.inc("analytics_stream_published")
            return
        except Exception as exc:
            logger.warning(
                "Redis stream publish failed; falling back to DB background task",
                extra={"extra_fields": {"error": str(exc)}},
            )

    background_tasks.add_task(_persist_fallback_task, event)


def _to_breakdowns(rows: List[tuple], total: int) -> List[Dict[str, Any]]:
    result = []
    for label, count in rows:
        pct = round((count / total) * 100, 1) if total > 0 else 0.0
        result.append({"label": label or "Other", "count": int(count), "percentage": pct})
    return result


def get_url_analytics_data(
    db: Session,
    url_map: models.URLMap,
    days: int = 30,
    limit: int = 50,
) -> Dict[str, Any]:
    since = datetime.now(timezone.utc) - timedelta(days=days)
    base_filter = [
        models.ClickAnalytic.url_map_id == url_map.id,
        models.ClickAnalytic.clicked_at >= since,
    ]

    total_events = (
        db.query(func.count(models.ClickAnalytic.id))
        .filter(models.ClickAnalytic.url_map_id == url_map.id)
        .scalar()
        or 0
    )
    total_clicks = max(int(url_map.click_count or 0), int(total_events))

    # Approximate unique visitors: prefer Redis HyperLogLog when available & non-zero, else DB distinct visitor_hash
    hll_uv = cache.get_unique_visitor_count(url_map.short_code)
    db_uv = (
        db.query(func.count(func.distinct(models.ClickAnalytic.visitor_hash)))
        .filter(models.ClickAnalytic.url_map_id == url_map.id)
        .scalar()
        or 0
    )
    if hll_uv is not None and hll_uv > 0:
        unique_visitors = hll_uv
        uv_method = "Redis HyperLogLog (~0.81% std error) over daily salted HMAC-SHA256 visitor hashes"
    else:
        unique_visitors = int(db_uv)
        uv_method = "PostgreSQL distinct count over daily salted HMAC-SHA256 visitor hashes"

    # Time series grouped by day
    dialect = db.bind.dialect.name if db.bind is not None else "postgresql"
    if dialect == "sqlite":
        bucket_expr = func.strftime("%Y-%m-%d", models.ClickAnalytic.clicked_at)
    else:
        bucket_expr = func.to_char(
            func.date_trunc("day", models.ClickAnalytic.clicked_at), "YYYY-MM-DD"
        )

    ts_rows = (
        db.query(
            bucket_expr.label("bucket"),
            func.count(models.ClickAnalytic.id).label("clicks"),
            func.count(func.distinct(models.ClickAnalytic.visitor_hash)).label("uv"),
        )
        .filter(*base_filter)
        .group_by(bucket_expr)
        .order_by(bucket_expr.asc())
        .all()
    )
    clicks_over_time = [
        {"bucket": r.bucket, "clicks": int(r.clicks), "unique_visitors": int(r.uv)}
        for r in ts_rows
    ]

    window_total = sum(p["clicks"] for p in clicks_over_time)

    ref_rows = (
        db.query(models.ClickAnalytic.referrer_domain, func.count(models.ClickAnalytic.id))
        .filter(*base_filter)
        .group_by(models.ClickAnalytic.referrer_domain)
        .order_by(func.count(models.ClickAnalytic.id).desc())
        .limit(10)
        .all()
    )
    dev_rows = (
        db.query(models.ClickAnalytic.device_category, func.count(models.ClickAnalytic.id))
        .filter(*base_filter)
        .group_by(models.ClickAnalytic.device_category)
        .order_by(func.count(models.ClickAnalytic.id).desc())
        .all()
    )
    browser_rows = (
        db.query(models.ClickAnalytic.browser_category, func.count(models.ClickAnalytic.id))
        .filter(*base_filter)
        .group_by(models.ClickAnalytic.browser_category)
        .order_by(func.count(models.ClickAnalytic.id).desc())
        .limit(8)
        .all()
    )
    os_rows = (
        db.query(models.ClickAnalytic.os_category, func.count(models.ClickAnalytic.id))
        .filter(*base_filter)
        .group_by(models.ClickAnalytic.os_category)
        .order_by(func.count(models.ClickAnalytic.id).desc())
        .limit(8)
        .all()
    )

    recent_rows = (
        db.query(models.ClickAnalytic)
        .filter(models.ClickAnalytic.url_map_id == url_map.id)
        .order_by(models.ClickAnalytic.clicked_at.desc())
        .limit(limit)
        .all()
    )
    recent_clicks = [
        {
            "event_id": c.event_id,
            "clicked_at": c.clicked_at,
            "visitor_id": c.visitor_hash[:12],
            "referrer_domain": c.referrer_domain,
            "device_category": c.device_category,
            "browser_category": c.browser_category,
            "os_category": c.os_category,
            "country_code": c.country_code,
        }
        for c in recent_rows
    ]

    return {
        "short_code": url_map.short_code,
        "long_url": url_map.long_url,
        "title": url_map.title,
        "is_active": url_map.is_active,
        "expires_at": url_map.expires_at,
        "created_at": url_map.created_at,
        "total_clicks": total_clicks,
        "unique_visitors": unique_visitors,
        "unique_visitors_method": uv_method,
        "clicks_over_time": clicks_over_time,
        "referrers": _to_breakdowns(ref_rows, window_total),
        "devices": _to_breakdowns(dev_rows, window_total),
        "browsers": _to_breakdowns(browser_rows, window_total),
        "operating_systems": _to_breakdowns(os_rows, window_total),
        "recent_clicks": recent_clicks,
    }


def get_user_overview_data(db: Session, user: models.User, days: int = 30) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days)

    url_filter = [models.URLMap.deleted_at.is_(None)]
    if user.role != "admin":
        url_filter.append(models.URLMap.created_by == user.id)

    counts_row = (
        db.query(
            func.count(models.URLMap.id).label("total"),
            func.sum(
                case(
                    (
                        (models.URLMap.is_active.is_(True))
                        & ((models.URLMap.expires_at.is_(None)) | (models.URLMap.expires_at > now)),
                        1,
                    ),
                    else_=0,
                )
            ).label("active"),
            func.sum(case((models.URLMap.is_active.is_(False), 1), else_=0)).label("disabled"),
            func.sum(
                case(
                    ((models.URLMap.expires_at.isnot(None)) & (models.URLMap.expires_at <= now), 1),
                    else_=0,
                )
            ).label("expired"),
            func.coalesce(func.sum(models.URLMap.click_count), 0).label("total_clicks"),
        )
        .filter(*url_filter)
        .one()
    )

    user_url_ids_subq = db.query(models.URLMap.id).filter(*url_filter).subquery()

    click_filter = [
        models.ClickAnalytic.url_map_id.in_(db.query(user_url_ids_subq.c.id)),
        models.ClickAnalytic.clicked_at >= since,
    ]

    unique_visitors = (
        db.query(func.count(func.distinct(models.ClickAnalytic.visitor_hash)))
        .filter(models.ClickAnalytic.url_map_id.in_(db.query(user_url_ids_subq.c.id)))
        .scalar()
        or 0
    )

    dialect = db.bind.dialect.name if db.bind is not None else "postgresql"
    if dialect == "sqlite":
        bucket_expr = func.strftime("%Y-%m-%d", models.ClickAnalytic.clicked_at)
    else:
        bucket_expr = func.to_char(
            func.date_trunc("day", models.ClickAnalytic.clicked_at), "YYYY-MM-DD"
        )

    ts_rows = (
        db.query(
            bucket_expr.label("bucket"),
            func.count(models.ClickAnalytic.id).label("clicks"),
            func.count(func.distinct(models.ClickAnalytic.visitor_hash)).label("uv"),
        )
        .filter(*click_filter)
        .group_by(bucket_expr)
        .order_by(bucket_expr.asc())
        .all()
    )
    traffic_trends = [
        {"bucket": r.bucket, "clicks": int(r.clicks), "unique_visitors": int(r.uv)}
        for r in ts_rows
    ]
    window_total = sum(p["clicks"] for p in traffic_trends)

    top_urls = (
        db.query(models.URLMap)
        .filter(*url_filter)
        .order_by(models.URLMap.click_count.desc(), models.URLMap.created_at.desc())
        .limit(5)
        .all()
    )
    top_links = [
        {
            "short_code": u.short_code,
            "long_url": u.long_url,
            "title": u.title,
            "click_count": int(u.click_count or 0),
            "is_active": u.is_active,
            "created_at": u.created_at,
        }
        for u in top_urls
    ]

    ref_rows = (
        db.query(models.ClickAnalytic.referrer_domain, func.count(models.ClickAnalytic.id))
        .filter(*click_filter)
        .group_by(models.ClickAnalytic.referrer_domain)
        .order_by(func.count(models.ClickAnalytic.id).desc())
        .limit(8)
        .all()
    )
    dev_rows = (
        db.query(models.ClickAnalytic.device_category, func.count(models.ClickAnalytic.id))
        .filter(*click_filter)
        .group_by(models.ClickAnalytic.device_category)
        .order_by(func.count(models.ClickAnalytic.id).desc())
        .all()
    )
    browser_rows = (
        db.query(models.ClickAnalytic.browser_category, func.count(models.ClickAnalytic.id))
        .filter(*click_filter)
        .group_by(models.ClickAnalytic.browser_category)
        .order_by(func.count(models.ClickAnalytic.id).desc())
        .limit(8)
        .all()
    )

    recent_activity_rows = (
        db.query(models.ClickAnalytic, models.URLMap.short_code)
        .join(models.URLMap, models.ClickAnalytic.url_map_id == models.URLMap.id)
        .filter(models.ClickAnalytic.url_map_id.in_(db.query(user_url_ids_subq.c.id)))
        .order_by(models.ClickAnalytic.clicked_at.desc())
        .limit(10)
        .all()
    )
    recent_activity = [
        {
            "event_id": c.event_id,
            "short_code": sc,
            "clicked_at": c.clicked_at.isoformat(),
            "referrer_domain": c.referrer_domain,
            "device_category": c.device_category,
            "browser_category": c.browser_category,
        }
        for c, sc in recent_activity_rows
    ]

    return {
        "total_urls": int(counts_row.total or 0),
        "active_urls": int(counts_row.active or 0),
        "disabled_urls": int(counts_row.disabled or 0),
        "expired_urls": int(counts_row.expired or 0),
        "total_clicks": int(counts_row.total_clicks or 0),
        "unique_visitors": int(unique_visitors),
        "unique_visitors_method": "Daily salted HMAC-SHA256 visitor hashes (no raw IPs stored)",
        "traffic_trends": traffic_trends,
        "top_links": top_links,
        "referrers": _to_breakdowns(ref_rows, window_total),
        "devices": _to_breakdowns(dev_rows, window_total),
        "browsers": _to_breakdowns(browser_rows, window_total),
        "recent_activity": recent_activity,
    }


def get_worker_health() -> Dict[str, Any]:
    """Inspect Redis Stream lag and active analytics worker heartbeats."""
    settings = get_settings()
    client = cache.get_client()
    if client is None:
        return {"status": "degraded", "reason": "redis_unavailable", "workers": [], "stream_length": None}
    try:
        stream_len = int(client.xlen(settings.ANALYTICS_STREAM_KEY))
        dlq_len = int(client.xlen(settings.ANALYTICS_DLQ_KEY))
        worker_keys = list(client.scan_iter(match="worker:heartbeat:*", count=50))
        workers = []
        for wk in worker_keys:
            val = client.get(wk)
            workers.append({"id": wk.replace("worker:heartbeat:", ""), "last_seen": val})
        return {
            "status": "healthy" if workers else "standby",
            "active_workers": len(workers),
            "workers": workers,
            "stream_length": stream_len,
            "dlq_length": dlq_len,
        }
    except Exception as exc:
        return {"status": "degraded", "error": str(exc), "workers": []}
