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
    followup = client.post(endpoint, json={"question": "Dame otro ejemplo con una biblioteca",
                                             "context_item_id": topic}).json()
    assert followup["mode"] == "ai" and [row["id"] for row in followup["sources"]] == [topic]
    for blocked_context in (private, draft):
        refused = client.post(endpoint, json={"question": "Dame un ejemplo con una biblioteca",
                                               "context_item_id": blocked_context}).json()
        assert all(row["id"] != blocked_context for row in refused["sources"])
    for blocked in (private, draft):
        denied = client.post(endpoint, json={"question":"Explícame el alcance", "item_id":blocked}).json()
        assert not denied["sources"]
    result = client.post(endpoint, json={"question":"¿Cuál tarea vence mañana?"}).json()
    assert result["mode"] == "records" and result["sources"][0]["id"] == task
    assert "15:00" in result["reply"]
    missing = client.post(endpoint, json={"question":"Cuéntame la historia de Napoleón"}).json()
    assert not missing["sources"] and len(calls) == 2
    submit(client, "Explícame el alcance del proyecto", event="not-linked")
    assert sent == []
    submit(client, issue(client))
    submit(client, "Explícame el alcance del proyecto", event="free-text")
    submit(client, "Explícame el alcance del proyecto", event="free-text")
    assert len(sent) == 2 and len(calls) == 3
    assert "Fuente: Alcance del proyecto" in sent[-1]["text"]["body"]
    assert "confidencial" not in sent[-1]["text"]["body"]

    # Both channels should acknowledge a courtesy before calling the model.
    def no_planning(*_args):
        pytest.fail("A standalone thank-you must not call the planner")

    monkeypatch.setenv("NORA_TOOL_MODE", "true")
    monkeypatch.setattr("app.nora_tools.model_plan", no_planning)
    for index, thanks in enumerate(("Gracias", "\u00a1Much\u00edsimas gracias, Nora! \U0001f64c", "Gracias por la explicaci\u00f3n, me sirvi\u00f3")):
        result = client.post(endpoint, json={"question": thanks}).json()
        assert result["reply"] == "\u00a1De nada!" and result["sources"] == []
        submit(client, thanks, event=f"thanks-{index}")
        assert sent[-1]["text"]["body"] == "\u00a1De nada!"

    monkeypatch.setattr("app.nora_tools.model_plan", lambda *_args: "GUIA")
    question = "Gracias. \u00bfCu\u00e1l tarea vence ma\u00f1ana?"
    result = client.post(endpoint, json={"question": question}).json()
    assert result["mode"] == "records" and result["sources"][0]["id"] == task
    submit(client, question, event="thanks-with-question")
    assert "Plan inicial" in sent[-1]["text"]["body"]
    result = client.post(endpoint, json={"question": "Gracias, \u00bfqui\u00e9n eres?"}).json()
    assert result["reply"].startswith("Soy Nora")


def test_nora_tool_mode_uses_model_and_only_student_visible_rows(registered, monkeypatch):
    from app import nora_tools

    client, _, _ = registered
    monkeypatch.setenv("NORA_TOOL_MODE", "true")
    calls = []

    def choose(question, previous):
        calls.append((question, previous))
        return "TAREAS"

    monkeypatch.setattr(nora_tools, "model_plan", choose)
    enter(client, "admin")
    courses = [identifier(client.post(ACADEMIC + "/sections", json={
        "subject": label, "section": "A", "term": "Demo",
    })) for label in ("Metodos de investigacion", "Curso privado")]
    people = {row["email"]: row["id"] for row in client.get(ACADEMIC + "/users").json()}
    assert client.put(f"{ACADEMIC}/sections/{courses[0]}/members/{people['aspirante@example.com']}").status_code == 200
    for course in courses:
        assert client.put(f"{ACADEMIC}/sections/{course}/members/{people['tutor@example.com']}").status_code == 200
    enter(client, "tutor")

    def task(course, title, published=True):
        data = dict(kind="tarea", title=title, body="Trabaja con tus apuntes.", published=published,
                    starts_at=f"{day_now() + timedelta(days=1)}T15:00:00-05:00")
        return identifier(client.post(f"{ACADEMIC}/sections/{course}/items", json=data))

    visible = task(courses[0], "Entrega autorizada")
    task(courses[0], "Borrador", False)
    private = task(courses[1], "Entrega privada")
    enter(client, "aspirante")
    endpoint = PILOT + "/me/question"
    question = "Con que me tengo que poner al dia?"
    data = client.post(endpoint, json={"question": question}).json()
    assert data["mode"] == "records" and data["lookup"] == "model"
    assert data["action"]["page"] == "tareas"
    assert [r["id"] for r in data["sources"]] == [visible]
    assert calls[-1] == (question, None)
    data = client.post(endpoint, json={"question": "Y solo las de Metodos de investigacion?",
                                      "previous_question": question}).json()
    assert [r["id"] for r in data["sources"]] == [visible]
    data = client.post(endpoint, json={"question": question, "item_id": private}).json()
    assert not data["sources"] and "privada" not in data["reply"]
    monkeypatch.setattr(nora_tools, "model_plan", lambda *_: None)
    data = client.post(endpoint, json={"question": "me ayudas encontrando mis asignaciones?"}).json()
    assert data["lookup"] == "portal" and [r["id"] for r in data["sources"]] == [visible]


def test_nora_combines_own_grades_and_teachers_even_when_model_picks_only_grades(registered, monkeypatch):
    from app import nora_tools

    client, _, _ = registered
    monkeypatch.setenv("NORA_TOOL_MODE", "true")
    monkeypatch.setattr(nora_tools, "model_plan", lambda *_: "NOTAS")
    enter(client, "admin")
    subjects = ["Metodos de investigacion", "Gestion de proyectos", "Seccion ajena"]
    courses = [identifier(client.post(ACADEMIC + "/sections", json={
        "subject": label, "section": "A", "term": "Demo",
    })) for label in subjects]
    people = {row["email"]: row["id"] for row in client.get(ACADEMIC + "/users").json()}
    student = people["aspirante@example.com"]
    for course in courses[:2]:
        assert client.put(f"{ACADEMIC}/sections/{course}/members/{student}").status_code == 200
    for course in courses:
        assert client.put(f"{ACADEMIC}/sections/{course}/members/{people['tutor@example.com']}").status_code == 200
    enter(client, "tutor")
    item_id = identifier(client.post(f"{ACADEMIC}/sections/{courses[0]}/items",
                         json=dict(kind="tarea", title="Borrador", body="Actividad de prueba", published=True)))
    assert client.put(f"{ACADEMIC}/items/{item_id}/grades/{student}", json={"score":92}).status_code < 300
    enter(client, "aspirante")
    endpoint = PILOT + "/me/question"
    query = "Puedes darme todas las notas de mis materios y los profesores que las imparten"
    result = client.post(endpoint, json={"question": query}).json()
    assert "92/100" in result["reply"] and "Docentes:" in result["reply"]
    assert "Gestion de proyectos" in result["reply"] and "aún no hay notas publicadas" in result["reply"]
    assert "Seccion ajena" not in result["reply"]
    direct = client.post(endpoint, json={"question": "que profesores me dan clases?"}).json()
    assert "Docentes:" in direct["reply"] and "Tus clases programadas" not in direct["reply"] and "92/100" not in direct["reply"]
    reply = client.post(endpoint, json={"question": "Y solo los de Metodos de investigacion?",
                        "previous_question": "que profesores me dan clases?"}).json()["reply"]
    assert "Metodos de investigacion" in reply and "Gestion de proyectos" not in reply


def test_registered_test_recipient_limits_linking_and_webhook(registered, monkeypatch):
    from app.whatsapp_cloud import CloudSettings

    client, source, sent = registered
    monkeypatch.setenv("WHATSAPP_TEST_RECIPIENT", "+12025550109")
    with pytest.raises(ValueError, match="WHATSAPP_TEST_RECIPIENT"):
        CloudSettings.from_env()
    monkeypatch.setenv("WHATSAPP_TEST_RECIPIENT", "+" + PRIMARY)
    client.app.state.whatsapp_cloud = CloudSettings.from_env()
    enter(client, "aspirante")
    change_number(source, "+" + REPLACEMENT)
    assert client.post(LINK, json={}).status_code == 422
    change_number(source, "+" + PRIMARY)
    code = issue(client)
    submit(client, code, sender=REPLACEMENT, event="blocked-test-recipient")
    assert sent == [] and not client.get(LINK).json()["linked"]
    submit(client, code, sender=PRIMARY, event="allowed-test-recipient")
    assert len(sent) == 1 and client.get(LINK).json()["linked"]
