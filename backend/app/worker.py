"""Distributed Redis Stream analytics worker with consumer groups, retries, and DLQ."""

import os
import signal
import socket
import time
from datetime import datetime, timezone
from typing import Dict, List, Tuple

import redis
from redis.exceptions import RedisError, ResponseError

from app.config import get_settings
from app.database import SessionLocal, wait_for_db
from app.logging_config import logger
from app.services.analytics import persist_click_batch
from app.services.metrics import metrics


class AnalyticsWorker:
    """Consumes click events from Redis Streams and persists idempotent batches to PostgreSQL."""

    def __init__(self, consumer_name: str | None = None) -> None:
        self.settings = get_settings()
        self.consumer_name = consumer_name or f"{socket.gethostname()}-{os.getpid()}"
        self.running = True
        self.redis = redis.Redis.from_url(
            self.settings.REDIS_URL,
            decode_responses=True,
            socket_timeout=5.0,
            socket_connect_timeout=2.0,
            health_check_interval=30,
        )
        self._retry_counts: Dict[str, int] = {}

    def ensure_consumer_group(self) -> None:
        try:
            self.redis.xgroup_create(
                name=self.settings.ANALYTICS_STREAM_KEY,
                groupname=self.settings.ANALYTICS_CONSUMER_GROUP,
                id="0",
                mkstream=True,
            )
            logger.info(
                "Created Redis consumer group",
                extra={
                    "extra_fields": {
                        "stream": self.settings.ANALYTICS_STREAM_KEY,
                        "group": self.settings.ANALYTICS_CONSUMER_GROUP,
                    }
                },
            )
        except ResponseError as exc:
            if "BUSYGROUP" not in str(exc):
                raise

    def publish_heartbeat(self) -> None:
        try:
            self.redis.set(
                f"worker:heartbeat:{self.consumer_name}",
                datetime.now(timezone.utc).isoformat(),
                ex=30,
            )
        except RedisError:
            pass

    def _move_to_dlq(self, msg_id: str, fields: Dict[str, str], error: str) -> None:
        payload = dict(fields)
        payload["original_stream_id"] = msg_id
        payload["error"] = error[:500]
        payload["failed_at"] = datetime.now(timezone.utc).isoformat()
        try:
            self.redis.xadd(
                self.settings.ANALYTICS_DLQ_KEY,
                payload,
                maxlen=10000,
                approximate=True,
            )
            self.redis.xack(
                self.settings.ANALYTICS_STREAM_KEY,
                self.settings.ANALYTICS_CONSUMER_GROUP,
                msg_id,
            )
            metrics.inc("analytics_worker_dlq")
        except RedisError as exc:
            logger.error("Failed to push message to DLQ", extra={"extra_fields": {"error": str(exc)}})

    def process_messages(self, messages: List[Tuple[str, Dict[str, str]]]) -> int:
        if not messages:
            return 0

        events = [fields for _, fields in messages]
        msg_ids = [msg_id for msg_id, _ in messages]

        db = SessionLocal()
        try:
            inserted = persist_click_batch(db, events)
            self.redis.xack(
                self.settings.ANALYTICS_STREAM_KEY,
                self.settings.ANALYTICS_CONSUMER_GROUP,
                *msg_ids,
            )
            for mid in msg_ids:
                self._retry_counts.pop(mid, None)
            metrics.inc("analytics_worker_processed", len(messages))
            return inserted
        except Exception as exc:
            db.rollback()
            logger.error(
                "Batch analytics persistence failed; evaluating retries",
                extra={"extra_fields": {"error": str(exc), "batch_size": len(messages)}},
            )
            # Fall back to item-by-item retry / DLQ so one poison record never blocks healthy ones
            for msg_id, fields in messages:
                retries = self._retry_counts.get(msg_id, 0) + 1
                self._retry_counts[msg_id] = retries
                if retries >= self.settings.ANALYTICS_MAX_RETRIES:
                    self._move_to_dlq(msg_id, fields, str(exc))
                    self._retry_counts.pop(msg_id, None)
                else:
                    try:
                        single_db = SessionLocal()
                        persist_click_batch(single_db, [fields])
                        single_db.close()
                        self.redis.xack(
                            self.settings.ANALYTICS_STREAM_KEY,
                            self.settings.ANALYTICS_CONSUMER_GROUP,
                            msg_id,
                        )
                        self._retry_counts.pop(msg_id, None)
                        metrics.inc("analytics_worker_processed")
                    except Exception as inner_exc:
                        logger.warning(
                            "Single message retry failed",
                            extra={
                                "extra_fields": {
                                    "msg_id": msg_id,
                                    "retry": retries,
                                    "error": str(inner_exc),
                                }
                            },
                        )
            return 0
        finally:
            db.close()

    def reclaim_stale_messages(self) -> int:
        """Reclaim unacknowledged messages stuck in crashed consumers (> 30s idle)."""
        try:
            result = self.redis.xautoclaim(
                name=self.settings.ANALYTICS_STREAM_KEY,
                groupname=self.settings.ANALYTICS_CONSUMER_GROUP,
                consumername=self.consumer_name,
                min_idle_time=30000,
                start_id="0-0",
                count=100,
            )
            claimed = result[1] if isinstance(result, (list, tuple)) and len(result) > 1 else []
            if claimed:
                return self.process_messages(claimed)
        except RedisError:
            pass
        return 0

    def run_once(self, block_ms: int = 1000, count: int = 100) -> int:
        self.publish_heartbeat()
        streams = self.redis.xreadgroup(
            groupname=self.settings.ANALYTICS_CONSUMER_GROUP,
            consumername=self.consumer_name,
            streams={self.settings.ANALYTICS_STREAM_KEY: ">"},
            count=count,
            block=block_ms,
        )
        processed = 0
        for _, messages in streams or []:
            processed += self.process_messages(messages)
        self.reclaim_stale_messages()
        return processed

    def run_forever(self) -> None:
        wait_for_db()
        while self.running:
            try:
                self.ensure_consumer_group()
                logger.info(
                    "Analytics worker started",
                    extra={"extra_fields": {"consumer": self.consumer_name}},
                )
                while self.running:
                    self.run_once(block_ms=1000, count=100)
            except RedisError as exc:
                logger.warning(
                    "Worker lost Redis connection; retrying in 2s",
                    extra={"extra_fields": {"error": str(exc)}},
                )
                time.sleep(2.0)
            except Exception as exc:
                logger.error(
                    "Unexpected worker error; retrying in 2s",
                    extra={"extra_fields": {"error": str(exc)}},
                )
                time.sleep(2.0)

    def stop(self, *_args) -> None:
        logger.info("Shutting down analytics worker gracefully")
        self.running = False


def main() -> None:
    worker = AnalyticsWorker()
    signal.signal(signal.SIGTERM, worker.stop)
    signal.signal(signal.SIGINT, worker.stop)
    worker.run_forever()


if __name__ == "__main__":
    main()
