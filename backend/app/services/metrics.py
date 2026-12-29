"""Thread-safe observability metrics collector for cache, redirects, HTTP requests, and workers."""

import math
import threading
import time
from collections import defaultdict, deque
from typing import Deque, Dict, List


class LatencyWindow:
    """Bounded sliding window of latency samples (ms) for percentile computation."""

    def __init__(self, maxlen: int = 2000):
        self._samples: Deque[float] = deque(maxlen=maxlen)
        self._count: int = 0
        self._sum: float = 0.0
        self._lock = threading.Lock()

    def observe(self, value_ms: float) -> None:
        with self._lock:
            self._samples.append(value_ms)
            self._count += 1
            self._sum += value_ms

    def summary(self) -> Dict[str, float]:
        with self._lock:
            if not self._samples:
                return {"count": self._count, "avg_ms": 0.0, "p50_ms": 0.0, "p95_ms": 0.0, "p99_ms": 0.0}
            ordered = sorted(self._samples)
            n = len(ordered)

            def pct(p: float) -> float:
                idx = min(n - 1, max(0, math.ceil((p / 100.0) * n) - 1))
                return round(ordered[idx], 3)

            return {
                "count": self._count,
                "avg_ms": round(self._sum / self._count, 3) if self._count else 0.0,
                "p50_ms": pct(50),
                "p95_ms": pct(95),
                "p99_ms": pct(99),
            }


class MetricsRegistry:
    """Central in-process metrics registry exposed via /api/metrics and /metrics."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._started_at = time.time()
        self._counters: Dict[str, int] = defaultdict(int)
        self._latencies: Dict[str, LatencyWindow] = {
            "cache_lookup_ms": LatencyWindow(),
            "db_lookup_ms": LatencyWindow(),
            "redirect_request_ms": LatencyWindow(),
            "http_request_ms": LatencyWindow(),
        }

    def inc(self, name: str, amount: int = 1) -> None:
        with self._lock:
            self._counters[name] += amount

    def observe_latency(self, name: str, value_ms: float) -> None:
        window = self._latencies.get(name)
        if window is None:
            with self._lock:
                window = self._latencies.setdefault(name, LatencyWindow())
        window.observe(value_ms)

    def reset(self) -> None:
        with self._lock:
            self._counters.clear()
            for key in list(self._latencies.keys()):
                self._latencies[key] = LatencyWindow()

    def snapshot(self) -> Dict[str, object]:
        with self._lock:
            counters = dict(self._counters)
        hits = counters.get("cache_hits", 0)
        misses = counters.get("cache_misses", 0)
        total_cache_lookups = hits + misses
        hit_ratio = round(hits / total_cache_lookups, 4) if total_cache_lookups > 0 else 0.0

        return {
            "uptime_seconds": round(time.time() - self._started_at, 2),
            "cache": {
                "hits": hits,
                "misses": misses,
                "negative_hits": counters.get("cache_negative_hits", 0),
                "errors": counters.get("cache_errors", 0),
                "db_fallbacks": counters.get("db_fallbacks", 0),
                "hit_ratio": hit_ratio,
                "latency": self._latencies["cache_lookup_ms"].summary(),
            },
            "redirects": {
                "total": counters.get("redirect_total", 0),
                "success": counters.get("redirect_success", 0),
                "not_found": counters.get("redirect_404", 0),
                "expired_or_disabled": counters.get("redirect_410", 0),
                "latency": self._latencies["redirect_request_ms"].summary(),
                "db_lookup_latency": self._latencies["db_lookup_ms"].summary(),
            },
            "analytics": {
                "stream_published": counters.get("analytics_stream_published", 0),
                "direct_db_fallback": counters.get("analytics_direct_db_fallback", 0),
                "worker_processed": counters.get("analytics_worker_processed", 0),
                "worker_dlq": counters.get("analytics_worker_dlq", 0),
            },
            "http": {
                "requests_total": counters.get("http_requests_total", 0),
                "errors_5xx": counters.get("http_errors_5xx", 0),
                "rate_limited_429": counters.get("rate_limited_429", 0),
                "latency": self._latencies["http_request_ms"].summary(),
            },
        }

    def to_prometheus(self) -> str:
        snap = self.snapshot()
        lines: List[str] = [
            "# HELP url_shortener_uptime_seconds Process uptime in seconds",
            "# TYPE url_shortener_uptime_seconds gauge",
            f"url_shortener_uptime_seconds {snap['uptime_seconds']}",
        ]
        with self._lock:
            counters = dict(self._counters)
        for key, val in sorted(counters.items()):
            metric_name = f"url_shortener_{key}_total"
            lines.append(f"# TYPE {metric_name} counter")
            lines.append(f"{metric_name} {val}")
        lines.append("# TYPE url_shortener_cache_hit_ratio gauge")
        lines.append(f"url_shortener_cache_hit_ratio {snap['cache']['hit_ratio']}")
        for lat_name, window in self._latencies.items():
            summary = window.summary()
            for stat_key in ("avg_ms", "p50_ms", "p95_ms", "p99_ms"):
                lines.append(
                    f'url_shortener_{lat_name}{{quantile="{stat_key}"}} {summary[stat_key]}'
                )
        return "\n".join(lines) + "\n"


metrics = MetricsRegistry()
