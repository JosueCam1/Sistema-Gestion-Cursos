"""The official webhook uses real stored scope; only the network transport is fake."""
from datetime import timedelta
from time import time
from urllib.parse import parse_qs, urlsplit

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.admissions import day_now
from app.main import create_app
from app.whatsapp_models import PilotContact
from app.whatsapp_registry import normalize_registered_phone
from test_native_admissions import ORIGIN, enter, identifier, seed_auth, seed_native
from test_whatsapp_pilot import PILOT, configure_cloud, webhook

ACADEMIC = "/api/v1/academic"
LINK = PILOT + "/me/link"
PRIMARY = "593991234567"
REPLACEMENT = "593981234568"


@pytest.fixture
def registered(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'portal.db'}")
    url = f"sqlite:///{tmp_path / 'native.db'}"
    monkeypatch.setenv("MIL22_NATIVE_DATABASE_URL", url)
    monkeypatch.setenv("WHATSAPP_PILOT_ENABLED", "true")
    monkeypatch.setenv("APP_ORIGIN", ORIGIN)
    monkeypatch.setenv("COOKIE_SECURE", "true")
    configure_cloud(monkeypatch, age_days=100)
    monkeypatch.setenv("WHATSAPP_CLOUD_SCOPE", "registered")
    monkeypatch.setenv("WHATSAPP_BUSINESS_NUMBER", "+12025550109")
    monkeypatch.delenv("WHATSAPP_ALLOWLIST")
    monkeypatch.delenv("WHATSAPP_PILOT_START")
    sent = []

    def fake_post(url, *, headers, json, timeout):
        sent.append(json)
        return httpx.Response(200, request=httpx.Request("POST", url),
                              json={"messages": [{"id": f"fake-{len(sent)}"}]})

    monkeypatch.setattr("app.whatsapp_cloud.httpx.post", fake_post)
    source = seed_native(url)
    command.upgrade(Config("alembic.ini"), "head")
    with TestClient(create_app(), base_url=ORIGIN, headers={"Origin": ORIGIN}) as client:
        seed_auth(client.app.state.engine)
        yield client, source, sent
    source.dispose()


def change_number(source, value, email="aspirante@example.com"):
    with source.begin() as conn:
        conn.execute(text("UPDATE USUARIOS SET TELEFONO=:value WHERE EMAIL=:email"),
                     {"value": value, "email": email})


def submit(client, body, sender=PRIMARY, event="id-1"):
    response = webhook(client, messages=[{"id": event, "from": sender, "type": "text",
                      "timestamp": str(int(time())), "text": {"body": body}}])
    assert response.status_code == 200


def issue(client):
    r = client.post(LINK, json={})
    assert r.status_code == 201, r.text
    return parse_qs(urlsplit(r.json()["url"]).query)["text"][0]


def test_registered_phone_and_live_revocation(registered):
    client, source, sent = registered
    assert normalize_registered_phone(" 099 123-4567 ") == "+" + PRIMARY
    assert normalize_registered_phone("00593991234567") == "+" + PRIMARY
    assert normalize_registered_phone("22134567") is None
    assert normalize_registered_phone("099 123-4567 ext 8") is None
    enter(client, "aspirante")
    assert client.get(PILOT + "/mode").json()["scope"] == "registered"
    assert client.get(PILOT + "/mode").json()["expires_at"] is None
    assert client.get(LINK).json()["registered_last_digits"] is None
    assert client.post(LINK, json={}).status_code == 422
    change_number(source, "099 123-4567")
    assert client.get(LINK).json()["registered_last_digits"] == PRIMARY[-4:]
    with Session(client.app.state.engine) as db, db.begin():
        user_id = db.execute(text("SELECT id FROM users WHERE email='aspirante@example.com'")).scalar_one()
        db.add(PilotContact(user_id=user_id, number="+" + PRIMARY, opted_in=True))
    assert not client.get(LINK).json()["linked"]
    submit(client, "5", event="no-verified-owner")
    assert sent == []
    assert client.post(LINK, json={"number": "+" + REPLACEMENT}).status_code == 422
    code = issue(client)
    assert client.post("/api/v1/whatsapp/webhook", content=b"{}", headers={
        "X-Hub-Signature-256": "sha256=bad"}).status_code == 403
    submit(client, code, REPLACEMENT)
    assert not client.get(LINK).json()["linked"]
    submit(client, code)
    submit(client, code)
    assert client.get(LINK).json()["linked"]
    assert client.get(PILOT + "/me/chat").json()["url"] == "https://wa.me/12025550109"
    assert not client.get(LINK).json()["enabled"]
    assert len(sent) == 1 and sent[0]["to"] == PRIMARY
    submit(client, "5", event="state")
    submit(client, "5", event="state")
    assert len(sent) == 2 and "inscripción" in sent[-1]["text"]["body"]
    assert client.put(PILOT + "/me/consent", json={"enabled": True}).status_code == 200
    change_number(source, "+" + REPLACEMENT)
    submit(client, "5", event="after-number-change")
    assert len(sent) == 2
    assert not client.get(LINK).json()["linked"]
    assert client.put(PILOT + "/me/consent", json={"enabled": True}).status_code == 404
    code = issue(client)
    with source.begin() as conn:
        conn.execute(text("UPDATE USUARIOS SET ACTIVO=0 WHERE EMAIL='aspirante@example.com'"))
    submit(client, code, REPLACEMENT)
    assert len(sent) == 2 and not client.get(LINK).json()["linked"]


def test_classroom_context_reminders_and_opt_out(registered):
    client, source, sent = registered
    change_number(source, "+" + PRIMARY)
    enter(client, "admin")
    course = identifier(client.post(ACADEMIC + "/sections", json={
        "subject": "Métodos", "section": "A", "term": "Demo",
    }))
    people = {row["email"]: row["id"] for row in client.get(ACADEMIC + "/users").json()}
    student = people["aspirante@example.com"]
    teacher = people["tutor@example.com"]
    for account in (student, teacher):
        assert client.put(f"{ACADEMIC}/sections/{course}/members/{account}").status_code == 200
    enter(client, "tutor")
    task = identifier(client.post(f"{ACADEMIC}/sections/{course}/items", json={
        "kind": "tarea", "title": "Entrega experimental", "published": True,
        "starts_at": f"{day_now() + timedelta(days=1)}T14:00:00-05:00",
    }))
    enter(client, "aspirante")
    submit(client, issue(client))
    submit(client, f"NORA {task}", event="private-task")
    assert "Entrega experimental" in sent[-1]["text"]["body"]
    submit(client, "plazos", event="aula-and-admisiones")
    assert "Aula académica" in sent[-1]["text"]["body"]
    assert "Entrega experimental" in sent[-1]["text"]["body"]
    enter(client, "admin")
    assert client.post(PILOT + "/reminders/run").json()["sent"] == 0
    enter(client, "aspirante")
    assert client.put(PILOT + "/me/consent", json={"enabled": True}).status_code == 200
    enter(client, "admin")
    assert client.post(PILOT + "/reminders/run").json()["sent"] == 1
    assert sent[-1]["type"] == "template" and sent[-1]["to"] == PRIMARY
    assert client.post(PILOT + "/reminders/run").json()["sent"] == 0
    assert client.put(f"{ACADEMIC}/access/{student}", json={"enabled": False}).status_code == 200
    submit(client, f"NORA {task}", event="revoked-task")
    assert "no está disponible" in sent[-1]["text"]["body"]
    submit(client, "BAJA", event="stop")
    assert "Desactivamos" in sent[-1]["text"]["body"]
    enter(client, "aspirante")
    assert not client.get(LINK).json()["enabled"]


def test_registered_chat_can_start_before_approval_of_reminder_template(registered, monkeypatch):
    from app.whatsapp_cloud import CloudSettings

    client, source, sent = registered
    monkeypatch.delenv("WHATSAPP_TEMPLATE")
    monkeypatch.delenv("WHATSAPP_LANGUAGE")
    client.app.state.whatsapp_cloud = CloudSettings.from_env()
    change_number(source, "+" + PRIMARY)
    enter(client, "aspirante")
    mode = client.get(PILOT + "/mode").json()
    assert mode["link_available"] and not mode["reminders_available"]
    submit(client, issue(client))
    assert len(sent) == 1
    enter(client, "admin")
    assert client.post(PILOT + "/reminders/run").status_code == 409
    assert len(sent) == 1


def test_conversational_nora_across_web_and_verified_whatsapp(registered, monkeypatch):
    from app import nora_chat

    client, source, sent = registered
    change_number(source, "+" + PRIMARY)
    monkeypatch.setenv("NORA_WHATSAPP_CHAT_ENABLED", "true")
    calls = []

    def fake_model(question, rows):
        calls.append((question, [row.title for row in rows]))
        return "El alcance delimita lo que se va a entregar."

    monkeypatch.setattr(nora_chat, "ask_model", fake_model)
    enter(client, "admin")
    courses = [identifier(client.post(ACADEMIC + "/sections", json={
        "subject": "Gestión", "section": label, "term": "Demo",
    })) for label in ("A", "B")]
    people = {row["email"]: row["id"] for row in client.get(ACADEMIC + "/users").json()}
    assert client.put(f"{ACADEMIC}/sections/{courses[0]}/members/{people['aspirante@example.com']}").status_code == 200
    for course in courses:
        assert client.put(f"{ACADEMIC}/sections/{course}/members/{people['tutor@example.com']}").status_code == 200
    enter(client, "tutor")
    def item(course, **body):
        return identifier(client.post(f"{ACADEMIC}/sections/{course}/items", json=body))
    topic = item(courses[0], kind="tema", title="Alcance del proyecto", body="El alcance delimita lo que se va a entregar.", published=True)
    private = item(courses[1], kind="tema", title="Alcance confidencial", body="No pertenece a este grupo.", published=True)
    draft = item(courses[0], kind="tema", title="Alcance no publicado", body="Solo para el docente.", published=False)
    task = item(courses[0], kind="tarea", title="Plan inicial", body="Prepara tu plan.", published=True,
                starts_at=f"{day_now() + timedelta(days=1)}T15:00:00-05:00")
    enter(client, "aspirante")
    endpoint = PILOT + "/me/question"
    result = client.post(endpoint, json={"question":"Explícame el alcance del proyecto"}).json()
    assert result["mode"] == "ai" and [row["id"] for row in result["sources"]] == [topic]
    for blocked in (private, draft):
        denied = client.post(endpoint, json={"question":"Explícame el alcance", "item_id":blocked}).json()
        assert not denied["sources"]
    result = client.post(endpoint, json={"question":"¿Cuál tarea vence mañana?"}).json()
    assert result["mode"] == "records" and result["sources"][0]["id"] == task
    assert "15:00" in result["reply"]
    missing = client.post(endpoint, json={"question":"Cuéntame la historia de Napoleón"}).json()
    assert not missing["sources"] and len(calls) == 1
    submit(client, "Explícame el alcance del proyecto", event="not-linked")
    assert sent == []
    submit(client, issue(client))
    submit(client, "Explícame el alcance del proyecto", event="free-text")
    submit(client, "Explícame el alcance del proyecto", event="free-text")
    assert len(sent) == 2 and len(calls) == 2
    assert "Fuente: Alcance del proyecto" in sent[-1]["text"]["body"]
    assert "confidencial" not in sent[-1]["text"]["body"]
