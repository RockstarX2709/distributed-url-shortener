import os
import string
import secrets
import datetime
from typing import List, Optional
from fastapi import FastAPI, Depends, HTTPException, Request, status, BackgroundTasks
from fastapi.responses import RedirectResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

import database
import models
import schemas
import auth
import cache

# Create DB tables
models.Base.metadata.create_all(bind=database.engine)

app = FastAPI(title="Distributed URL Shortener API", version="1.0.0")

# Setup CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Seed Admin User on startup if not exists
@app.on_event("startup")
def seed_admin():
    db = next(database.get_db())
    try:
        admin_user = db.query(models.User).filter(models.User.username == "admin").first()
        if not admin_user:
            hashed_pw = auth.get_password_hash("admin_secure_pass")
            admin = models.User(
                username="admin",
                email="admin@shortener.com",
                hashed_password=hashed_pw,
                role="admin"
            )
            db.add(admin)
            db.commit()
            print("Admin account seeded successfully: admin / admin_secure_pass")
    except Exception as e:
        print(f"Error seeding admin user: {e}")
    finally:
        db.close()

def generate_short_slug(length: int = 6) -> str:
    """Generate cryptographically secure short slug."""
    chars = string.ascii_letters + string.digits
    return "".join(secrets.choice(chars) for _ in range(length))

def log_click_task(db_session_factory, short_code: str, ip: Optional[str], ua: Optional[str], ref: Optional[str]):
    """Async background task to record redirection click analytics in PostgreSQL database."""
    db = db_session_factory()
    try:
        url_map = db.query(models.URLMap).filter(models.URLMap.short_code == short_code).first()
        if url_map:
            analytic = models.ClickAnalytic(
                url_map_id=url_map.id,
                ip_address=ip,
                user_agent=ua,
                referrer=ref
            )
            db.add(analytic)
            db.commit()
    except Exception as e:
        print(f"Failed logging click analytic: {e}")
    finally:
        db.close()

# REDIRECTION ROUTE (High Priority)
@app.get("/{short_code}", response_class=RedirectResponse)
async def redirect_to_long_url(
    short_code: str, 
    request: Request, 
    background_tasks: BackgroundTasks,
    db: Session = Depends(database.get_db)
):
    # Get request metadata
    ip = request.client.host if request.client else None
    ua = request.headers.get("user-agent")
    ref = request.headers.get("referer")

    # 1. Try Cache Lookup (Redis)
    long_url = cache.get_url(short_code)
    
    if long_url:
        # Cache hit! Queue click logger task asynchronously
        background_tasks.add_task(log_click_task, database.SessionLocal, short_code, ip, ua, ref)
        return RedirectResponse(url=long_url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)

    # 2. Cache Miss: Query SQL Database
    url_map = db.query(models.URLMap).filter(
        models.URLMap.short_code == short_code,
        models.URLMap.is_active == True
    ).first()

    if not url_map:
        raise HTTPException(status_code=404, detail="Short URL not found or inactive")

    # Check expiration
    if url_map.expires_at and url_map.expires_at < datetime.datetime.utcnow():
        # URL is expired. Remove from cache and update active status
        url_map.is_active = False
        db.commit()
        cache.invalidate_url(short_code)
        raise HTTPException(status_code=410, detail="Short URL has expired")

    # Repopulate Redis cache
    ttl_seconds = None
    if url_map.expires_at:
        delta = url_map.expires_at - datetime.datetime.utcnow()
        ttl_seconds = max(int(delta.total_seconds()), 1)
    
    cache.set_url(short_code, url_map.long_url, expire_seconds=ttl_seconds)

    # Queue click logger task asynchronously
    background_tasks.add_task(log_click_task, database.SessionLocal, short_code, ip, ua, ref)
    
    return RedirectResponse(url=url_map.long_url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)


# REST API - Authentication
@app.post("/api/auth/register", response_model=schemas.UserOut)
def register(user: schemas.UserCreate, db: Session = Depends(database.get_db)):
    db_user = db.query(models.User).filter(models.User.username == user.username).first()
    if db_user:
        raise HTTPException(status_code=400, detail="Username already registered")
    
    db_email = db.query(models.User).filter(models.User.email == user.email).first()
    if db_email:
        raise HTTPException(status_code=400, detail="Email already registered")

    hashed_pw = auth.get_password_hash(user.password)
    new_user = models.User(
        username=user.username,
        email=user.email,
        hashed_password=hashed_pw,
        role="user"
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return new_user

@app.post("/api/auth/login", response_model=schemas.Token)
def login(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(database.get_db)
):
    db_user = (
        db.query(models.User)
        .filter(models.User.username == form_data.username)
        .first()
    )

    if not db_user or not auth.verify_password(
        form_data.password,
        db_user.hashed_password,
    ):
        raise HTTPException(
            status_code=400,
            detail="Incorrect username or password"
        )

    access_token = auth.create_access_token(
        data={
            "sub": db_user.username,
            "role": db_user.role,
        }
    )

    return {
        "access_token": access_token,
        "token_type": "bearer",
    }

# REST API - URL Generation & Redirection management
@app.post("/api/urls", response_model=schemas.URLOut)
def create_short_url(
    url_req: schemas.URLCreate,
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(database.get_db)
):
    # Check custom alias if provided
    short_code = url_req.custom_alias
    if short_code:
        # Clean slug alphanumeric check
        if not short_code.isalnum():
            raise HTTPException(status_code=400, detail="Custom alias must contain only letters and digits")
        
        # Check uniqueness
        existing = db.query(models.URLMap).filter(models.URLMap.short_code == short_code).first()
        if existing:
            raise HTTPException(status_code=400, detail="Custom alias already in use")
    else:
        # Generate unique random slug
        for _ in range(5):
            candidate = generate_short_slug(6)
            existing = db.query(models.URLMap).filter(models.URLMap.short_code == candidate).first()
            if not existing:
                short_code = candidate
                break
        if not short_code:
            raise HTTPException(status_code=500, detail="Could not generate unique short URL slug")

    # Set expiration
    expires_at = None
    if url_req.expires_in_minutes:
        expires_at = datetime.datetime.utcnow() + datetime.timedelta(minutes=url_req.expires_in_minutes)

    # Save to SQL DB
    url_map = models.URLMap(
        long_url=url_req.long_url,
        short_code=short_code,
        created_by=current_user.id,
        expires_at=expires_at
    )
    db.add(url_map)
    db.commit()
    db.refresh(url_map)

    # Cache mapping in Redis
    ttl_seconds = None
    if expires_at:
        delta = expires_at - datetime.datetime.utcnow()
        ttl_seconds = max(int(delta.total_seconds()), 1)
    cache.set_url(short_code, url_req.long_url, expire_seconds=ttl_seconds)

    return url_map

@app.get("/api/urls", response_model=List[schemas.URLOut])
def get_user_urls(
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(database.get_db)
):
    # If admin, let them see all URLs. Otherwise, only their own.
    if current_user.role == "admin":
        return db.query(models.URLMap).all()
    return db.query(models.URLMap).filter(models.URLMap.created_by == current_user.id).all()

@app.delete("/api/urls/{short_code}")
def delete_short_url(
    short_code: str,
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(database.get_db)
):
    url_map = db.query(models.URLMap).filter(models.URLMap.short_code == short_code).first()
    if not url_map:
        raise HTTPException(status_code=404, detail="Short URL mapping not found")

    # RBAC protection: Admin can delete anything, standard users can only delete their own links
    if current_user.role != "admin" and url_map.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized to delete this URL mapping")

    db.delete(url_map)
    db.commit()

    # Invalidate cache
    cache.invalidate_url(short_code)

    return {"detail": "Short URL mapping deleted successfully"}


# REST API - URL click analytics
@app.get("/api/urls/{short_code}/analytics", response_model=schemas.URLAnalytics)
def get_url_analytics(
    short_code: str,
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(database.get_db)
):
    url_map = db.query(models.URLMap).filter(models.URLMap.short_code == short_code).first()
    if not url_map:
        raise HTTPException(status_code=404, detail="Short URL mapping not found")

    # RBAC security: Users can only query their own links
    if current_user.role != "admin" and url_map.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized to access analytics for this mapping")

    clicks = db.query(models.ClickAnalytic).filter(
        models.ClickAnalytic.url_map_id == url_map.id
    ).order_by(models.ClickAnalytic.clicked_at.desc()).all()

    return {
        "short_code": url_map.short_code,
        "long_url": url_map.long_url,
        "click_count": len(clicks),
        "clicks": clicks
    }


# REST API - Overall Admin Analytics dashboard metrics
@app.get("/api/admin/analytics")
def get_admin_system_analytics(
    current_user: models.User = Depends(auth.RoleChecker(["admin"])),
    db: Session = Depends(database.get_db)
):
    total_mappings = db.query(models.URLMap).count()
    active_mappings = db.query(models.URLMap).filter(models.URLMap.is_active == True).count()
    total_clicks = db.query(models.ClickAnalytic).count()

    # Query top referrers
    referrers_query = db.query(
        models.ClickAnalytic.referrer, 
        models.sa.func.count(models.ClickAnalytic.id).label("count")
    ).group_by(models.ClickAnalytic.referrer).order_by(models.sa.text("count DESC")).limit(5).all()
    
    top_referrers = [{"referrer": ref or "Direct", "count": count} for ref, count in referrers_query]

    # Query top shortened links
    top_links_query = db.query(
        models.URLMap.short_code,
        models.URLMap.long_url,
        models.sa.func.count(models.ClickAnalytic.id).label("count")
    ).join(models.ClickAnalytic).group_by(models.URLMap.id).order_by(models.sa.text("count DESC")).limit(5).all()

    top_links = [{"short_code": sc, "long_url": lu, "click_count": count} for sc, lu, count in top_links_query]

    return {
        "system_status": "Operational",
        "total_shortened_links": total_mappings,
        "active_links": active_mappings,
        "total_clicks": total_clicks,
        "top_referrers": top_referrers,
        "top_links": top_links
    }
