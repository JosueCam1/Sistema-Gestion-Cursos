"""Verify both delivery queues with a provider double; no network or secrets."""
from smtplib import SMTPException

import pytest
from sqlalchemy import text

from app.academic_email import SMTPConfig, transport
from app.email_worker import process_cycle
from test_native_admissions import enter, native


def configure(monkeypatch, tls="starttls", allowlist="aspirante@example.com"):
    monkeypatch.setenv("ACADEMIC_EMAIL_ENABLED", "true")
    monkeypatch.setenv("ACADEMIC_EMAIL_MODE", "smtp")
    monkeypatch.setenv("ACADEMIC_SMTP_TLS", tls)
    monkeypatch.setenv("ACADEMIC_SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("ACADEMIC_SMTP_FROM", "avisos@example.com")
    monkeypatch.setenv("ACADEMIC_SMTP_USER", "dummy")
    monkeypatch.setenv("ACADEMIC_SMTP_PASSWORD", "dummy-password")
    monkeypatch.setenv("ACADEMIC_SMTP_TEST_RECIPIENTS", allowlist)
    monkeypatch.delenv("ACADEMIC_SMTP_PORT", raising=False)
    monkeypatch.delenv("ACADEMIC_SMTP_ALLOW_ALL_RECIPIENTS", raising=False)


def fake_provider(monkeypatch, *, implicit=False, reject_tls=False):
    events = []

    class FakeSMTP:
        def __init__(self, host, port, timeout, context=None):
            assert host == "smtp.example.com"
            assert port == (465 if implicit else 587)
            assert timeout > 0
            self.ready = implicit
            assert bool(context) == implicit
            events.append("connect")

        def starttls(self, context):
            assert context.check_hostname
            events.append("starttls")
            if reject_tls:
                raise SMTPException("TLS not available")
            self.ready = True

        def login(self, username, password):
            assert self.ready and username == "dummy" and password == "dummy-password"
            events.append("login")

        def send_message(self, message, from_addr, to_addrs):
            assert from_addr == "avisos@example.com"
            assert [str(message["To"])] == to_addrs
            events.append((tuple(to_addrs), str(message["Subject"]), message.get_content().strip()))
            return {}

        def close(self):
            events.append("close")

    monkeypatch.setattr("app.academic_email.SMTP_SSL" if implicit else "app.academic_email.SMTP", FakeSMTP)
    return events


def test_smtp_is_opt_in_validated_and_tls_enforced(monkeypatch):
    configure(monkeypatch, allowlist="")
    with pytest.raises(ValueError, match="lista de prueba"):
        transport()
    monkeypatch.setenv("ACADEMIC_SMTP_ALLOW_ALL_RECIPIENTS", "true")
    assert SMTPConfig.from_environment().allow_all is True
    monkeypatch.setenv("ACADEMIC_SMTP_TEST_RECIPIENTS", "aspirante@example.com")
    with pytest.raises(ValueError, match="no ambas"):
        transport()
    configure(monkeypatch)
    events = fake_provider(monkeypatch, reject_tls=True)
    _, send = transport()
    assert send("otro-aspirante@example.com", "Aviso", "Texto") is False
    assert send("x@y\nCC: someone@example.com", "Aviso", "Texto") is False
    assert events == []
    with pytest.raises(SMTPException):
        send("aspirante@example.com", "Aviso", "Texto")
    assert events == ["connect", "starttls", "close"]
    configure(monkeypatch, tls="implicit")
    events = fake_provider(monkeypatch, implicit=True)
    assert transport()[1]("aspirante@example.com", "Sin filtraciones", "Mensaje de prueba") is True
    assert events == ["connect", "login", (("aspirante@example.com",), "Sin filtraciones", "Mensaje de prueba"), "close"]


def test_smtp_queues_route_uses_known_database_email_and_no_duplicates(native, monkeypatch):
    client, source = native
    configure(monkeypatch)
    events = fake_provider(monkeypatch)
    base = "/api/v1/academic"
    enter(client, "admin")
    group = client.post(base + "/sections", json={
        "subject":"Proyecto SMTP","section":"P","term":"Demo",
    }).json()["id"]
    people = {row["email"]: row["id"] for row in client.get(base + "/users").json()}
    for email in ("aspirante@example.com", "otro-aspirante@example.com", "tutor@example.com"):
        assert client.put(f"{base}/sections/{group}/members/{people[email]}").status_code == 200
    enter(client, "tutor")
    response = client.post(f"{base}/sections/{group}/notices", json={
        "title":"Aviso del aula","body":"Material disponible.","email":True,
    })
    assert response.status_code == 201, response.text
    assert response.json()["email_queued"] == 2
    with source.begin() as session:
        session.execute(text("""INSERT INTO NOTIFICACIONES_ENVIADAS(ID_USUARIO,TIPO_EVENTO,ASUNTO,ESTADO_ENVIO)
          SELECT ID_USUARIO,'AVISO','Asunto privado','PENDIENTE' FROM USUARIOS
          WHERE EMAIL IN ('aspirante@example.com', 'otro-aspirante@example.com')"""))
    engine, store = client.app.state.engine, client.app.state.admissions
    config = SMTPConfig.from_environment()
    academic, admissions = process_cycle(engine, store, config.send, True, config)
    assert academic["processed"] == {"aceptado_smtp": 1, "cancelado": 1}
    assert admissions["processed"] == {"ENVIADO": 1}
    assert [event for event in events if isinstance(event, tuple)] == [
        (("aspirante@example.com",), "Aviso del aula", "Material disponible."),
        (("aspirante@example.com",), "Aviso de admisiones",
         "Tienes una actualización. Inicia sesión en el portal oficial para consultarla."),
    ]
    assert all(not batch["processed"] for batch in process_cycle(engine, store, config.send, True, config))
    # The source changes before a second academic dispatch; fail closed rather than
    # mailing the stale address mirrored by the academic portal.
    assert client.post(f"{base}/sections/{group}/notices", json={
        "title":"Otro aviso","body":"No debería salir de la cola.","email":True,
        "student_id":people["aspirante@example.com"],
    }).status_code == 201
    with source.begin() as session:
        session.execute(text("UPDATE USUARIOS SET EMAIL='nueva@example.com' WHERE EMAIL='aspirante@example.com'"))
    academic, _ = process_cycle(engine, store, config.send, False, config)
    assert academic["processed"] == {"cancelado": 1}
    assert sum(isinstance(event, tuple) for event in events) == 2
