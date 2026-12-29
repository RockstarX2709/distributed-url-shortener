"""Reproducible performance benchmark suite for Distributed URL Shortener.

Measures:
- URL creation throughput under concurrency
- Redirect throughput & latency (RPS, avg, P50, P95, P99, error rate) with Redis Cache Hits
- Redirect throughput & latency on Redis Cache Misses
- Redirect throughput & latency in DB-only fallback mode (Redis flushed/disabled)
- Analytics worker stream-to-PostgreSQL ingestion throughput
- Cache hit ratio, DB lookup latency, and backend CPU/memory usage
"""

import argparse
import asyncio
import json
import math
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
import psutil
import redis


def percentile(sorted_vals: List[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, math.ceil((p / 100.0) * len(sorted_vals)) - 1))
    return round(sorted_vals[idx], 3)


def summarize_latencies(latencies_ms: List[float], elapsed_s: float, errors: int) -> Dict[str, Any]:
    ordered = sorted(latencies_ms)
    total = len(latencies_ms) + errors
    rps = round(total / elapsed_s, 2) if elapsed_s > 0 else 0.0
    return {
        "requests": total,
        "successes": len(latencies_ms),
        "errors": errors,
        "error_rate_pct": round((errors / total) * 100, 3) if total else 0.0,
        "elapsed_s": round(elapsed_s, 3),
        "rps": rps,
        "avg_ms": round(statistics.mean(ordered), 3) if ordered else 0.0,
        "p50_ms": percentile(ordered, 50),
        "p95_ms": percentile(ordered, 95),
        "p99_ms": percentile(ordered, 99),
    }


def sample_process_resources(match_substr: str = "uvicorn") -> Dict[str, Any]:
    cpu_pct = 0.0
    rss_mb = 0.0
    matched = 0
    for proc in psutil.process_iter(["pid", "name", "cmdline", "memory_info"]):
        try:
            cmd = " ".join(proc.info.get("cmdline") or [])
            if match_substr in cmd:
                matched += 1
                cpu_pct += proc.cpu_percent(interval=0.1)
                rss_mb += proc.info["memory_info"].rss / (1024 * 1024)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return {
        "matched_processes": matched,
        "cpu_percent": round(cpu_pct, 2),
        "memory_rss_mb": round(rss_mb, 2),
    }


async def run_concurrent_requests(
    client: httpx.AsyncClient,
    total_requests: int,
    concurrency: int,
    request_fn,
) -> Dict[str, Any]:
    sem = asyncio.Semaphore(concurrency)
    latencies_ms: List[float] = []
    errors = 0

    async def one(idx: int) -> None:
        nonlocal errors
        async with sem:
            start = time.perf_counter()
            try:
                ok = await request_fn(client, idx)
                elapsed_ms = (time.perf_counter() - start) * 1000
                if ok:
                    latencies_ms.append(elapsed_ms)
                else:
                    errors += 1
            except Exception:
                errors += 1

    t0 = time.perf_counter()
    await asyncio.gather(*(one(i) for i in range(total_requests)))
    elapsed_s = time.perf_counter() - t0
    return summarize_latencies(latencies_ms, elapsed_s, errors)


async def run_benchmarks(
    base_url: str,
    redis_url: str,
    username: str,
    password: str,
    requests_per_level: int,
    concurrencies: List[int],
    output_path: Path,
) -> None:
    r_client = redis.Redis.from_url(redis_url, decode_responses=True)
    limits = httpx.Limits(max_connections=max(concurrencies) + 20, max_keepalive_connections=max(concurrencies))

    async with httpx.AsyncClient(base_url=base_url, limits=limits, timeout=15.0) as client:
        # 1. Authenticate
        login_res = await client.post("/api/auth/login", json={"username": username, "password": password})
        login_res.raise_for_status()
        token = login_res.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        # 2. Benchmark URL Creation Throughput
        created_codes: List[str] = []

        async def create_one(c: httpx.AsyncClient, idx: int) -> bool:
            resp = await c.post(
                "/api/urls",
                json={"long_url": f"https://example.com/bench/{int(time.time())}/{idx}"},
                headers=headers,
            )
            if resp.status_code == 201:
                created_codes.append(resp.json()["short_code"])
                return True
            return False

        creation_result = await run_concurrent_requests(
            client, total_requests=200, concurrency=20, request_fn=create_one
        )
        assert created_codes, "No URLs were created for redirect benchmark"

        # Warm one hot key + list of keys
        hot_code = created_codes[0]
        await client.get(f"/{hot_code}", follow_redirects=False)

        # 3. Redirect Cache Hit Benchmarks across concurrency levels
        cache_hit_results: Dict[str, Any] = {}
        for conc in concurrencies:
            async def hit_fn(c: httpx.AsyncClient, idx: int) -> bool:
                code = created_codes[idx % min(len(created_codes), 20)]
                resp = await c.get(f"/{code}", follow_redirects=False)
                return resp.status_code in (301, 302, 307, 308)

            res = await run_concurrent_requests(client, requests_per_level, conc, hit_fn)
            res["resources"] = sample_process_resources("uvicorn")
            cache_hit_results[f"concurrency_{conc}"] = res

        # 4. Redirect Cache Miss Benchmark (flush url keys first, hit distinct codes once)
        for code in created_codes:
            r_client.delete(f"url:v1:{code}")

        async def miss_fn(c: httpx.AsyncClient, idx: int) -> bool:
            code = created_codes[idx % len(created_codes)]
            resp = await c.get(f"/{code}", follow_redirects=False)
            return resp.status_code in (301, 302, 307, 308)

        cache_miss_result = await run_concurrent_requests(
            client, total_requests=len(created_codes), concurrency=20, request_fn=miss_fn
        )

        # 5. DB-Only / No-Cache Redirect Comparison (delete cache key before each lookup via distinct keys or flushed Redis)
        # Note: To compare DB-only lookup latency fairly without modifying server code, we flush each key right before requesting it.
        db_only_results: Dict[str, Any] = {}
        for conc in concurrencies:
            async def db_lookup_fn(c: httpx.AsyncClient, idx: int) -> bool:
                code = created_codes[idx % len(created_codes)]
                r_client.delete(f"url:v1:{code}")
                resp = await c.get(f"/{code}", follow_redirects=False)
                return resp.status_code in (301, 302, 307, 308)

            res = await run_concurrent_requests(client, min(requests_per_level, 400), conc, db_lookup_fn)
            res["resources"] = sample_process_resources("uvicorn")
            db_only_results[f"concurrency_{conc}"] = res

        metrics_snapshot = (await client.get("/api/metrics")).json()
        health_snapshot = (await client.get("/api/health")).json()

    # 6. Measure Analytics Worker Stream-to-PostgreSQL Ingestion Throughput
    worker_throughput: Dict[str, Any] = {"drained_events": 0, "elapsed_s": 0.0, "events_per_sec": 0.0}
    try:
        import sys
        backend_dir = Path(__file__).resolve().parent.parent / "backend"
        if str(backend_dir) not in sys.path:
            sys.path.insert(0, str(backend_dir))
        from app.worker import AnalyticsWorker

        worker = AnalyticsWorker(consumer_name="benchmark-worker")
        worker.ensure_consumer_group()
        t_w0 = time.perf_counter()
        total_drained = 0
        while True:
            batch_count = worker.run_once(block_ms=50, count=200)
            total_drained += batch_count
            if batch_count == 0:
                break
        w_elapsed = time.perf_counter() - t_w0
        worker_throughput = {
            "drained_events": total_drained,
            "elapsed_s": round(w_elapsed, 3),
            "events_per_sec": round(total_drained / w_elapsed, 2) if w_elapsed > 0 else 0.0,
        }
    except Exception as exc:
        worker_throughput["error"] = str(exc)

    report = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "base_url": base_url,
        "requests_per_level": requests_per_level,
        "concurrencies": concurrencies,
        "url_creation_concurrency_20": creation_result,
        "redirect_redis_cache_hit": cache_hit_results,
        "redirect_cache_miss_warmup": cache_miss_result,
        "redirect_db_fallback_uncached": db_only_results,
        "analytics_worker_throughput": worker_throughput,
        "server_metrics_snapshot": metrics_snapshot,
        "server_health": health_snapshot,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description="Distributed URL Shortener Benchmark")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--redis-url", default="redis://127.0.0.1:6379/0")
    parser.add_argument("--username", default="admin")
    parser.add_argument("--password", default="admin_secure_pass")
    parser.add_argument("--requests", type=int, default=1000)
    parser.add_argument("--concurrencies", nargs="+", type=int, default=[10, 50, 100])
    parser.add_argument("--output", default="benchmarks/results.json")
    args = parser.parse_args()

    asyncio.run(
        run_benchmarks(
            base_url=args.base_url,
            redis_url=args.redis_url,
            username=args.username,
            password=args.password,
            requests_per_level=args.requests,
            concurrencies=args.concurrencies,
            output_path=Path(args.output),
        )
    )


if __name__ == "__main__":
    main()
