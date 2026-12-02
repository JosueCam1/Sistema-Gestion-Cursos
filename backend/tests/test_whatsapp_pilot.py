import hmac
import json
import os
from datetime import datetime, timedelta, timezone
from time import time

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.main import create_app
from app.models import LoginSession, User, UserRole
from app.seed_whatsapp_pilot import ACCOUNTS, seed
from app.whatsapp_models import PilotActivity, PilotContact, PilotEnrollment, PilotInbound, PilotNotice, PilotSection

ORIGIN = "https://testserver"
BASE = "/api/v1/whatsapp"
PILOT = BASE + "/pilot"
PASSWORD = "password-for-fixtures"
PHONE_ID = "123456"
NUMBER = "12025550101"
SECRET = "test-signing-secret"


@pytest.fixture
def database(monkeypatch, tmp_path):
    url = os.getenv("PORTAL_TEST_DATABASE_URL", f"sqlite:///{tmp_path / 'whatsapp.db'}")
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("APP_ORIGIN", ORIGIN)
    monkeypatch.setenv("COOKIE_SECURE", "true")
    monkeypatch.setenv("WHATSAPP_PILOT_ENABLED", "true")
    monkeypatch.setenv("WHATSAPP_MODE", "simulation")
    command.upgrade(Config("alembic.ini"), "head")


@pytest.fixture
def client_factory(database):
    from contextlib import contextmanager

    @contextmanager
    def open_client():
        app = create_app()
        with TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN}) as client:
            with Session(app.state.engine) as db, db.begin():
                seed(db, PASSWORD)
            try:
                yield client
            finally:
                with Session(app.state.engine) as db, db.begin():
                    ids = db.scalars(select(User.id).where(User.email.in_([row[0] for row in ACCOUNTS]))).all()
                    section_ids = db.scalars(select(PilotEnrollment.section_id).where(
                        PilotEnrollment.user_id.in_(ids))).all()
                    db.execute(delete(PilotInbound).where(PilotInbound.message_id.in_(["wa-in-1", "wa-in-2"])))
                    for model in (PilotNotice, PilotEnrollment, PilotContact, LoginSession, UserRole):
                        db.execute(delete(model).where(model.user_id.in_(ids)))
                    db.execute(delete(PilotActivity).where(PilotActivity.section_id.in_(section_ids)))
                    db.execute(delete(PilotSection).where(PilotSection.id.in_(section_ids)))
                    db.execute(delete(User).where(User.id.in_(ids)))

    return open_client


def login(client, index):
    response = client.post("/api/v1/auth/session", json={"email": ACCOUNTS[index][0], "password": PASSWORD})
    assert response.status_code == 200, response.text


def configure_cloud(monkeypatch, age_days):
    values = {
        "MODE": "cloud", "PILOT_START": (datetime.now(timezone.utc) - timedelta(days=age_days)).isoformat(),
        "GRAPH_VERSION": "v27.0", "PHONE_ID": PHONE_ID, "ALLOWLIST": "+" + NUMBER,
        "TEMPLATE": "recordatorio_entrega", "LANGUAGE": "es", "TOKEN": "fake-cloud-token",
        "APP_SECRET": SECRET, "VERIFY_TOKEN": "verify-local-only",
    }
    for name, value in values.items():
        monkeypatch.setenv(f"WHATSAPP_{name}", value)


def webhook(client, **events):
    body = json.dumps({"object": "whatsapp_business_account", "entry": [{
        "changes": [{"field": "messages", "value": {"metadata": {"phone_number_id": PHONE_ID}, **events}}],
    }]}).encode()
    signature = "sha256=" + hmac.digest(SECRET.encode(), body, "sha256").hex()
    return client.post(BASE + "/webhook", content=body, headers={"X-Hub-Signature-256": signature})


def test_local_reminder_and_group_scope(client_factory):
    with client_factory() as client:
        assert client.get(PILOT + "/sections").status_code == 401
        login(client, 0)
        rows = client.get(PILOT + "/sections").json()
        section_id = next(row["id"] for row in rows if row["subject"] == "Metodología")
        invite = "https://chat.whatsapp.com/PilotoFicticioA123"
        uri = f"{PILOT}/sections/{section_id}/invite"
        assert client.put(uri, json={"url": "https://example.com/group"}).status_code == 422
        assert client.put(uri, json={"url": invite}).status_code == 200

        result = client.post(PILOT + "/reminders/run")
        assert result.json() == {"queued": 1, "sent": 1, "mode": "simulation"}
        assert client.post(PILOT + "/reminders/run").json()["queued"] == 0
        notice, = client.get(PILOT + "/notices").json()
        delivery_url = f"{PILOT}/notices/{notice['id']}/delivery"
        assert client.patch(delivery_url, json={"status": "entregado_simulado"}).status_code == 200
        assert client.patch(delivery_url, json={"status": "fallido_simulado"}).status_code == 409

        login(client, 1)
        assert client.get(PILOT + "/me/groups").json()[0]["invite_url"] == invite
        assert client.get(PILOT + "/me/notices").json()[0]["status"] == "entregado_simulado"
        assert client.post(PILOT + "/reminders/run").status_code == 403
        assert client.put(uri, json={"url": invite}).status_code == 403
        assert client.put(PILOT + "/me/consent", json={"enabled": False}).json() == {"enabled": False}
        assert "Borrador" in client.post(PILOT + "/me/assistant", json={"option": "plazos"}).json()["reply"]

        login(client, 2)
        assert client.get(PILOT + "/me/groups").json()[0]["invite_url"] is None
        assert client.get(PILOT + "/me/notices").json() == []
        answer = client.post(PILOT + "/me/assistant", json={"option": "pendientes"}).json()["reply"]
        assert "Ejercicios" in answer and "Borrador" not in answer


def test_cloud_request_delivery_reply_and_opt_out(client_factory, monkeypatch):
    configure_cloud(monkeypatch, age_days=1)
    outbound = []

    def fake_post(url, *, headers, json, timeout):
        outbound.append((url, headers, json))
        req = httpx.Request("POST", url)
        return httpx.Response(200, request=req, json={"messages": [{"id": f"wamid.{len(outbound)}"}]})

    monkeypatch.setattr("app.whatsapp_cloud.httpx.post", fake_post)
    with client_factory() as client:
        login(client, 0)
        challenge = client.get(BASE + "/webhook", params={
            "hub.mode": "subscribe", "hub.verify_token": "verify-local-only", "hub.challenge": "123",
        })
        assert challenge.text == "123"
        assert client.post(BASE + "/webhook", content=b"{}").status_code == 403
        assert client.post(PILOT + "/reminders/run").json()["sent"] == 1
        assert client.post(PILOT + "/reminders/run").json()["sent"] == 0
        url, headers, payload = outbound[0]
        assert url == f"https://graph.facebook.com/v27.0/{PHONE_ID}/messages"
        assert headers["Authorization"] == "Bearer fake-cloud-token"
        assert payload["to"] == NUMBER
        assert payload["template"]["name"] == "recordatorio_entrega"
        notice, = client.get(PILOT + "/notices").json()
        assert notice["status"] == "aceptado"
        assert webhook(client, statuses=[{"id": "wamid.1", "status": "delivered"}]).status_code == 200
        assert webhook(client, statuses=[{"id": "wamid.1", "status": "sent"}]).status_code == 200
        assert client.get(PILOT + "/notices").json()[0]["status"] == "entregado"

        inbound = {"id": "wa-in-1", "from": NUMBER, "type": "text",
                   "timestamp": str(int(time())), "text": {"body": "2"}}
        assert webhook(client, messages=[inbound]).status_code == 200
        assert webhook(client, messages=[inbound]).status_code == 200
        assert len(outbound) == 2
        assert "Borrador" in outbound[1][2]["text"]["body"]
        assert webhook(client, messages=[{**inbound, "id": "wa-in-2", "text": {"body": "BAJA"}}]).status_code == 200
        login(client, 1)
        assert client.get(PILOT + "/me/consent").json() == {"enabled": False}


def test_cloud_does_not_send_after_thirty_days(client_factory, monkeypatch):
    configure_cloud(monkeypatch, age_days=30)

    def unexpected(*args, **kwargs):
        pytest.fail("Se intentó enviar un mensaje con el piloto vencido.")

    monkeypatch.setattr("app.whatsapp_cloud.httpx.post", unexpected)
    with client_factory() as client:
        login(client, 0)
        assert client.post(PILOT + "/reminders/run").status_code == 410
        assert webhook(client).status_code == 410
        assert client.get(PILOT + "/notices").json() == []
