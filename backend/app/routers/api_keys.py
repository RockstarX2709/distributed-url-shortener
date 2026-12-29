"""API key creation, listing, and revocation routes."""

from datetime import datetime, timedelta, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app import models, schemas
from app.database import get_db
from app.middleware.rate_limit import rate_limit
from app.services import auth as auth_service

router = APIRouter(prefix="/api/keys", tags=["API Keys"])


@router.post(
    "",
    response_model=schemas.APIKeyCreatedOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit("write"))],
)
def create_api_key(
    payload: schemas.APIKeyCreate,
    current_user: models.User = Depends(auth_service.get_current_user),
    db: Session = Depends(get_db),
):
    raw_key, prefix, key_hash = auth_service.generate_api_key()
    expires_at = None
    if payload.expires_in_days:
        expires_at = datetime.now(timezone.utc) + timedelta(days=payload.expires_in_days)

    allowed_scopes = {"urls:read", "urls:write", "analytics:read"}
    clean_scopes = [s for s in payload.scopes if s in allowed_scopes] or ["urls:read", "urls:write", "analytics:read"]

    rec = models.APIKey(
        user_id=current_user.id,
        name=payload.name.strip(),
        key_prefix=prefix,
        key_hash=key_hash,
        scopes=",".join(clean_scopes),
        expires_at=expires_at,
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)

    return schemas.APIKeyCreatedOut(
        id=rec.id,
        name=rec.name,
        key_prefix=rec.key_prefix,
        scopes=rec.scopes,
        is_active=rec.is_active,
        last_used_at=rec.last_used_at,
        expires_at=rec.expires_at,
        created_at=rec.created_at,
        revoked_at=rec.revoked_at,
        api_key=raw_key,
    )


@router.get("", response_model=List[schemas.APIKeyOut], dependencies=[Depends(rate_limit("read"))])
def list_api_keys(
    current_user: models.User = Depends(auth_service.get_current_user),
    db: Session = Depends(get_db),
):
    return (
        db.query(models.APIKey)
        .filter(models.APIKey.user_id == current_user.id)
        .order_by(models.APIKey.created_at.desc())
        .all()
    )


@router.delete("/{key_id}", dependencies=[Depends(rate_limit("write"))])
def revoke_api_key(
    key_id: int,
    current_user: models.User = Depends(auth_service.get_current_user),
    db: Session = Depends(get_db),
):
    rec = db.query(models.APIKey).filter(models.APIKey.id == key_id).first()
    if not rec:
        raise HTTPException(status_code=404, detail="API key not found")
    if current_user.role != "admin" and rec.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized to revoke this API key")

    if rec.is_active:
        rec.is_active = False
        rec.revoked_at = datetime.now(timezone.utc)
        db.commit()

    return {"detail": "API key revoked successfully"}
