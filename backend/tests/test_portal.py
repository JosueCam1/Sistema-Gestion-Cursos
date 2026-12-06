import os
from time import time
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app import main
from app.models import LoginSession, Program, User, UserRole
from app.security import COOKIE_NAME, digest, password_hasher

ORIGIN = "https://testserver"
PASSWORD = "a-fixture-only-password"


@pytest.fixture
def portal(monkeypatch, tmp_path):
    database_url = os.getenv("PORTAL_TEST_DATABASE_URL", f"sqlite:///{tmp_path / 'portal.db'}")
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("APP_ORIGIN", ORIGIN)
    monkeypatch.setenv("COOKIE_SECURE", "true")
    command.upgrade(Config("alembic.ini"), "head")
    app = main.create_app()
    suffix = uuid4().hex
    password_hash = password_hasher.hash(PASSWORD)
    with TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN}) as client:
        with Session(app.state.engine) as db, db.begin():
            accounts = {}
            for role in ("administrador", "profesor"):
                user = User(email=f"{role}-{suffix}@example.com", name="Cuenta ficticia",
                            password_hash=password_hash)
                db.add(user)
                db.flush()
                db.add(UserRole(user_id=user.id, role=role))
                accounts[role] = (user.id, user.email)
        try:
            yield client, app.state.engine, accounts, suffix.upper()
        finally:
            ids = [account[0] for account in accounts.values()]
            with Session(app.state.engine) as db, db.begin():
                db.execute(delete(LoginSession).where(LoginSession.user_id.in_(ids)))
                db.execute(delete(UserRole).where(UserRole.user_id.in_(ids)))
                db.execute(delete(User).where(User.id.in_(ids)))
                db.execute(delete(Program).where(Program.code == suffix.upper()))


def login(client, email, password=PASSWORD, **options):
    return client.post("/api/v1/auth/session",
                       json={"email": email, "password": password}, **options)


def test_session_and_program_persist_across_clients(portal):
    client, engine, accounts, code = portal
    assert client.get("/api/v1/users/me").status_code == 401
    response = login(client, accounts["administrador"][1])
    assert response.status_code == 200
    assert response.json()["roles"] == ["administrador"]
    assert "password_hash" not in response.json()
    assert all(flag in response.headers["set-cookie"].lower()
               for flag in ("httponly", "secure", "samesite=lax"))
    token = client.cookies[COOKIE_NAME]
    with Session(engine) as db:
        assert db.get(LoginSession, digest(token)) is not None
        assert db.get(LoginSession, token) is None

    data = {"code": code.lower(), "name": "Educación y gestión", "description": "Prueba"}
    assert client.post("/api/v1/programs", json=data, headers={"Origin": "https://other.test"}).status_code == 403
    assert client.post("/api/v1/programs", json={"code": "X", "name": " "}).status_code == 422
    created = client.post("/api/v1/programs", json=data)
    assert created.status_code == 201
    assert created.json()["code"] == code
    assert client.post("/api/v1/programs", json=data).status_code == 409

    other_app = main.create_app()
    with TestClient(other_app, base_url=ORIGIN, headers={"Origin": ORIGIN}) as other:
        other.cookies.set(COOKIE_NAME, token)
        assert other.get("/api/v1/users/me").json()["email"] == accounts["administrador"][1]
        with Session(engine) as db:
            offset = len(list(db.scalars(select(Program.id).where(Program.id < created.json()["id"]))))
        assert created.json() in other.get(f"/api/v1/programs?offset={offset}").json()["items"]
        assert client.delete("/api/v1/auth/session").status_code == 204
        assert other.get("/api/v1/users/me").status_code == 401


def test_tutor_cannot_manage_programs_and_expired_sessions_fail(portal):
    client, engine, accounts, code = portal
    email = accounts["profesor"][1]
    assert login(client, email, headers={"Origin": "https://other.test"}).status_code == 403
    assert login(client, email, "incorrecta").status_code == 401
    assert login(client, email).status_code == 200
    assert client.get("/api/v1/programs").status_code == 403
    assert client.post("/api/v1/programs", json={"code": code, "name": "Prueba"}).status_code == 403

    with Session(engine) as db, db.begin():
        db.execute(update(LoginSession).where(
            LoginSession.token_hash == digest(client.cookies[COOKIE_NAME])
        ).values(expires_at=int(time()) - 1))
    assert client.get("/api/v1/users/me").status_code == 401


def test_login_attempts_are_limited(portal):
    client, _, accounts, _ = portal
    for _ in range(10):
        assert login(client, accounts["profesor"][1], "incorrecta").status_code == 401
    response = login(client, accounts["profesor"][1])
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "60"
