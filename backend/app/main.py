from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, BackgroundTasks, Depends, HTTPException, status
from fastapi.responses import RedirectResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import settings
from app.db.database import init_db, get_db
from app.services.cache_service import cache_service
from app.services.url_service import url_service
from app.api.v1 import auth, urls, admin

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: connect Redis and initialize DB schema
    await init_db()
    await cache_service.connect()
    yield
    # Shutdown
    await cache_service.disconnect()

app = FastAPI(
    title=settings.PROJECT_NAME,
    description="High-throughput distributed URL shortening engine with Redis caching, RBAC, and traffic analytics.",
    version="1.0.0",
    lifespan=lifespan
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount API Routers
app.include_router(auth.router, prefix=settings.API_V1_STR)
app.include_router(urls.router, prefix=settings.API_V1_STR)
app.include_router(admin.router, prefix=settings.API_V1_STR)

@app.get("/health", tags=["Health"])
async def health_check():
    redis_healthy = await cache_service.is_healthy()
    return {
        "status": "healthy",
        "service": settings.PROJECT_NAME,
        "redis_cache": "connected" if redis_healthy else "fallback_in_memory"
    }

@app.api_route(
    "/{short_code}",
    methods=["GET", "HEAD"],
    response_class=RedirectResponse,
    status_code=status.HTTP_307_TEMPORARY_REDIRECT,
    summary="Redirect Short Code to Destination URL",
    tags=["Redirect Engine"]
)
async def redirect_short_url(
    short_code: str,
    request: Request,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db)
):
    """
    Sub-millisecond redirect resolution:
    - Resolves via Redis in-memory cache on hot path
    - Dispatches non-blocking click tracking to background worker
    - Returns HTTP 307 Temporary Redirect
    """
    if short_code.lower() in [r.lower() for r in settings.RESERVED_ALIASES]:
        raise HTTPException(status_code=404, detail="Not Found")

    target_url, status_code = await url_service.resolve_and_track(
        db=db,
        short_code=short_code,
        request=request,
        background_tasks=background_tasks
    )

    if not target_url:
        if status_code == status.HTTP_410_GONE:
            raise HTTPException(
                status_code=status.HTTP_410_GONE,
                detail="This link has expired or has been deactivated."
            )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Short URL not found."
        )

    return RedirectResponse(url=target_url, status_code=status_code)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
