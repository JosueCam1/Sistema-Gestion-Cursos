from collections import deque
from hashlib import sha256
from threading import Lock
from time import monotonic, time

from fastapi import Depends, HTTPException, Request
from fastapi.security import APIKeyCookie
from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import LoginSession, User, UserRole

COOKIE_NAME = "portal_session"
COOKIE_PATH = "/api/v1"
SESSION_SECONDS = 8 * 60 * 60
ROLES = ("administrador", "coordinador", "tutor", "postulante")
password_hasher = PasswordHash.recommended()
dummy_hash = password_hasher.hash("dummy-credential-never-accepted")
session_cookie = APIKeyCookie(name=COOKIE_NAME, auto_error=False)


def db_session(request: Request):
    with Session(request.app.state.engine) as db:
        yield db


def digest(token: str) -> str:
    return sha256(token.encode()).hexdigest()


def user_roles(db: Session, user_id: int) -> list[str]:
    return list(db.scalars(
        select(UserRole.role).where(UserRole.user_id == user_id).order_by(UserRole.role)
    ))


def current_user(
    token: str | None = Depends(session_cookie), db: Session = Depends(db_session)
) -> User:
    session = db.get(LoginSession, digest(token)) if token else None
    user = db.get(User, session.user_id) if session and session.expires_at > time() else None
    if not user or not user.active:
        raise HTTPException(401, "Inicia sesión para continuar.")
    return user


def require_origin(request: Request):
    if request.headers.get("origin") != request.app.state.origin:
        raise HTTPException(403, "Origen de la solicitud no autorizado.")


class LoginLimiter:
    def __init__(self):
        self.attempts = deque()
        self.lock = Lock()

    def check(self, address: str):
        with self.lock:
            now = monotonic()
            while self.attempts and self.attempts[0][0] <= now - 60:
                self.attempts.popleft()
            if len(self.attempts) >= 120 or sum(ip == address for _, ip in self.attempts) >= 10:
                raise HTTPException(429, "Demasiados intentos. Intenta en un minuto.",
                                    headers={"Retry-After": "60"})
            self.attempts.append((now, address))
