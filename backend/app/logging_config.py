import json
import logging
import sys
from datetime import datetime, timezone
from typing import Any, Dict

SENSITIVE_KEYS = {
    "password",
    "hashed_password",
    "token",
    "access_token",
    "authorization",
    "x-api-key",
    "api_key",
    "secret",
    "jwt_secret",
    "ip_address",
}


def redact_dict(data: Dict[str, Any]) -> Dict[str, Any]:
    """Redact sensitive fields before emitting structured logs."""
    sanitized: Dict[str, Any] = {}
    for k, v in data.items():
        if k.lower() in SENSITIVE_KEYS:
            sanitized[k] = "[REDACTED]"
        elif isinstance(v, dict):
            sanitized[k] = redact_dict(v)
        else:
            sanitized[k] = v
    return sanitized


class JsonFormatter(logging.Formatter):
    """Structured JSON formatter with automatic redaction."""

    def format(self, record: logging.LogRecord) -> str:
        payload: Dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        extra_fields = getattr(record, "extra_fields", None)
        if isinstance(extra_fields, dict):
            payload.update(redact_dict(extra_fields))
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> logging.Logger:
    root_logger = logging.getLogger()
    root_logger.setLevel(getattr(logging, level.upper(), logging.INFO))

    # Clear existing handlers to avoid duplicate logs under uvicorn reload
    root_logger.handlers.clear()

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root_logger.addHandler(handler)

    # Suppress noisy access logs if desired; keep structured middleware logs
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    return logging.getLogger("url_shortener")


logger = configure_logging()
