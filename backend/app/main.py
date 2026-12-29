"""FastAPI application factory, lifespan hooks, CORS, middleware, and router registration."""

import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import models
from app.config import get_settings
from app.database import SessionLocal, engine, wait_for_db
from app.logging_config import logger
from app.middleware.observability import ObservabilityMiddleware
from app.routers import analytics, api_keys, auth, health, redirect, urls
from app.routers import settings as settings_router
from app.services.auth import get_password_hash


def seed_admin_user() -> None:
    settings = get_settings()
    if not settings.ADMIN_SEED_ENABLED:
        return
    db = SessionLocal()
    try:
        admin_user = (
            db.query(models.User)
            .filter(models.User.username == settings.ADMIN_USERNAME)
            .first()
        )
        if not admin_user:
            admin = models.User(
                username=settings.ADMIN_USERNAME,
                email=settings.ADMIN_EMAIL,
                hashed_password=get_password_hash(settings.ADMIN_PASSWORD),
                role="admin",
            )
            db.add(admin)
            db.flush()
            db.add(models.UserSettings(user_id=admin.id))
            db.commit()
            logger.info(
                "Seeded default admin account",
                extra={"extra_fields": {"username": settings.ADMIN_USERNAME}},
            )
    except Exception as exc:
        db.rollback()
        logger.warning(
            "Admin seed skipped or failed",
            extra={"extra_fields": {"error": str(exc)}},
        )
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    wait_for_db()
    if settings.APP_ENV != "production":
        models.Base.metadata.create_all(bind=engine)
    seed_admin_user()

    worker_thread = None
    worker_instance = None
    if settings.EMBEDDED_WORKER:
        from app.worker import AnalyticsWorker

        worker_instance = AnalyticsWorker(consumer_name="embedded-worker")
        worker_thread = threading.Thread(target=worker_instance.run_forever, daemon=True)
        worker_thread.start()

    yield

    if worker_instance is not None:
        worker_instance.stop()
    if worker_thread is not None:
        worker_thread.join(timeout=3.0)


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description="Production-grade Distributed URL Shortener with Base62 encoding, Redis cache-aside, PostgreSQL persistence, and async Redis Streams analytics.",
        lifespan=lifespan,
    )

    application.add_middleware(ObservabilityMiddleware)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-API-Key", "X-Request-ID"],
    )

    # Register API and health routes BEFORE the catch-all /{short_code} redirect route
    application.include_router(health.router)
    application.include_router(auth.router)
    application.include_router(settings_router.router)
    application.include_router(api_keys.router)
    application.include_router(urls.router)
    application.include_router(analytics.router)
    application.include_router(redirect.router)

    return application


app = create_app()
