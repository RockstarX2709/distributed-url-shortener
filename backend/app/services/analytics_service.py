import logging
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional
from user_agents import parse as parse_user_agent
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import func, desc
from app.models.models import ShortURL, ClickEvent
from app.models.schemas import (
    URLAnalyticsResponse, TimeseriesPoint, BreakdownItem, ClickEventItem
)
from app.services.cache_service import cache_service
from app.db import database

logger = logging.getLogger(__name__)

class AnalyticsService:
    @staticmethod
    def parse_request_metadata(
        ip_address: Optional[str],
        user_agent_str: Optional[str],
        referrer_str: Optional[str]
    ) -> Dict[str, Optional[str]]:
        """Extracts and parses client device, browser, OS, and clean referrer domain."""
        browser = "Unknown"
        os_name = "Unknown"
        device_type = "Desktop"

        if user_agent_str:
            try:
                ua = parse_user_agent(user_agent_str)
                browser = ua.browser.family or "Unknown"
                os_name = ua.os.family or "Unknown"
                
                if ua.is_bot:
                    device_type = "Bot"
                elif ua.is_mobile:
                    device_type = "Mobile"
                elif ua.is_tablet:
                    device_type = "Tablet"
                else:
                    device_type = "Desktop"
            except Exception as e:
                logger.debug(f"User-agent parsing failed: {e}")

        clean_referrer = "Direct"
        if referrer_str:
            clean_referrer = referrer_str.strip()
            if "://" in clean_referrer:
                clean_referrer = clean_referrer.split("://", 1)[1].split("/", 1)[0]

        return {
            "ip_address": ip_address,
            "user_agent": user_agent_str[:500] if user_agent_str else None,
            "browser": browser,
            "os": os_name,
            "device_type": device_type,
            "referrer": clean_referrer,
            "country": "Unknown"
        }

    @staticmethod
    async def record_click_event(
        short_url_id: str,
        short_code: str,
        ip_address: Optional[str],
        user_agent_str: Optional[str],
        referrer_str: Optional[str]
    ):
        """
        Background asynchronous worker: logs click to DB and updates atomic counters.
        """
        try:
            # 1. Update fast Redis counter
            await cache_service.increment_click(short_code)

            # 2. Parse client metadata
            meta = AnalyticsService.parse_request_metadata(ip_address, user_agent_str, referrer_str)

            # 3. Persist click event to DB using dynamic database.AsyncSessionLocal
            async with database.AsyncSessionLocal() as db:
                event = ClickEvent(
                    short_url_id=short_url_id,
                    timestamp=datetime.utcnow(),
                    ip_address=meta["ip_address"],
                    referrer=meta["referrer"],
                    user_agent=meta["user_agent"],
                    browser=meta["browser"],
                    os=meta["os"],
                    device_type=meta["device_type"],
                    country=meta["country"]
                )
                db.add(event)

                # Increment count on ShortURL
                stmt = select(ShortURL).where(ShortURL.id == short_url_id)
                res = await db.execute(stmt)
                url_obj = res.scalar_one_or_none()
                if url_obj:
                    url_obj.click_count += 1
                    url_obj.updated_at = datetime.utcnow()

                await db.commit()
        except Exception as e:
            logger.error(f"[AnalyticsService] Failed to record click event: {e}")

    @staticmethod
    async def get_url_analytics(
        short_url: ShortURL,
        db: AsyncSession,
        days: int = 30
    ) -> URLAnalyticsResponse:
        """Generates comprehensive traffic analytics summary for a URL."""
        since_date = datetime.utcnow() - timedelta(days=days)
        url_id = short_url.id

        # 1. Total clicks
        total_clicks = short_url.click_count

        # 2. Recent Clicks (up to 20)
        recent_stmt = (
            select(ClickEvent)
            .where(ClickEvent.short_url_id == url_id)
            .order_by(desc(ClickEvent.timestamp))
            .limit(20)
        )
        recent_res = await db.execute(recent_stmt)
        recent_clicks = recent_res.scalars().all()

        # 3. Timeseries & Distribution Aggregations
        events_stmt = (
            select(ClickEvent)
            .where(ClickEvent.short_url_id == url_id, ClickEvent.timestamp >= since_date)
            .order_by(ClickEvent.timestamp.asc())
        )
        events_res = await db.execute(events_stmt)
        events = events_res.scalars().all()

        counts_by_date: Dict[str, int] = {}
        device_counts: Dict[str, int] = {}
        browser_counts: Dict[str, int] = {}
        os_counts: Dict[str, int] = {}
        referrer_counts: Dict[str, int] = {}

        for ev in events:
            date_str = ev.timestamp.strftime("%Y-%m-%d")
            counts_by_date[date_str] = counts_by_date.get(date_str, 0) + 1

            d_type = ev.device_type or "Unknown"
            device_counts[d_type] = device_counts.get(d_type, 0) + 1

            b_name = ev.browser or "Unknown"
            browser_counts[b_name] = browser_counts.get(b_name, 0) + 1

            o_name = ev.os or "Unknown"
            os_counts[o_name] = os_counts.get(o_name, 0) + 1

            ref = ev.referrer or "Direct"
            referrer_counts[ref] = referrer_counts.get(ref, 0) + 1

        timeseries: List[TimeseriesPoint] = []
        for i in range(days):
            d = (datetime.utcnow() - timedelta(days=days - 1 - i)).strftime("%Y-%m-%d")
            timeseries.append(TimeseriesPoint(date=d, clicks=counts_by_date.get(d, 0)))

        def build_breakdown(counts: Dict[str, int], total: int) -> List[BreakdownItem]:
            items = []
            for name, count in sorted(counts.items(), key=lambda x: x[1], reverse=True):
                pct = (count / total * 100.0) if total > 0 else 0.0
                items.append(BreakdownItem(name=name, count=count, percentage=round(pct, 1)))
            return items

        window_total = len(events)
        devices = build_breakdown(device_counts, window_total)
        browsers = build_breakdown(browser_counts, window_total)
        operating_systems = build_breakdown(os_counts, window_total)
        top_referrers = build_breakdown(referrer_counts, window_total)[:10]

        return URLAnalyticsResponse(
            short_code=short_url.short_code,
            original_url=short_url.original_url,
            total_clicks=total_clicks,
            is_active=short_url.is_active,
            created_at=short_url.created_at,
            expires_at=short_url.expires_at,
            timeseries=timeseries,
            devices=devices,
            browsers=browsers,
            operating_systems=operating_systems,
            top_referrers=top_referrers,
            recent_clicks=[ClickEventItem.from_orm(c) for c in recent_clicks]
        )

analytics_service = AnalyticsService()
