"""Authentication routes: register, login, token, and current user profile."""

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models, schemas
from app.database import get_db
from app.middleware.rate_limit import rate_limit
from app.services import auth as auth_service

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


@router.post(
    "/register",
    response_model=schemas.UserOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit("auth"))],
)
def register(user: schemas.UserCreate, db: Session = Depends(get_db)):
    normalized_email = user.email.strip().lower()
    existing = (
        db.query(models.User)
        .filter(
            or_(
                models.User.username == user.username.strip(),
                models.User.email == normalized_email,
            )
        )
        .first()
    )
    if existing:
        if existing.username == user.username.strip():
            raise HTTPException(status_code=409, detail="Username already registered")
        raise HTTPException(status_code=409, detail="Email already registered")

    new_user = models.User(
        username=user.username.strip(),
        email=normalized_email,
        hashed_password=auth_service.get_password_hash(user.password),
        role="user",
    )
    db.add(new_user)
    try:
        db.flush()
        db.add(models.UserSettings(user_id=new_user.id))
        db.commit()
        db.refresh(new_user)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Username or email already registered")

    return new_user


def _authenticate_user(db: Session, identifier: str, password: str) -> models.User:
    ident = identifier.strip()
    user = (
        db.query(models.User)
        .filter(or_(models.User.username == ident, models.User.email == ident.lower()))
        .first()
    )
    if not user or not user.is_active or not auth_service.verify_password(password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
        )
    return user


@router.post(
    "/login",
    response_model=schemas.Token,
    dependencies=[Depends(rate_limit("auth"))],
)
def login(credentials: schemas.UserLogin, db: Session = Depends(get_db)):
    db_user = _authenticate_user(db, credentials.username, credentials.password)
    token, expires_in = auth_service.create_access_token(
        data={"sub": db_user.username, "role": db_user.role}
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": expires_in,
        "user": db_user,
    }


@router.post(
    "/token",
    response_model=schemas.Token,
    dependencies=[Depends(rate_limit("auth"))],
    include_in_schema=True,
)
def login_oauth_form(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    """OAuth2 password form login endpoint for Swagger UI Authorize button."""
    db_user = _authenticate_user(db, form_data.username, form_data.password)
    token, expires_in = auth_service.create_access_token(
        data={"sub": db_user.username, "role": db_user.role}
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": expires_in,
        "user": db_user,
    }


@router.get(
    "/me",
    response_model=schemas.UserOut,
    dependencies=[Depends(rate_limit("read"))],
)
def get_me(current_user: models.User = Depends(auth_service.get_current_user)):
    return current_user
