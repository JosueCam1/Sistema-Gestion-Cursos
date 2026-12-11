"""Email-verified self-registration for native applicants."""
import base64
import binascii
import hashlib
import hmac
import json
from os import environ
from secrets import token_urlsafe
from smtplib import SMTPException
from time import time

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .academic_email import transport
from .admissions_core import store_for
from .mil22_models import MilLink
from .models import User, UserRole
from .security import db_session, password_hasher, require_origin

router = APIRouter()
TOKEN_SECONDS = 1200


class SignupEmail(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr = Field(max_length=150)


class SignupConfirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=32, max_length=1024)
    first_name: str = Field(min_length=1, max_length=79)
    last_name: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=12, max_length=256)


def signup_secret():
    value = environ.get("ADMISSIONS_SIGNUP_SECRET", "")
    if len(value) < 32:
        raise HTTPException(404, "El autorregistro no está habilitado.")
    return value.encode()


def sign(value, secret):
    return hmac.new(secret, value.encode(), hashlib.sha256).hexdigest()


def signup_marker(email, secret):
    return "portal-signup:" + sign("applicant:" + email, secret)


@router.get("/signup")
def availability(request: Request):
    return {"enabled": request.app.state.admissions is not None
            and len(environ.get("ADMISSIONS_SIGNUP_SECRET", "")) >= 32
            and environ.get("ACADEMIC_EMAIL_MODE") == "smtp"
            and environ.get("ACADEMIC_EMAIL_ENABLED") == "true"}


@router.post("/signup/request", status_code=202, dependencies=[Depends(require_origin)])
def request_signup(data: SignupEmail, request: Request, db: Session = Depends(db_session)):
    store = store_for(request)
    secret = signup_secret()
    limiter = request.app.state.signup_limiter
    limiter.check(request.client.host if request.client else "unknown")
    email = data.email.casefold()
    limiter.check("email:" + email)
    try:
        _, send = transport()
    except ValueError:
        send = None
    if send is None:
        raise HTTPException(503, "La verificación por correo no está disponible.")
    users = store.tables["USUARIOS"]
    with store.engine.connect() as conn:
        existing = conn.scalar(select(users.c.PASSWORD_HASH).where(func.lower(users.c.EMAIL) == email))
    if (existing is None or existing == signup_marker(email, secret)) and db.scalar(
        select(User.id).where(User.email == email)
    ) is None:
        body = base64.urlsafe_b64encode(json.dumps([email, int(time()) + TOKEN_SECONDS, token_urlsafe(24)]).encode())
        value = body.decode().rstrip("=")
        token = f"{value}.{sign(value, secret)}"
        try:
            send(email, "Verifica tu registro de Admisiones",
                 f"Copia este código en la pantalla de registro del portal oficial. Vence en 20 minutos.\n\n{token}")
        except (OSError, SMTPException, ValueError):
            raise HTTPException(503, "La verificación por correo no está disponible.") from None
    return {"accepted": True}


@router.post("/signup/confirm", status_code=201, dependencies=[Depends(require_origin)])
def confirm_signup(data: SignupConfirmation, request: Request, db: Session = Depends(db_session)):
    store = store_for(request)
    secret = signup_secret()
    request.app.state.signup_limiter.check(request.client.host if request.client else "unknown")
    value, _, signature = data.token.strip().partition(".")
    try:
        if not hmac.compare_digest(sign(value, secret), signature):
            raise ValueError
        email, expiration, _ = json.loads(base64.urlsafe_b64decode(value + "=" * (-len(value) % 4)))
        if expiration < time():
            raise ValueError
    except (ValueError, TypeError, binascii.Error):
        raise HTTPException(422, "El código no es válido o ha vencido.") from None
    first, last = data.first_name.strip(), data.last_name.strip()
    if not first or not last:
        raise HTTPException(422, "Completa los nombres y apellidos.")
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise HTTPException(409, "Ya existe una cuenta con ese correo.")
    password_hash = password_hasher.hash(data.password)
    # An interrupted portal commit can be retried after proving ownership again.
    # This marker is never accepted as a login credential in the native store.
    marker = signup_marker(email, secret)
    t = store.tables
    n, roles, notices = t["USUARIOS"], t["ROLES"], t["NOTIFICACIONES_ENVIADAS"]
    try:
        with store.engine.begin() as conn:
            account = conn.execute(select(n.c.ID_USUARIO, n.c.PASSWORD_HASH, n.c.ACTIVO, roles.c.NOMBRE)
                .join(roles, roles.c.ID_ROL == n.c.ID_ROL).where(func.lower(n.c.EMAIL) == email)).one_or_none()
            if account and (account.PASSWORD_HASH != marker or not account.ACTIVO or account.NOMBRE != "POSTULANTE"):
                raise HTTPException(409, "Ya existe una cuenta con ese correo.")
            if account:
                source_id = account.ID_USUARIO
            else:
                role = conn.scalar(select(roles.c.ID_ROL).where(roles.c.NOMBRE == "POSTULANTE"))
                if role is None:
                    raise HTTPException(503, "El rol de postulante no está disponible.")
                source_id = conn.execute(n.insert().values(ID_ROL=role, NOMBRES=first, APELLIDOS=last,
                    EMAIL=email, PASSWORD_HASH=marker, ACTIVO=True)).inserted_primary_key[0]
                conn.execute(notices.insert().values(ID_USUARIO=source_id, TIPO_EVENTO="REGISTRO_COMPLETADO",
                    ASUNTO="Registro de Admisiones completado", ESTADO_ENVIO="PENDIENTE"))
            user = User(email=email, name=f"{first} {last}", password_hash=password_hash, active=True)
            db.add(user)
            db.flush()
            db.add_all([UserRole(user_id=user.id, role="estudiante"),
                        MilLink(entity="user", source_id=source_id, portal_id=user.id)])
            db.flush()
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "El registro cambió durante la operación. Intenta iniciar sesión.") from None
    return {"registered": True}
