"""User account settings routes."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app import models, schemas
from app.database import get_db
from app.middleware.rate_limit import rate_limit
from app.services.auth import get_current_user

router = APIRouter(prefix="/api/settings", tags=["Settings"])


def _get_or_create_settings(db: Session, user: models.User) -> models.UserSettings:
    rec = db.query(models.UserSettings).filter(models.UserSettings.user_id == user.id).first()
    if rec is None:
        rec = models.UserSettings(user_id=user.id)
        db.add(rec)
        db.commit()
        db.refresh(rec)
    return rec


@router.get("", response_model=schemas.UserSettingsOut, dependencies=[Depends(rate_limit("read"))])
def get_user_settings(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _get_or_create_settings(db, current_user)


@router.patch("", response_model=schemas.UserSettingsOut, dependencies=[Depends(rate_limit("write"))])
def update_user_settings(
    payload: schemas.UserSettingsUpdate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rec = _get_or_create_settings(db, current_user)
    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        setattr(rec, field, value)
    db.commit()
    db.refresh(rec)
    return rec
