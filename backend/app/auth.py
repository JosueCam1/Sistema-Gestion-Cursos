from io import BytesIO
from secrets import token_urlsafe
from time import time
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from .mil22_models import MilLink
from .models import LoginSession, User, UserPreferences
from .security import (
    COOKIE_NAME, COOKIE_PATH, SESSION_SECONDS, current_user, db_session, digest,
    dummy_hash, password_hasher, require_origin, session_cookie, user_roles,
)

router = APIRouter(tags=["Sesión"])
Locale = Literal["es", "en"]
MAX_AVATAR_BYTES = 2 * 1024 * 1024
AVATAR_FORMATS = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class Profile(BaseModel):
    id: int
    name: str
    email: str
    roles: list[str]
    locale: Locale = "es"
    avatar_version: str | None = None
    source_managed: bool = False


class ProfilePatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str | None = Field(default=None, min_length=1, max_length=160)
    email: EmailStr | None = None
    locale: Locale | None = None


def profile_for(db: Session, user: User) -> Profile:
    preferences = db.get(UserPreferences, user.id)
    managed = db.scalar(select(MilLink.source_id).where(
        MilLink.entity == "user", MilLink.portal_id == user.id)) is not None
    return Profile(id=user.id, name=user.name, email=user.email, roles=user_roles(db, user.id), source_managed=managed,
                   locale=preferences.locale if preferences else "es",
                   avatar_version=preferences.avatar_version if preferences else None)


def preferences_for(db: Session, user_id: int) -> UserPreferences:
    row = db.get(UserPreferences, user_id)
    if row is None:
        row = UserPreferences(user_id=user_id, locale="es")
        db.add(row)
    return row


def commit_profile(db: Session):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "No se pudo guardar: el correo está en uso o el perfil cambió en otra sesión.") from None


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


@router.patch("/users/me", dependencies=[Depends(require_origin)])
def update_me(data: ProfilePatch, response: Response, user: User = Depends(current_user),
              db: Session = Depends(db_session)) -> Profile:
    changes = data.model_dump(exclude_unset=True)
    if {"name", "email"} & changes.keys():
        if "administrador" not in user_roles(db, user.id):
            raise HTTPException(403, "Solo administración puede cambiar el nombre o el correo.")
        if db.scalar(select(MilLink.source_id).where(MilLink.entity == "user", MilLink.portal_id == user.id)) is not None:
            raise HTTPException(409, "Actualiza la identidad en la base de admisiones.")
    if any(value is None for value in changes.values()):
        raise HTTPException(422, "Los campos del perfil no pueden quedar vacíos.")
    if "name" in changes:
        user.name = changes["name"]
    if "email" in changes:
        email = str(changes["email"]).lower()
        if len(email) > 254:
            raise HTTPException(422, "El correo es demasiado largo.")
        user.email = email
    if "locale" in changes:
        preferences_for(db, user.id).locale = changes["locale"]
    commit_profile(db)
    response.headers["Cache-Control"] = "no-store"
    return profile_for(db, user)


def safe_avatar(data: bytes, expected: str) -> bytes:
    try:
        with Image.open(BytesIO(data), formats=[expected]) as photo:
            if photo.width * photo.height > 16_000_000 or getattr(photo, "is_animated", False):
                raise ValueError("Invalid dimensions or animation")
            photo = ImageOps.exif_transpose(photo)
            photo.thumbnail((320, 320))
            clean = Image.new("RGBA", photo.size)
            clean.paste(photo.convert("RGBA"))
            output = BytesIO()
            clean.save(output, "PNG")
            return output.getvalue()
    except (Image.DecompressionBombError, UnidentifiedImageError, OSError, ValueError, SyntaxError):
        raise HTTPException(422, "La foto no es válida o supera las dimensiones admitidas.") from None


@router.get("/users/me/avatar", response_class=Response)
def get_avatar(user: User = Depends(current_user), db: Session = Depends(db_session)):
    settings = db.get(UserPreferences, user.id)
    if settings is None or settings.avatar is None:
        raise HTTPException(404, "No hay una foto de perfil.")
    return Response(settings.avatar, media_type="image/png",
                    headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.put("/users/me/avatar", dependencies=[Depends(require_origin)])
async def set_avatar(request: Request, response: Response, user: User = Depends(current_user),
                     db: Session = Depends(db_session)) -> Profile:
    expected = AVATAR_FORMATS.get(request.headers.get("content-type", ""))
    if not expected:
        raise HTTPException(415, "Elige una foto JPG, PNG o WebP.")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_AVATAR_BYTES:
            raise HTTPException(413, "La foto debe pesar como máximo 2 MB.")
        data.extend(chunk)
    avatar = await run_in_threadpool(safe_avatar, bytes(data), expected)
    settings = preferences_for(db, user.id)
    settings.avatar, settings.avatar_version = avatar, uuid4().hex
    commit_profile(db)
    response.headers["Cache-Control"] = "no-store"
    return profile_for(db, user)


@router.delete("/users/me/avatar", dependencies=[Depends(require_origin)])
def clear_avatar(response: Response, user: User = Depends(current_user),
                 db: Session = Depends(db_session)) -> Profile:
    settings = db.get(UserPreferences, user.id)
    if settings is not None:
        settings.avatar = settings.avatar_version = None
        commit_profile(db)
    response.headers["Cache-Control"] = "no-store"
    return profile_for(db, user)
