# Distributed URL Shortener ⚡🔗

A high-performance, distributed URL shortening service built with **FastAPI, Redis caching, PostgreSQL persistence, JWT Role-Based Access Control (RBAC)**, and **asynchronous traffic analytics**.

---

## 🏛️ System Architecture

```
                                 ┌────────────────────────┐
                                 │  Incoming HTTP Request │
                                 └───────────┬────────────┘
                                             │
                                  GET /{short_code}
                                             ▼
                                 ┌────────────────────────┐
                                 │   FastAPI Gateway      │
                                 └───────────┬────────────┘
                                             │
                          ┌──────────────────┴──────────────────┐
                          │                                     │
                 1. Check In-Memory Cache              3. Dispatch Async Task
                          ▼                                     ▼
               ┌─────────────────────┐               ┌─────────────────────┐
               │    Redis Cache      │               │  Analytics Worker   │
               │  (Hot URLs + TTL)   │               │ (IP/UA/Device/OS)   │
               └──────────┬──────────┘               └──────────┬──────────┘
                          │                                     │
                  [Cache Miss Fallback]                         │
                          ▼                                     ▼
               ┌───────────────────────────────────────────────────────────┐
               │             PostgreSQL 16 Database                        │
               │  • users (RBAC: USER, ADMIN)                              │
               │  • short_urls (Base62 codes, custom aliases, expiration) │
               │  • click_events (Timeseries analytics, referrers)         │
               └───────────────────────────────────────────────────────────┘
```

---

## 🚀 Key Features

1. **High-Throughput URL Engine**:
   - Bijective Base62 encoding ($62^7 \approx 3.52 \text{ trillion}$ unique IDs).
   - User-defined **Custom Aliases** with collision handling.
   - **Timestamp-based Expiration** (`expires_at`), returning `410 Gone` on expired access.
   - Reserved route protection (`/api`, `/docs`, `/admin`, `/health`).

2. **Sub-Millisecond Redis Caching & Rate Limiting**:
   - Read-Through Caching: `GET /{short_code}` resolves from Redis in <1ms.
   - Automatic cache eviction on URL deletion or deactivation.
   - Sliding-window IP rate limiting (e.g. 120 req/min).

3. **Non-Blocking Traffic Analytics**:
   - Asynchronous click event ingestion via FastAPI background tasks.
   - Automatic User-Agent parsing (Browser, OS, Device Type: Mobile/Desktop/Tablet/Bot).
   - Detailed analytics dashboard endpoint: timeseries aggregations, device distributions, top referrers.

4. **Security & RBAC**:
   - JWT authentication with embedded role claims (`USER` vs `ADMIN`).
   - Standard users manage their own links; Admins have system-wide oversight, statistics, and link revocation capabilities.

5. **Production Infrastructure & CI/CD**:
   - Docker Compose orchestrating `api`, `postgres`, and `redis`.
   - Complete GitHub Actions CI pipeline (`.github/workflows/ci.yml`).

---

## 🛠️ Quick Start (Docker Compose)

```bash
# 1. Clone repository & copy environment configuration
cp .env.example .env

# 2. Spin up FastAPI backend, PostgreSQL, and Redis
docker-compose up --build
```

- **API Documentation (Swagger UI)**: [http://localhost:8000/docs](http://localhost:8000/docs)
- **Alternative ReDoc UI**: [http://localhost:8000/redoc](http://localhost:8000/redoc)
- **Health Check Endpoint**: [http://localhost:8000/health](http://localhost:8000/health)

---

## 💻 Local Development Setup (Without Docker)

```bash
cd backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Run automated tests
pytest -v

# Start FastAPI dev server
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

---

## 🧪 Automated Testing

The automated test suite in `backend/tests/` covers:
- **Base62 bijection & encoding/decoding consistency**
- **Collision-free random code generation**
- **Redis cache read-through, invalidation, atomic counters, and rate limiter**
- **JWT registration, login, and RBAC authorization**
- **Custom aliases, conflict resolution, and reserved path validation**
- **Link expiration timestamp enforcement**
- **Redirect resolution & asynchronous analytics logging**
- **Admin global statistics and URL revocation**

```bash
cd backend
pytest -v
```

---

## 📡 API Reference

### Authentication
- `POST /api/v1/auth/register` - Create new user account (`USER` or `ADMIN`).
- `POST /api/v1/auth/login` - Authenticate and retrieve JWT access token.
- `GET /api/v1/auth/me` - Get current user profile.

### URL Management
- `POST /api/v1/urls` - Shorten URL with optional custom alias and expiration date.
- `GET /api/v1/urls` - List URLs owned by current user.
- `GET /api/v1/urls/{short_code}` - Get URL metadata.
- `PUT /api/v1/urls/{short_code}` - Update destination, active state, or expiration.
- `DELETE /api/v1/urls/{short_code}` - Delete URL and invalidate Redis cache.
- `GET /api/v1/urls/{short_code}/analytics` - Fetch timeseries clicks, devices, OS, and referrers.

### Redirection
- `GET /{short_code}` - Fast redirect to target URL (HTTP 307) with background analytics dispatch.

### Admin Operations
- `GET /api/v1/admin/stats` - Global system statistics (total links, clicks, users, Redis health).
- `GET /api/v1/admin/urls` - List all system URLs across all accounts.
- `DELETE /api/v1/admin/urls/{short_code}` - Admin force-revocation of malicious link.
