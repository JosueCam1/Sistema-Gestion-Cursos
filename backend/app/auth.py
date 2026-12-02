from secrets import token_urlsafe
from time import time

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .models import LoginSession, User
from .security import (
    COOKIE_NAME, COOKIE_PATH, SESSION_SECONDS, current_user, db_session, digest,
    dummy_hash, password_hasher, require_origin, session_cookie, user_roles,
)

router = APIRouter(tags=["Sesión"])


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class Profile(BaseModel):
    id: int
    name: str
    email: str
    roles: list[str]


def profile_for(db: Session, user: User) -> Profile:
    return Profile(id=user.id, name=user.name, email=user.email, roles=user_roles(db, user.id))


@router.post("/auth/session", dependencies=[Depends(require_origin)])
def login(
    data: Credentials, request: Request, response: Response,
    token: str | None = Depends(session_cookie), db: Session = Depends(db_session),
) -> Profile:
    request.app.state.login_limiter.check(request.client.host if request.client else "unknown")
    user = db.scalar(select(User).where(User.email == data.email.lower()))
    valid = password_hasher.verify(data.password, user.password_hash if user else dummy_hash)
    if not (valid and user and user.active):
        raise HTTPException(401, "Correo o contraseña incorrectos.")

    profile = profile_for(db, user)
    if not profile.roles:
        raise HTTPException(403, "La cuenta no tiene un rol asignado.")

    now = int(time())
    db.execute(delete(LoginSession).where(LoginSession.expires_at <= now))
    if token:
        db.execute(delete(LoginSession).where(LoginSession.token_hash == digest(token)))

    new_token = token_urlsafe(32)
    db.add(LoginSession(token_hash=digest(new_token), user_id=user.id, expires_at=now + SESSION_SECONDS))
    db.commit()
    response.set_cookie(
        COOKIE_NAME, new_token, max_age=SESSION_SECONDS, path=COOKIE_PATH,
        httponly=True, secure=request.app.state.cookie_secure, samesite="lax",
    )
    response.headers["Cache-Control"] = "no-store"
    return profile


@router.delete("/auth/session", status_code=204, dependencies=[Depends(require_origin)])
def logout(
    request: Request, response: Response, token: str | None = Depends(session_cookie),
    db: Session = Depends(db_session),
):
    if token:
        db.execute(delete(LoginSession).where(LoginSession.token_hash == digest(token)))
        db.commit()
    response.delete_cookie(
        COOKIE_NAME, path=COOKIE_PATH, httponly=True,
        secure=request.app.state.cookie_secure, samesite="lax",
    )


@router.get("/users/me")
def me(response: Response, user: User = Depends(current_user), db: Session = Depends(db_session)) -> Profile:
    response.headers["Cache-Control"] = "no-store"
    return profile_for(db, user)
