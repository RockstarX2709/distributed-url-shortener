import time
import logging
from datetime import datetime
from typing import Optional, Tuple
from fastapi import HTTPException, status, Request, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from app.core.config import settings
from app.models.models import ShortURL, User, UserRole
from app.models.schemas import URLCreate, URLUpdate, URLResponse
from app.utils.base62 import generate_random_short_code
from app.services.cache_service import cache_service
from app.services.analytics_service import analytics_service

logger = logging.getLogger(__name__)

class URLService:
    @staticmethod
    def format_url_response(short_url_obj: ShortURL) -> URLResponse:
        return URLResponse(
            id=short_url_obj.id,
            short_code=short_url_obj.short_code,
            short_url=f"{settings.BASE_URL}/{short_url_obj.short_code}",
            original_url=short_url_obj.original_url,
            custom_alias=short_url_obj.custom_alias,
            is_active=short_url_obj.is_active,
            expires_at=short_url_obj.expires_at,
            click_count=short_url_obj.click_count,
            created_at=short_url_obj.created_at,
            updated_at=short_url_obj.updated_at
        )

    @staticmethod
    async def create_short_url(
        db: AsyncSession,
        payload: URLCreate,
        user: Optional[User] = None
    ) -> URLResponse:
        """Creates a new shortened URL with collision-free Base62 or custom alias."""
        short_code: str = ""

        # 1. Custom Alias Handling
        if payload.custom_alias:
            alias = payload.custom_alias.strip()
            if alias.lower() in [r.lower() for r in settings.RESERVED_ALIASES]:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"The alias '{alias}' is a reserved system path."
                )

            stmt = select(ShortURL).where(ShortURL.short_code == alias)
            res = await db.execute(stmt)
            if res.scalar_one_or_none():
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"The custom alias '{alias}' is already in use."
                )
            short_code = alias
        else:
            # 2. Automated Base62 Code Generation with Collision Retry Loop
            for _ in range(5):
                candidate = generate_random_short_code(settings.SHORT_CODE_LENGTH)
                stmt = select(ShortURL).where(ShortURL.short_code == candidate)
                res = await db.execute(stmt)
                if not res.scalar_one_or_none():
                    short_code = candidate
                    break
            
            if not short_code:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Failed to generate a unique short code. Please try again."
                )

        # 3. Create ShortURL Entity
        short_url_obj = ShortURL(
            user_id=user.id if user else None,
            short_code=short_code,
            original_url=payload.url,
            custom_alias=payload.custom_alias,
            is_active=True,
            expires_at=payload.expires_at,
            click_count=0
        )
        db.add(short_url_obj)
        await db.commit()
        await db.refresh(short_url_obj)

        # 4. Cache in Redis (only if active and not already expired)
        is_expired = payload.expires_at and payload.expires_at <= datetime.utcnow()
        if not is_expired:
            ttl = settings.DEFAULT_CACHE_TTL_SECONDS
            if payload.expires_at:
                delta = (payload.expires_at - datetime.utcnow()).total_seconds()
                ttl = max(1, int(delta))
            await cache_service.set_url(short_code, payload.url, ttl_seconds=ttl)

        return URLService.format_url_response(short_url_obj)

    @staticmethod
    async def resolve_and_track(
        db: AsyncSession,
        short_code: str,
        request: Request,
        background_tasks: BackgroundTasks
    ) -> Tuple[Optional[str], Optional[int]]:
        """
        High-throughput redirect resolution:
        1. Query Redis cache first (<1ms)
        2. Query DB on cache miss
        3. Dispatch non-blocking analytics logging
        """
        client_ip = request.client.host if request.client else None
        user_agent = request.headers.get("user-agent")
        referrer = request.headers.get("referer")

        # 1. Fast Redis Cache Lookup
        cached_url = await cache_service.get_url(short_code)
        if cached_url:
            # Dispatch async click tracking
            stmt = select(ShortURL.id, ShortURL.expires_at, ShortURL.is_active).where(ShortURL.short_code == short_code)
            res = await db.execute(stmt)
            row = res.first()
            if row:
                url_id, expires_at, is_active = row
                if not is_active or (expires_at and expires_at <= datetime.utcnow()):
                    await cache_service.delete_url(short_code)
                    return None, status.HTTP_410_GONE
                
                background_tasks.add_task(
                    analytics_service.record_click_event,
                    url_id, short_code, client_ip, user_agent, referrer
                )
            return cached_url, status.HTTP_307_TEMPORARY_REDIRECT

        # 2. Database Lookup on Cache Miss
        stmt = select(ShortURL).where(ShortURL.short_code == short_code)
        res = await db.execute(stmt)
        url_obj = res.scalar_one_or_none()

        if not url_obj:
            return None, status.HTTP_404_NOT_FOUND

        if not url_obj.is_active:
            return None, status.HTTP_410_GONE

        if url_obj.expires_at and url_obj.expires_at <= datetime.utcnow():
            return None, status.HTTP_410_GONE

        # 3. Populate Redis Cache
        ttl = settings.DEFAULT_CACHE_TTL_SECONDS
        if url_obj.expires_at:
            delta = (url_obj.expires_at - datetime.utcnow()).total_seconds()
            ttl = max(1, int(delta))
        await cache_service.set_url(short_code, url_obj.original_url, ttl_seconds=ttl)

        # 4. Asynchronous Click Logging
        background_tasks.add_task(
            analytics_service.record_click_event,
            url_obj.id, short_code, client_ip, user_agent, referrer
        )

        return url_obj.original_url, status.HTTP_307_TEMPORARY_REDIRECT

    @staticmethod
    async def update_short_url(
        db: AsyncSession,
        short_code: str,
        payload: URLUpdate,
        current_user: User
    ) -> URLResponse:
        stmt = select(ShortURL).where(ShortURL.short_code == short_code)
        res = await db.execute(stmt)
        url_obj = res.scalar_one_or_none()

        if not url_obj:
            raise HTTPException(status_code=404, detail="Short URL not found")

        if url_obj.user_id != current_user.id and current_user.role != UserRole.ADMIN:
            raise HTTPException(status_code=403, detail="Not authorized to modify this link")

        if payload.is_active is not None:
            url_obj.is_active = payload.is_active
        if payload.expires_at is not None:
            url_obj.expires_at = payload.expires_at
        if payload.original_url is not None:
            url_obj.original_url = payload.original_url

        url_obj.updated_at = datetime.utcnow()
        await db.commit()
        await db.refresh(url_obj)

        if not url_obj.is_active or (url_obj.expires_at and url_obj.expires_at <= datetime.utcnow()):
            await cache_service.delete_url(short_code)
        else:
            ttl = settings.DEFAULT_CACHE_TTL_SECONDS
            if url_obj.expires_at:
                delta = (url_obj.expires_at - datetime.utcnow()).total_seconds()
                ttl = max(1, int(delta))
            await cache_service.set_url(short_code, url_obj.original_url, ttl_seconds=ttl)

        return URLService.format_url_response(url_obj)

    @staticmethod
    async def delete_short_url(
        db: AsyncSession,
        short_code: str,
        current_user: User
    ) -> bool:
        stmt = select(ShortURL).where(ShortURL.short_code == short_code)
        res = await db.execute(stmt)
        url_obj = res.scalar_one_or_none()

        if not url_obj:
            raise HTTPException(status_code=404, detail="Short URL not found")

        if url_obj.user_id != current_user.id and current_user.role != UserRole.ADMIN:
            raise HTTPException(status_code=403, detail="Not authorized to delete this link")

        await db.delete(url_obj)
        await db.commit()
        await cache_service.delete_url(short_code)
        return True

url_service = URLService()
