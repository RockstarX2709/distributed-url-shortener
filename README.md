# ShortScale — Distributed URL Shortener Platform

A production-grade, horizontally scalable URL shortening and click analytics platform built with **FastAPI**, **PostgreSQL**, **Redis (Cache-Aside + Streams + HyperLogLog)**, **SQLAlchemy 2.0 + Alembic**, **React + TypeScript + Vite + Tailwind CSS**, **Docker Compose**, and **GitHub Actions**.

---

## Table of Contents

- [Features](#features)
- [Technology Stack](#technology-stack)
- [System Architecture](#system-architecture)
- [Database Schema (ER Diagram)](#database-schema-er-diagram)
- [URL Generation Engine](#url-generation-engine)
- [Redirection & Redis Cache Architecture](#redirection--redis-cache-architecture)
- [Distributed Analytics & Delivery Guarantees](#distributed-analytics--delivery-guarantees)
- [Security Engineering](#security-engineering)
- [REST API Reference](#rest-api-reference)
- [Quick Start (Docker Compose)](#quick-start-docker-compose)
- [Local Development Setup](#local-development-setup)
- [Automated Testing](#automated-testing)
- [Performance & Benchmarking](#performance--benchmarking)
- [Application Screenshots](#application-screenshots)
- [Design Trade-Offs & Known Limitations](#design-trade-offs--known-limitations)

---

## Features

- **Collision-Safe Base62 URL Generation**: PostgreSQL monotonic sequence (`short_code_id_seq`) combined with a bijective affine permutation over $62^6 = 56.8\text{B}$ codes plus database `UNIQUE` partial index enforcement.
- **Custom Aliases & Link Lifecycle**: Reserve 3–32 character aliases, configure HTTP redirect status (`301`, `302`, `307`, `308`), set link expirations, edit destinations, enable/disable links, and soft-delete with immediate cache invalidation.
- **High-Performance Redirect Engine**: Zero DB session allocation on Redis cache hits, stampede-prevention locks on cache misses, negative caching for unknown slugs, and automatic circuit-breaker fallback to PostgreSQL during Redis outages.
- **Distributed Async Analytics**: Non-blocking click publishing to Redis Streams (`analytics:clicks`), consumed by dedicated worker replicas using Consumer Groups, idempotent PostgreSQL batch upserts (`ON CONFLICT (event_id) DO NOTHING`), retries, and a Dead-Letter Queue (`analytics:clicks:dlq`).
- **Privacy-Preserving Telemetry**: Raw IP addresses are never persisted or logged; unique visitors are approximated via daily salted HMAC-SHA256 visitor hashes and Redis HyperLogLog.
- **Authentication, RBAC & Scoped API Keys**: `bcrypt`-hashed passwords, `HS256` JWT tokens, `admin`/`user` RBAC, and `HMAC-SHA256` hashed API keys (`X-API-Key` or `Bearer dus_...`) with expiration and revocation.
- **Observability & Rate Limiting**: Distributed Redis fixed-window rate limiting with local in-memory fallback, structured JSON logging with secret redaction, `/health` + `/api/health/ready`, JSON `/api/metrics`, and Prometheus `/metrics`.
- **SaaS Dashboard**: 9-page React + TypeScript application covering Landing, Auth, Dashboard, Create URL, My URLs, URL Details, Analytics & Telemetry, API Key Management, and Account Settings.

---

## Technology Stack

| Layer | Technology |
| --- | --- |
| **API & Redirect Service** | Python 3.12, FastAPI, Uvicorn (`uvloop` + `httptools`), Pydantic v2 |
| **Persistence & Migrations** | PostgreSQL 15, SQLAlchemy 2.0, `psycopg2`, Alembic |
| **Caching & Streaming** | Redis 7 (Cache-Aside, Distributed Locks, HyperLogLog, Streams, Rate Limiting) |
| **Frontend** | React 18, TypeScript, Vite, Tailwind CSS, Recharts, Lucide Icons |
| **Testing & Quality** | `pytest`, `httpx`, `ruff`, `tsc --noEmit` |
| **Infrastructure & CI/CD** | Docker, Docker Compose, Nginx, GitHub Actions |

---

## System Architecture

```mermaid
flowchart LR
    Client["Client / Browser / API Consumer"] -->|"HTTP/HTTPS"| Nginx["Nginx / Vite Proxy"]
    Nginx -->|"/api/*, /health, /metrics"| API["FastAPI Backend Instances (Stateless)"]
    Client -->|"GET /{short_code}"| API

    API -->|"1. Cache Lookup / Lock / HLL / Rate Limit"| Redis[("Redis 7\nCache + Streams + HLL")]
    API -->|"2. Cache Miss / Circuit-Breaker Fallback / CRUD"| PG[("PostgreSQL 15\nPrimary Persistence")]
    API -->|"3. XADD analytics:clicks"| Redis

    Redis -->|"XREADGROUP analytics_workers"| Worker["Analytics Worker Replicas"]
    Worker -->|"Idempotent Batch INSERT (ON CONFLICT DO NOTHING)"| PG
    Worker -->|"Poison Events (max retries)"| DLQ[("Redis DLQ\nanalytics:clicks:dlq")]
```

### Redirect & Cache-Aside Flow

```mermaid
sequenceDiagram
    participant C as Client
    participant R as Redirect Router
    participant RC as Redis Cache
    participant DB as PostgreSQL
    participant RS as Redis Stream / Worker

    C->>R: GET /{short_code}
    R->>RC: GET url:v1:{short_code}
    alt Cache Hit (valid & unexpired)
        RC-->>R: Cached URL payload
        R->>RC: Pipeline: PFADD HLL + XADD analytics:clicks
        R-->>C: 301/302/307/308 RedirectResponse (0 DB queries)
    else Cache Miss
        RC-->>R: nil
        R->>RC: SET lock:url:{short_code} NX EX 2
        R->>DB: SELECT * FROM url_mappings WHERE short_code = ? AND deleted_at IS NULL
        alt Found & Active & Unexpired
            DB-->>R: URLMap row
            R->>RC: SET url:v1:{short_code} EX ttl
            R->>RC: Pipeline: PFADD HLL + XADD analytics:clicks
            R-->>C: 301/302/307/308 RedirectResponse
        else Expired or Disabled
            R-->>C: 410 Gone
        else Not Found
            R->>RC: SET negative sentinel (15s TTL)
            R-->>C: 404 Not Found
        end
        R->>RC: Release lock
    else Redis Unavailable (Circuit Breaker Open)
        R->>DB: Direct fallback query
        R->>DB: BackgroundTask direct idempotent click insert
        R-->>C: 301/302/307/308 RedirectResponse
    end
```

---

## Database Schema (ER Diagram)

```mermaid
erDiagram
    users ||--o| user_settings : has
    users ||--o{ api_keys : owns
    users ||--o{ url_mappings : creates
    url_mappings ||--o{ click_analytics : records

    users {
        int id PK
        varchar username UK
        varchar email UK
        varchar hashed_password
        varchar role
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }

    user_settings {
        int id PK
        int user_id FK
        int default_redirect_type
        int default_expiration_minutes
        int analytics_retention_days
        varchar timezone
        boolean email_notifications
    }

    api_keys {
        int id PK
        int user_id FK
        varchar name
        varchar key_prefix
        varchar key_hash UK
        varchar scopes
        boolean is_active
        timestamptz last_used_at
        timestamptz expires_at
        timestamptz revoked_at
    }

    url_mappings {
        bigint id PK
        text long_url
        varchar short_code
        boolean is_custom_alias
        int redirect_type
        varchar title
        int created_by FK
        timestamptz expires_at
        boolean is_active
        bigint click_count
        timestamptz last_clicked_at
        timestamptz created_at
        timestamptz deleted_at
    }

    click_analytics {
        bigint id PK
        varchar event_id UK
        bigint url_map_id FK
        timestamptz clicked_at
        varchar visitor_hash
        varchar referrer_domain
        varchar device_category
        varchar browser_category
        varchar os_category
        varchar country_code
    }
```

Key indexing decisions in PostgreSQL:
- **Partial unique index** `uq_url_mappings_active_short_code` on `(short_code) WHERE deleted_at IS NULL` allows custom aliases to be cleanly reused after soft deletion while guaranteeing database-level uniqueness under concurrency.
- **Composite indexes** `(created_by, created_at)` and `(is_active, expires_at)` optimize paginated user dashboards and expiration scans.
- **Analytics indexes** `(url_map_id, clicked_at)` and `(url_map_id, visitor_hash)` optimize time-series and distinct-visitor queries.

---

## URL Generation Engine

1. **Sequence Allocation**: PostgreSQL sequence `short_code_id_seq` (starting at `1,000,000`) provides lock-free, globally unique 64-bit IDs across all backend workers.
2. **Bijective Permutation**: For the first $M = 62^6 = 56,800,235,584$ sequence IDs, we apply the affine permutation:
   $$f(n) = (n \cdot 34987654321 + 19283746501) \bmod 62^6$$
   Because $\gcd(34987654321, 62^6) = 1$, $f(n)$ is strictly bijective (zero collisions) while scrambling sequential IDs so generated slugs are non-predictable.
3. **Base62 Encoding**: Encoded with `[0-9a-zA-Z]` padded to 6 characters (7+ characters once $n \ge 62^6$).
4. **Custom Alias Collision Safety**: Custom aliases are validated against `^[a-zA-Z0-9_-]{3,32}$` and reserved route names (`api`, `health`, `metrics`, `docs`, `admin`, etc.). Concurrent alias races are caught via PostgreSQL `IntegrityError` and mapped to `409 Conflict`; auto-generated codes colliding with an earlier custom alias retry inside a savepoint (`db.begin_nested()`).

---

## Redirection & Redis Cache Architecture

- **Cache-Aside with Bounded TTL**: URL records are serialized under `url:v1:{short_code}` with TTL $\min(\text{3600s}, \text{remaining\_expiration\_seconds})$.
- **Zero-Stale Invalidation**: Every `PATCH`, status toggle, or `DELETE` commits the PostgreSQL transaction and immediately deletes/re-syncs the Redis key. Cached records also embed `expires_at` and `is_active` so expired links are rejected even before TTL eviction.
- **Stampede Prevention**: On cache miss, the first request acquires a 2-second distributed lock (`SET lock:url:{code} <token> NX EX 2`). Concurrent miss requests pause briefly (`15ms`) and re-read the warmed cache before touching PostgreSQL.
- **Negative Caching**: Non-existent slugs are cached as `__NOT_FOUND__` for 15 seconds to mitigate brute-force enumeration / cache penetration; creating a matching custom alias overwrites the sentinel immediately.
- **Circuit Breaker & PostgreSQL Failover**: Socket timeouts (`0.5s`) and connection errors trip a 5-second circuit breaker, routing redirects directly to PostgreSQL without per-request timeout penalties and auto-recovering once Redis returns.

---

## Distributed Analytics & Delivery Guarantees

- **Delivery Guarantee**: **At-least-once stream delivery with idempotent persistence**. Click events are assigned a UUID `event_id` and published via Redis `XADD`. Worker replicas read via `XREADGROUP`, reclaim crashed consumer messages via `XAUTOCLAIM` (>30s idle), and persist batches with `INSERT ... ON CONFLICT (event_id) DO NOTHING RETURNING url_map_id`. Only newly inserted rows increment `url_mappings.click_count`.
- **Retry & Dead-Letter Queue**: Transient batch failures fall back to per-event retries (up to `ANALYTICS_MAX_RETRIES=3`), routing unrecoverable poison records to `analytics:clicks:dlq` and `XACK`ing them so healthy events are never blocked.
- **Redis Outage Fallback**: If `XADD` fails, redirects fall back to FastAPI `BackgroundTasks` to execute the same idempotent DB insert directly.
- **Privacy**: Raw client IP addresses are never stored in PostgreSQL or emitted in logs. Visitor identifiers are computed as `HMAC-SHA256(ANALYTICS_SALT, "{YYYY-MM-DD}:{ip}:{user_agent}")`, rotating daily, with approximate unique counts tracked via Redis HyperLogLog (`~0.81%` standard error) and PostgreSQL `COUNT(DISTINCT visitor_hash)`.

---

## Security Engineering

- **Authentication**: `bcrypt` password hashing (cost 12) and `HS256` JWT bearer tokens.
- **API Keys**: Prefixed keys (`dus_live_...` / `dus_dev_...`) stored as `key_prefix` + `HMAC-SHA256(API_KEY_PEPPER, key)`. Plaintext keys are returned once at creation and compared in constant time via `hmac.compare_digest`.
- **URL Validation & SSRF Defense**: Strictly enforces `http://` and `https://` schemes; rejects `javascript:`, `data:`, `vbscript:`, `file:`, embedded credentials, whitespace/control chars, private/loopback/link-local literal IPs, `.local`/`.internal` hosts, and self-redirect loops.
- **Rate Limiting**: Distributed Redis fixed-window limits (`auth`: 30/min, `write`: 120/min, `read`: 300/min, `redirect`: 1200/min) with an automatic per-process sliding-window fallback if Redis is down.
- **HTTP Hardening**: Explicit CORS origins, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, and structured JSON logs that redact `password`, `token`, `authorization`, `x-api-key`, and `ip_address`.

---

## REST API Reference

Interactive OpenAPI/Swagger documentation is available at `http://localhost:8000/docs`.

| Method | Endpoint | Auth | Description |
| --- | --- | --- | --- |
| `POST` | `/api/auth/register` | Public | Register a new user account (`201`) |
| `POST` | `/api/auth/login` | Public | Authenticate with username or email (`200` JWT) |
| `POST` | `/api/auth/token` | Public | OAuth2 password form token endpoint |
| `GET` | `/api/auth/me` | JWT / Key | Fetch current authenticated user |
| `POST` | `/api/urls` | JWT / Key | Create short URL (Base62 or custom alias) |
| `GET` | `/api/urls` | JWT / Key | Paginated, searchable, filterable, sortable URL list |
| `GET` | `/api/urls/{short_code}` | JWT / Key | Retrieve URL metadata (owner/admin only) |
| `PATCH` | `/api/urls/{short_code}` | JWT / Key | Update URL/title/expiration/redirect type + invalidate cache |
| `PATCH` | `/api/urls/{short_code}/status` | JWT / Key | Enable or disable URL + invalidate cache |
| `DELETE` | `/api/urls/{short_code}` | JWT / Key | Soft-delete URL + invalidate cache |
| `GET` | `/api/urls/{short_code}/analytics` | JWT / Key | Click history, time series, referrers, device/browser/OS stats |
| `GET` | `/api/analytics/overview` | JWT / Key | User dashboard summary, top links, trends, recent activity |
| `GET` | `/api/admin/analytics` | Admin | System-wide metrics, Redis/DB/Worker telemetry |
| `POST` | `/api/keys` | JWT / Key | Generate scoped API key (plaintext shown once) |
| `GET` | `/api/keys` | JWT / Key | List user API keys (prefixes & metadata only) |
| `DELETE` | `/api/keys/{key_id}` | JWT / Key | Revoke API key |
| `GET` / `PATCH` | `/api/settings` | JWT / Key | Read or update user defaults & retention |
| `GET` | `/health`, `/api/health` | Public | Dependency health (PostgreSQL, Redis, Worker) |
| `GET` | `/api/metrics`, `/metrics` | Public | JSON & Prometheus observability metrics |
| `GET` | `/{short_code}` | Public | High-performance redirect (`301`/`302`/`307`/`308`, `404`, `410`) |

---

## Quick Start (Docker Compose)

```bash
cp .env.example .env
docker compose up --build -d
```

Services started:
- **Frontend**: [http://localhost:3000](http://localhost:3000)
- **Backend API & Swagger Docs**: [http://localhost:8000/docs](http://localhost:8000/docs)
- **Health Check**: [http://localhost:8000/api/health](http://localhost:8000/api/health)
- **Analytics Worker**: Background Redis Streams consumer (`url_shortener_worker`)
- **PostgreSQL 15** (`5432`) & **Redis 7** (`6379`) with persistent volumes and health checks.

Default seeded admin credentials for local development: `admin` / `admin_secure_pass` (disable via `ADMIN_SEED_ENABLED=false` in production).

---

## Local Development Setup

### Backend & Worker
```bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Configure .env (PostgreSQL & Redis URLs) and run migrations
alembic upgrade head

# Terminal 1: API server
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2: Analytics worker
python -m app.worker
```

### Frontend
```bash
cd frontend
npm install
npm run dev
```

---

## Automated Testing

Integration and unit tests run against real PostgreSQL (`url_shortener_test`) and Redis (DB `15`):

```bash
cd backend
ruff check app alembic tests main.py
pytest -v
```

Test coverage (`37` tests passing):
- Registration, login (username/email), JWT validation, and `/api/auth/me`
- Base62 bijective permutation uniqueness across 5,000 IDs, custom alias rules, and SSRF/XSS URL validation
- Concurrent URL creation (20 parallel workers) and custom alias race condition handling (8 parallel workers -> 1x `201`, 7x `409`)
- Redirect `301`/`302`/`307`/`308`, cache hit/miss/invalidation on update/disable/delete, expired `410`, deleted `404`
- Live Redis outage fallback to PostgreSQL for both redirects and click event persistence
- Redis Streams worker batch ingestion, `event_id` idempotency replay check, and DLQ routing for poison events
- Hashed API key auth (`X-API-Key`), revocation, user settings inheritance, and distributed rate limiting (`429`)

---

## Performance & Benchmarking

Run the reproducible benchmark script (`benchmarks/benchmark.py`) with `RATE_LIMIT_ENABLED=false`:

```bash
python benchmarks/benchmark.py --base-url http://127.0.0.1:8010 --requests 1000 --concurrencies 10 50 100 --output benchmarks/results.json
```

### Measured Benchmark Results (Single Uvicorn Worker, Local PostgreSQL 15 & Redis 7, `2026-12-29`)

Full JSON output is saved in [`benchmarks/results.json`](benchmarks/results.json).

| Workload | Concurrency | Requests | RPS | Avg (ms) | P50 (ms) | P95 (ms) | P99 (ms) | Errors |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| URL Creation (`POST /api/urls`) | 20 | 200 | 324.87 | 58.45 | 46.74 | 135.20 | 161.22 | 0.0% |
| Redirect (Redis Cache Hit) | 10 | 1,000 | 492.96 | 19.42 | 18.72 | 35.55 | 65.76 | 0.0% |
| Redirect (Redis Cache Hit) | 50 | 1,000 | 485.92 | 97.90 | 70.35 | 279.49 | 418.07 | 0.0% |
| Redirect (Redis Cache Hit) | 100 | 1,000 | 429.04 | 217.75 | 159.41 | 629.81 | 1028.67 | 0.0% |
| Redirect Cache Miss Warmup | 20 | 200 | 363.95 | 51.09 | 38.16 | 131.13 | 191.87 | 0.0% |
| Redirect DB Fallback (Uncached) | 10 | 400 | 355.61 | 26.84 | 22.22 | 55.95 | 89.92 | 0.0% |
| Redirect DB Fallback (Uncached) | 50 | 400 | 406.90 | 113.49 | 86.36 | 310.17 | 413.33 | 0.0% |
| Redirect DB Fallback (Uncached) | 100 | 400 | 532.77 | 155.24 | 118.93 | 410.14 | 572.37 | 0.0% |
| Analytics Worker (`XREADGROUP` -> PG) | 1 worker | 4,401 events | **3,707.48 events/s** | — | — | — | — | 0.0% |

**Server-Side Latency Breakdown (`/api/metrics` across 4,401 redirects)**:
- **Redis Cache Lookup**: `0.146 ms` avg · `0.131 ms` P50 · `0.227 ms` P95 · `0.364 ms` P99
- **PostgreSQL Lookup**: `0.796 ms` avg · `0.787 ms` P50 · `0.996 ms` P95 · `1.265 ms` P99 (**5.5x slower** than Redis cache lookup and consumes a DB pool connection)
- **Server Redirect Handler**: `0.819 ms` avg · `1.557 ms` P50 · `2.162 ms` P95 · `2.878 ms` P99 (improved from `9.086 ms` P99 before lazy DB session allocation, Redis pipelining, and pure-ASGI middleware)

*(Note: End-to-end client-observed RPS in this local single-process run reflects `uvicorn --workers 1` sharing loopback CPU with the `httpx` asyncio generator; Docker production runs `--workers 2+` behind Nginx.)*

---

## Application Screenshots

| Landing Page | Dashboard |
| --- | --- |
| ![Landing Page](docs/screenshots/landing.png) | ![Dashboard](docs/screenshots/dashboard.png) |

| Create Short URL | My URLs |
| --- | --- |
| ![Create URL](docs/screenshots/create-url.png) | ![My URLs](docs/screenshots/my-urls.png) |

| URL Details & Breakdown | Analytics & Telemetry |
| --- | --- |
| ![URL Details](docs/screenshots/url-details.png) | ![Analytics](docs/screenshots/analytics.png) |

| API Key Management | Account Settings |
| --- | --- |
| ![API Keys](docs/screenshots/api-keys.png) | ![Account Settings](docs/screenshots/settings.png) |

---

## Design Trade-Offs & Known Limitations

1. **Per-Worker In-Memory Observability Metrics**: `/api/metrics` aggregates counters inside each Uvicorn worker process. In multi-worker/multi-pod production, scrape `/metrics` per instance with Prometheus rather than relying on a single-instance JSON snapshot.
2. **At-Least-Once Analytics Delivery**: Redis Streams consumer groups with `ON CONFLICT (event_id) DO NOTHING` ensure retries never double-count clicks, but if both Redis is down and the web process crashes mid-`BackgroundTasks` execution, that single in-flight click would be lost.
3. **Synchronous SQLAlchemy Engine**: Uses `psycopg2` + SQLAlchemy 2.0 connection pooling (`pool_size=20`, `max_overflow=30`), so the redirect handler runs in FastAPI's AnyIO threadpool on cache misses; migrating to `asyncpg` + `redis.asyncio` would raise single-process concurrency further.
4. **Geographic Enrichment**: Country codes are populated only when a trusted upstream proxy/CDN header (`GEOIP_HEADER`, e.g., `CF-IPCountry`) is configured—avoiding unreliable external GeoIP HTTP calls on the redirect path.
5. **Local Docker Daemon**: In this verification environment, `docker compose config -q` validated the Compose file cleanly, while `docker compose up` was not executed because the Docker Desktop daemon was not running on the host.
