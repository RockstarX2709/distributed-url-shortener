"""Pure-ASGI HTTP observability, request ID propagation, security headers, and structured logging."""

import time
import uuid
from typing import Any, MutableMapping

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import get_settings
from app.logging_config import logger
from app.services.metrics import metrics


class ObservabilityMiddleware:
    """Zero-overhead pure ASGI middleware (avoids BaseHTTPMiddleware body buffering)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers") or [])
        req_id_bytes = headers.get(b"x-request-id")
        request_id = req_id_bytes.decode("latin-1") if req_id_bytes else uuid.uuid4().hex
        path: str = scope.get("path", "/")
        method: str = scope.get("method", "GET")
        start = time.perf_counter()
        status_code = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                raw_headers = list(message.get("headers") or [])
                extra_headers = [
                    (b"x-request-id", request_id.encode("latin-1")),
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    (b"referrer-policy", b"strict-origin-when-cross-origin"),
                ]
                state: MutableMapping[str, Any] = scope.get("state") or {}
                rl_headers = state.get("rate_limit_headers")
                if isinstance(rl_headers, dict):
                    existing = {k.lower() for k, _ in raw_headers}
                    for hk, hv in rl_headers.items():
                        hk_b = hk.lower().encode("latin-1")
                        if hk_b not in existing:
                            extra_headers.append((hk_b, str(hv).encode("latin-1")))
                message["headers"] = raw_headers + extra_headers
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception as exc:
            duration_ms = round((time.perf_counter() - start) * 1000, 3)
            metrics.inc("http_requests_total")
            metrics.inc("http_errors_5xx")
            metrics.observe_latency("http_request_ms", duration_ms)
            logger.error(
                "Unhandled request exception",
                extra={
                    "extra_fields": {
                        "request_id": request_id,
                        "method": method,
                        "path": path,
                        "latency_ms": duration_ms,
                        "error": str(exc),
                    }
                },
            )
            raise

        duration_ms = round((time.perf_counter() - start) * 1000, 3)
        metrics.inc("http_requests_total")
        if status_code >= 500:
            metrics.inc("http_errors_5xx")
        metrics.observe_latency("http_request_ms", duration_ms)

        # Log API calls and all non-30x errors; skip high-volume 30x redirect stdout logs unless DEBUG
        settings = get_settings()
        is_redirect_ok = status_code in (301, 302, 307, 308) and not path.startswith("/api")
        if settings.DEBUG or not is_redirect_ok or status_code >= 400:
            if not path.startswith("/metrics"):
                logger.info(
                    "http_request",
                    extra={
                        "extra_fields": {
                            "request_id": request_id,
                            "method": method,
                            "path": path,
                            "status_code": status_code,
                            "latency_ms": duration_ms,
                        }
                    },
                )
