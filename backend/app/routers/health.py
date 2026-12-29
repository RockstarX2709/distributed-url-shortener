"""Health checks and observability metrics endpoints."""

from fastapi import APIRouter, Response, status
from fastapi.responses import PlainTextResponse

from app.config import get_settings
from app.database import check_db_health
from app.services.analytics import get_worker_health
from app.services.cache import cache
from app.services.metrics import metrics

router = APIRouter(tags=["Health & Observability"])


def _build_health_payload():
    settings = get_settings()
    db_health = check_db_health()
    redis_health = cache.check_health()
    worker_health = get_worker_health()

    if db_health["status"] != "healthy":
        overall = "unhealthy"
        code = status.HTTP_503_SERVICE_UNAVAILABLE
    elif redis_health["status"] != "healthy":
        overall = "degraded"
        code = status.HTTP_200_OK
    else:
        overall = "healthy"
        code = status.HTTP_200_OK

    return {
        "status": overall,
        "service": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "environment": settings.APP_ENV,
        "dependencies": {
            "database": db_health,
            "redis": redis_health,
            "worker": worker_health,
        },
    }, code


@router.get("/health")
@router.get("/api/health")
def health_check(response: Response):
    payload, code = _build_health_payload()
    response.status_code = code
    return payload


@router.get("/api/health/live")
def liveness():
    return {"status": "alive"}


@router.get("/api/health/ready")
def readiness(response: Response):
    db_health = check_db_health()
    if db_health["status"] != "healthy":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "not_ready", "database": db_health}
    return {"status": "ready", "database": db_health}


@router.get("/api/metrics")
def json_metrics():
    return metrics.snapshot()


@router.get("/metrics", response_class=PlainTextResponse)
def prometheus_metrics():
    return metrics.to_prometheus()
