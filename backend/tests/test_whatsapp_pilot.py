import hmac
import json
import os
from datetime import datetime, timedelta, timezone
from time import time
from uuid import uuid4

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.main import create_app
from app.academic_email import EmailNotice
from app.academic_models import (
    AcademicAttendance, AcademicComment, AcademicCover, AcademicFile, AcademicGrade,
    AcademicItem, AcademicNotice, AcademicSubmission, TeachingAssignment,
)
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
    def open_client(*, connected_tasks=True):
        app = create_app()
        with TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN}) as client:
            with Session(app.state.engine) as db, db.begin():
                seed(db, PASSWORD, connected_tasks=connected_tasks)
            try:
                yield client
            finally:
                with Session(app.state.engine) as db, db.begin():
                    ids = db.scalars(select(User.id).where(User.email.in_([row[0] for row in ACCOUNTS]))).all()
                    section_ids = db.scalars(select(PilotEnrollment.section_id).where(
                        PilotEnrollment.user_id.in_(ids))).all()
                    db.execute(delete(PilotInbound).where(PilotInbound.message_id.in_(["wa-in-1", "wa-in-2"])))
                    item_ids = db.scalars(select(AcademicItem.id).where(AcademicItem.section_id.in_(section_ids))).all()
                    for model in (AcademicAttendance, AcademicComment, AcademicFile, AcademicGrade, AcademicSubmission):
                        db.execute(delete(model).where(model.item_id.in_(item_ids)))
                    for model in (AcademicCover, AcademicNotice):
                        db.execute(delete(model).where(model.section_id.in_(section_ids)))
                    for model in (EmailNotice, PilotNotice, PilotEnrollment, PilotContact, LoginSession, UserRole, TeachingAssignment):
                        db.execute(delete(model).where(model.user_id.in_(ids)))
                    db.execute(delete(PilotActivity).where(PilotActivity.section_id.in_(section_ids)))
                    db.execute(delete(AcademicItem).where(AcademicItem.id.in_(item_ids), AcademicItem.parent_id.is_not(None)))
                    db.execute(delete(AcademicItem).where(AcademicItem.id.in_(item_ids)))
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
        # An oversized event is declined before processing by the webhook.
        oversized = client.post(BASE + "/webhook", content=(b" " * 65536 for _ in range(17)))
        assert oversized.status_code == 413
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


def test_email_publications_and_reminders(client_factory, monkeypatch):
    monkeypatch.setenv("ACADEMIC_EMAIL_ENABLED", "true")
    monkeypatch.setenv("ACADEMIC_EMAIL_MODE", "simulation")
    base = "/api/v1/notifications/email"
    with client_factory() as client:
        login(client, 2)
        assert client.post(base + "/run").status_code == 403
        login(client, 0)
        with Session(client.app.state.engine) as db:
            section = db.scalar(select(PilotSection.id).where(PilotSection.section == "A"))
        for category in ("Asignación", "Anuncio", "Aviso académico"):
            data = {"event_id": str(uuid4()), "section_id": section, "category": category,
                    "title": "Prueba", "message": "Mensaje de prueba."}
            response = client.post(base + "/publications", json=data)
            assert response.status_code == 202, response.text
            assert response.json() == {"queued": 1}
            assert client.post(base + "/publications", json=data).json() == {"queued": 0}
        invalid = client.post(base + "/publications", json={**data, "title": ""})
        assert invalid.status_code == 422
        combined = client.post(base + "/run-all").json()
        assert combined["whatsapp"] == {"queued": 1, "sent": 1, "mode": "simulation"}
        result = combined["email"]
        assert result == {"mode": "simulation", "reminders": 2, "processed": {"simulado": 5}}
        again = client.post(base + "/run-all").json()
        assert again["email"]["processed"] == {}
        assert again["whatsapp"]["sent"] == 0
        with Session(client.app.state.engine) as db:
            rows = db.execute(select(EmailNotice.event_key, User.email)
                              .join(User, User.id == EmailNotice.user_id)).all()
            publications = [email for key, email in rows if key.startswith("publication:")]
            reminders = {email for key, email in rows if key.startswith("deadline:")}
            assert publications == [ACCOUNTS[1][0]] * 3
            assert reminders == {ACCOUNTS[1][0], ACCOUNTS[2][0]}


def test_academic_roles_calendar_content_and_private_feedback(client_factory):
    base = "/api/v1/academic"
    with client_factory(connected_tasks=False) as client:
        login(client, 0)
        accounts = client.get(base + "/users").json()
        student_id = next(row["id"] for row in accounts if row["email"] == ACCOUNTS[1][0])
        courses = client.get(base + "/sections").json()
        a = next(row["id"] for row in courses if row["section"] == "A")
        b = next(row["id"] for row in courses if row["section"] == "B")

        login(client, 3)
        assert client.get(base + "/users").status_code == 403
        assert [row["id"] for row in client.get(base + "/sections").json()] == [a]
        payload = {"title": "Tema de investigación", "kind": "tema", "published": True}
        assert client.post(f"{base}/sections/{b}/items", json=payload).status_code == 404
        topic = client.post(f"{base}/sections/{a}/items", json=payload).json()
        due = (datetime.now(timezone.utc) + timedelta(hours=8)).isoformat()
        task = {"title": "Pregunta de investigación", "kind": "cuestionario",
                "parent_id": topic["id"], "body": "Formula tu pregunta.", "starts_at": due, "published": True}
        response = client.post(f"{base}/sections/{a}/items", json=task)
        assert response.status_code == 201, response.text
        exam = response.json()
        uri = f"{base}/items/{exam['id']}"
        assert client.put(uri + "/file?filename=guia.pdf", content=b"%PDF-ficticio",
                          headers={"Content-Type": "application/pdf"}).status_code == 204
        assert client.post(f"{base}/sections/{a}/notices", json={
            "title": "Aviso del curso", "body": "Revisa las indicaciones.",
        }).json() == {"recipients": 1}
        assert client.put(f"{base}/sections/{a}/cover", json={"url": "https://example.com/portada.png"}).status_code == 200
        assert client.post(f"{base}/sections/{a}/cover/approve").status_code == 403
        with Session(client.app.state.engine) as db:
            reminder = db.scalar(select(PilotActivity).where(PilotActivity.academic_item_id == exam["id"]))
            assert reminder and reminder.enabled

        teacher_summary = client.get(base + "/overview").json()
        assert teacher_summary["metrics"]["sections"] == 1
        assert teacher_summary["metrics"]["assessments"] == 1
        assert [row["id"] for row in teacher_summary["upcoming"]] == [exam["id"]]

        login(client, 2)
        unrelated_summary = client.get(base + "/overview").json()
        assert unrelated_summary["metrics"]["assessments"] == 0
        assert unrelated_summary["upcoming"] == []
        assert client.get(uri + "/file").status_code == 404
        assert client.get(f"{base}/sections/{a}/items").status_code == 404
        assert client.get(base + "/inbox").json() == []

        login(client, 1)
        student_summary = client.get(base + "/overview").json()
        assert student_summary["metrics"]["assessments"] == 1
        assert student_summary["metrics"]["notices"] == 1
        assert student_summary["upcoming"][0]["id"] == exam["id"]
        assert client.get(f"{base}/sections/{a}/items").json()[-1]["has_file"] is True
        assert client.get(uri + "/file").content == b"%PDF-ficticio"
        assert client.get(base + "/inbox").json()[0]["title"] == "Aviso del curso"
        assert client.post(uri + "/submissions", json={"body": "Mi pregunta"}).status_code == 201
        assert client.post(uri + "/submissions", json={"body": "Duplicada"}).status_code == 409
        assert client.post(f"{base}/items/{topic['id']}/comments",
                           json={"body": "Solicito una aclaración."}).status_code == 201

        login(client, 3)
        assert client.get(base + "/inbox").json()[0]["source"] == "estudiante"
        assert client.put(uri + f"/grades/{student_id}", json={
            "score": 94, "rubric": "Claridad", "feedback": "Buena formulación",
        }).status_code == 200
        assert client.put(f"{base}/items/{topic['id']}", json={**payload, "published": False}).status_code == 200
        with Session(client.app.state.engine) as db:
            assert db.scalar(select(PilotActivity.enabled).where(PilotActivity.academic_item_id == exam["id"])) is False

        login(client, 1)
        hidden_summary = client.get(base + "/overview").json()
        assert hidden_summary["metrics"]["assessments"] == 0
        assert hidden_summary["upcoming"] == []
        assert client.get(uri + "/grades").status_code == 404
        assert client.get(uri + "/file").status_code == 404
        login(client, 0)
        assert client.post(f"{base}/sections/{a}/cover/approve").status_code == 200
        assert client.put(f"{base}/users/{student_id}/password", json={"password": "new-test-password-2026"}).status_code == 204
        assert client.post("/api/v1/auth/session", json={
            "email": ACCOUNTS[1][0], "password": PASSWORD,
        }).status_code == 401

def test_student_links_only_the_verified_number_and_can_unlink(client_factory, monkeypatch):
    from urllib.parse import parse_qs, urlsplit

    configure_cloud(monkeypatch, age_days=1)
    other_number = "12025550102"
    new_number = "12025550103"
    monkeypatch.setenv("WHATSAPP_ALLOWLIST", f"{NUMBER},{other_number},{new_number}")
    monkeypatch.setenv("WHATSAPP_BUSINESS_NUMBER", "+12025550109")
    outbound = []

    def fake_post(url, *, headers, json, timeout):
        outbound.append(json)
        return httpx.Response(200, request=httpx.Request("POST", url),
                              json={"messages": [{"id": "test-confirmation"}]})

    monkeypatch.setattr("app.whatsapp_cloud.httpx.post", fake_post)
    with client_factory() as client:
        uri = PILOT + "/me/link"
        assert client.get(uri).status_code == 401
        login(client, 3)
        assert client.post(uri, json={"number": "+" + new_number}).status_code == 403
        login(client, 1)
        assert client.post(uri, json={"number": "+12025550999"}).status_code == 422
        assert client.get(PILOT + "/mode").json()["link_available"]

        def issue(number):
            response = client.post(uri, json={"number": "+" + number})
            assert response.status_code == 201, response.text
            result = response.json()
            url = urlsplit(result["url"])
            assert (url.hostname, url.path) == ("wa.me", "/12025550109")
            return result["request_id"], parse_qs(url.query)["text"][0]

        def confirm(number, text):
            assert webhook(client, messages=[{"id": "wa-link", "from": number, "type": "text",
                           "timestamp": str(int(time())), "text": {"body": text}}]).status_code == 200

        _, reserved = issue(other_number)
        confirm(other_number, reserved)
        assert outbound == []
        _, old = issue(new_number)
        identifier, latest = issue(new_number)
        confirm(new_number, old)
        confirm(NUMBER, latest)
        assert client.get(uri).json()["last_digits"] == NUMBER[-4:]
        assert outbound == []

        confirm(new_number, latest)
        confirm(new_number, latest)
        assert len(outbound) == 1 and outbound[0]["to"] == new_number
        assert client.get(uri).json() == {
            "linked": True, "last_digits": new_number[-4:], "enabled": False, "last_link_id": identifier,
        }
        assert client.put(PILOT + "/me/consent", json={"enabled": True}).json() == {"enabled": True}
        _, expired = issue(new_number)
        import app.whatsapp_links as links
        clock = time()
        monkeypatch.setattr(links, "time", lambda: clock + 601)
        confirm(new_number, expired)
        assert len(outbound) == 1
        assert client.delete(uri).status_code == 204
        assert not client.get(uri).json()["linked"]
        assert client.post(PILOT + "/me/assistant", json={"option": "plazos"}).status_code == 200
        login(client, 2)
        assert client.get(uri).json()["last_digits"] == other_number[-4:]


def test_assistant_uses_only_current_academic_records(client_factory):
    with client_factory() as client:
        base = "/api/v1/academic"
        login(client, 3)
        section, = client.get(base + "/sections").json()
        course = f"{base}/sections/{section['id']}"
        soon = (datetime.now(timezone.utc) + timedelta(hours=5)).isoformat()
        draft = {"kind": "tarea", "starts_at": soon, "published": False, "title": "No publicada"}
        assert client.post(course + "/items", json=draft).status_code == 201
        visible = {**draft, "title": "Entrega ya resuelta", "published": True}
        item = client.post(course + "/items", json=visible).json()
        assert client.post(course + "/notices", json={
            "title": "Nuevo plazo", "body": "Detalle privado que solo se lee en el portal.",
        }).status_code == 201

        login(client, 1)
        def reply(option):
            response = client.post(PILOT + "/me/assistant", json={"option": option})
            assert response.status_code == 200
            return response.json()["reply"]
        assert "Entrega ya resuelta" in reply("pendientes")
        assert client.post(f"{base}/items/{item['id']}/submissions", json={"body": "Respuesta"}).status_code == 201
        upcoming = reply("plazos")
        assert "Borrador del proyecto" in upcoming and "Ecuador" in upcoming
        assert not any(label in upcoming for label in ("Entrega ya resuelta", "No publicada", "Ejercicios"))
        assert "Nuevo plazo" in reply("avisos")
        assert "Detalle privado" not in reply("avisos")

        login(client, 2)
        assert "Nuevo plazo" not in reply("avisos")
        assert "Ejercicios" in reply("pendientes")


def test_nora_chat_shortcut_and_context_respect_enrollment(client_factory, monkeypatch):
    configure_cloud(monkeypatch, age_days=1)
    monkeypatch.setenv("WHATSAPP_BUSINESS_NUMBER", "+12025550109")
    sent = []

    def fake_post(url, *, headers, json, timeout):
        sent.append(json)
        return httpx.Response(200, request=httpx.Request("POST", url), json={"messages": [{"id": "test-context"}]})

    monkeypatch.setattr("app.whatsapp_cloud.httpx.post", fake_post)
    with client_factory() as client:
        chat = PILOT + "/me/chat"
        assert client.get(chat).status_code == 401
        login(client, 3)
        assert client.get(chat).status_code == 403
        section, = client.get("/api/v1/academic/sections").json()
        creation = f"/api/v1/academic/sections/{section['id']}/items"
        topic = client.post(creation, json={"title": "Tema contextual", "kind": "tema",
                                           "body": "Texto para leer solo en el portal", "published": True}).json()
        draft = client.post(creation, json={"title": "Borrador contextual", "kind": "tema",
                                           "published": False}).json()
        login(client, 1)
        assert client.get(chat).json() == {"url": "https://wa.me/12025550109"}
        uri = PILOT + "/me/assistant"
        def detail(item):
            reply = client.post(uri, json={"option": "detalle", "item_id": item["id"]})
            assert reply.status_code == 200
            return reply.json()["reply"]
        assert "Tema contextual" in detail(topic)
        assert "Texto para leer solo en el portal" not in detail(topic)
        assert "Borrador contextual" not in detail(draft)
        assert client.post(uri, json={"option": "detalle"}).status_code == 422

        inbound = {"id": "wa-in-1", "from": NUMBER, "type": "text",
                   "timestamp": str(int(time())), "text": {"body": f"NORA {topic['id']}"}}
        assert webhook(client, messages=[inbound]).status_code == 200
        assert len(sent) == 1 and "Tema contextual" in sent[0]["text"]["body"]
        login(client, 2)
        assert client.get(chat).json() == {"url": None}
        assert "Tema contextual" not in detail(topic)
