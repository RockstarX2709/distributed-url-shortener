# 🔗 Distributed URL Shortener

A high-performance, distributed URL shortening service engineered for ultra-low latency and high scalability. This platform supports Base62 encoding, custom aliases, link expiration, and asynchronous traffic analytics.

## 🏗️ Architecture & Tech Stack

- **Core Engine (FastAPI):** High-throughput Python REST API handling JWT-based Role-Based Access Control (RBAC) and sub-millisecond redirect routing.
- **Caching Layer (Redis):** Aggressive in-memory caching to slash URL resolution latency and manage atomic click counters.
- **Persistent Storage (PostgreSQL):** Robust relational database for user accounts, active URL mappings, and comprehensive analytics data.
- **Infrastructure:** Fully containerized using **Docker** and orchestrated with Docker Compose for seamless deployment. CI/CD pipelines configured via GitHub Actions.

## 🚀 How to Run (Local Deployment)

Run the entire microservices stack (API, PostgreSQL 16, Redis) with a single command:

`docker-compose up --build`

- **Backend API (Swagger Docs):** http://localhost:8000/docs
