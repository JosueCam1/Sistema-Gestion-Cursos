import os
from io import BytesIO
from time import time
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from PIL import Image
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
            for role in ("administrador", "profesor", "estudiante"):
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


@pytest.mark.parametrize("role", ["profesor", "estudiante"])
def test_profile_preferences_are_self_service_but_identity_is_not(portal, role):
    client, _, accounts, _ = portal
    user_id, email = accounts[role]
    endpoint = "/api/v1/users/me"
    assert client.patch(endpoint, json={"locale": "en"}).status_code == 401
    assert login(client, email).json()["locale"] == "es"
    assert client.patch(endpoint, json={"locale": "en"}, headers={"Origin": "https://other.test"}).status_code == 403
    assert client.patch(endpoint, json={"name": "Otro nombre", "locale": "en"}).status_code == 403
    assert client.patch(endpoint, json={"email": "otro@example.com"}).status_code == 403
    assert client.patch(endpoint, json={"role": "administrador"}).status_code == 422
    assert client.patch(endpoint, json={"locale": "zz"}).status_code == 422
    assert client.get(endpoint).json()["locale"] == "es"
    assert client.put(f"/api/v1/academic/users/{user_id}", json={
        "name": "Otro nombre", "email": email, "role": role, "active": True,
    }).status_code == 403
    saved = client.patch(endpoint, json={"locale": "en"})
    assert saved.status_code == 200 and saved.json()["locale"] == "en"
    assert saved.json()["email"] == email and saved.json()["name"] == "Cuenta ficticia"
    assert client.get(endpoint + "/avatar").status_code == 404
    assert client.put(endpoint + "/avatar", content=b"not an image",
                      headers={"Content-Type": "image/png"}).status_code == 422
    assert client.put(endpoint + "/avatar", content=b"<svg/>",
                      headers={"Content-Type": "image/svg+xml"}).status_code == 415
    photo = BytesIO()
    Image.new("RGB", (640, 400), "blue").save(photo, "JPEG")
    uploaded = client.put(endpoint + "/avatar", content=photo.getvalue(),
                          headers={"Content-Type": "image/jpeg"})
    assert uploaded.status_code == 200 and uploaded.json()["avatar_version"]
    assert login(client, email).json()["avatar_version"] == uploaded.json()["avatar_version"]
    result = client.get(endpoint + "/avatar")
    assert result.headers["content-type"] == "image/png"
    assert result.headers["cache-control"] == "private, no-store"
    assert Image.open(BytesIO(result.content)).size == (320, 200)
    assert login(client, accounts["administrador"][1]).status_code == 200
    assert client.get(endpoint + "/avatar").status_code == 404
    assert login(client, email).json()["locale"] == "en"
    assert client.delete(endpoint + "/avatar").json()["avatar_version"] is None
    assert client.get(endpoint + "/avatar").status_code == 404


def test_admin_can_edit_own_identity_and_other_profiles(portal):
    client, _, accounts, suffix = portal
    endpoint = "/api/v1/users/me"
    admin_id, email = accounts["administrador"]
    professor_id, professor_email = accounts["profesor"]
    assert login(client, email).status_code == 200
    assert client.patch(endpoint, json={"email": professor_email}).status_code == 409
    new_email = f"nueva-{suffix.lower()}@example.com"
    result = client.patch(endpoint, json={"name": "Administración de prueba", "email": new_email})
    assert result.status_code == 200
    assert result.json()["id"] == admin_id and result.json()["email"] == new_email
    assert result.json()["roles"] == ["administrador"]
    edited = client.put(f"/api/v1/academic/users/{professor_id}", json={
        "name": "Docente de prueba", "email": professor_email, "role": "profesor", "active": True,
    })
    assert edited.status_code == 200 and edited.json()["name"] == "Docente de prueba"
    assert login(client, new_email).json()["name"] == "Administración de prueba"


def test_api_protects_authenticated_and_unauthenticated_responses(portal, monkeypatch):
    client, _, accounts, _ = portal
    assert client.get("/api/v1/docs").status_code == 404
    assert client.get("/api/v1/openapi.json").status_code == 404
    assert login(client, accounts["administrador"][1]).status_code == 200
    for response in (client.get("/api/v1/academic/users"), client.get("/api/v1/no-existe")):
        assert response.headers["cache-control"] == "private, no-store"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["x-frame-options"] == "DENY"
        assert response.headers["referrer-policy"] == "no-referrer"

    monkeypatch.setenv("API_DOCS_ENABLED", "true")
    with TestClient(main.create_app(), base_url=ORIGIN) as local:
        assert local.get("/api/v1/docs").status_code == 200
        assert local.get("/api/v1/openapi.json").status_code == 200
