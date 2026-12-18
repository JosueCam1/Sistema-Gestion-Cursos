"""End-to-end routes against an isolated SQLite translation of the original T-SQL."""
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path
import re

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from openpyxl import load_workbook
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.admissions import day_now
from app.main import create_app
from app.mil22_models import MilLink
from app.models import User, UserRole
from app.security import password_hasher

PASSWORD = "fictional-Native-Test-2026!"
API = "/api/v1/admissions"
WA = "/api/v1/whatsapp/pilot/me/assistant"
ORIGIN = "https://testserver"
SITES = [
    (1, "admin", "administrador"), (2, "coord", "coordinador"),
    (3, "tutor", "profesor"), (3, "otro-tutor", "profesor"),
    (4, "aspirante", "estudiante"), (4, "otro-aspirante", "estudiante"),
]


def install_test_sql(conn):
    original = Path("../base.datos/bdd.maestrias.sql").read_text(encoding="utf-8")
    ddl = re.sub(r"(?im)^(?:CREATE DATABASE |USE ).*$", "", original)
    ddl = re.sub(r"(?im)^\s*GO\s*$", ";", ddl)
    ddl = re.sub(r"(?:BIG)?INT\s+IDENTITY\(1,1\)", "INTEGER", ddl)
    ddl = re.sub(r"N?VARCHAR\(MAX\)", "TEXT", ddl)
    ddl = ddl.replace("DATETIME2", "DATETIME").replace("SYSDATETIME()", "CURRENT_TIMESTAMP").replace("ISJSON(", "JSON_VALID(")
    conn.connection.driver_connection.executescript(ddl)
    conn.execute(text("""CREATE TABLE PORTAL_ADJUNTOS (
        ID_ADJUNTO VARCHAR(32) PRIMARY KEY, ID_USUARIO INT NOT NULL REFERENCES USUARIOS(ID_USUARIO),
        TIPO VARCHAR(20) NOT NULL, NOMBRE_ARCHIVO NVARCHAR(160) NOT NULL, DATOS BLOB NOT NULL
    )"""))

    conn.execute(text("""CREATE TABLE PORTAL_ENVIO (
        ID_NOTIFICACION INTEGER NOT NULL REFERENCES NOTIFICACIONES_ENVIADAS(ID_NOTIFICACION),
        MODO VARCHAR(12) NOT NULL, ESTADO VARCHAR(20) NOT NULL,
        INTENTO_EN DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, FINALIZADO_EN DATETIME NULL,
        PRIMARY KEY (ID_NOTIFICACION, MODO)
    )"""))
    conn.execute(text("""CREATE TABLE PORTAL_SEGUIMIENTO_DETALLE (
        ID_SEGUIMIENTO INTEGER PRIMARY KEY REFERENCES SEGUIMIENTOS_TUTOR(ID_SEGUIMIENTO),
        ACCION TEXT NOT NULL
    )"""))

def seed_native(url):
    engine = create_engine(url)
    with engine.begin() as conn:
        install_test_sql(conn)
        for key, (native_role, pseudonym, _) in enumerate(SITES, 20):
            conn.execute(text("""INSERT INTO USUARIOS
                  (ID_USUARIO, ID_ROL, NOMBRES, APELLIDOS, EMAIL, PASSWORD_HASH)
                  VALUES (:key, :role, :name, :surname, :email, :password)"""), {
                      "key": key, "role": native_role, "name": pseudonym, "surname": "Ficticio",
                      "email": f"{pseudonym}@example.com", "password": "SINTETICO_NO_USADO",
                  })
    return engine


def seed_auth(engine):
    hashed = password_hasher.hash(PASSWORD)
    with Session(engine) as db, db.begin():
        for key, (_, pseudonym, portal_role) in enumerate(SITES, 20):
            user = User(email=f"{pseudonym}@example.com", name=pseudonym, password_hash=hashed, active=True)
            db.add(user)
            db.flush()
            db.add_all([UserRole(user_id=user.id, role=portal_role),
                        MilLink(entity="user", source_id=key, portal_id=user.id)])
        user = User(email="local@example.com", name="Operador local", password_hash=hashed, active=True)
        db.add(user)
        db.flush()
        db.add(UserRole(user_id=user.id, role="administrador"))


@pytest.fixture
def native(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'portal.db'}")
    url = f"sqlite:///{tmp_path / 'native.db'}"
    monkeypatch.setenv("MIL22_NATIVE_DATABASE_URL", url)
    monkeypatch.setenv("WHATSAPP_PILOT_ENABLED", "true")
    monkeypatch.setenv("WHATSAPP_MODE", "simulation")
    monkeypatch.setenv("APP_ORIGIN", ORIGIN)
    monkeypatch.setenv("COOKIE_SECURE", "true")
    source = seed_native(url)
    command.upgrade(Config("alembic.ini"), "head")
    app = create_app()
    with TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN}) as client:
        seed_auth(app.state.engine)
        yield client, source
    source.dispose()


def enter(client, account):
    client.app.state.login_limiter.attempts.clear()  # Reuse one test client across many role switches.
    r = client.post("/api/v1/auth/session", json={"email": f"{account}@example.com", "password": PASSWORD})
    assert r.status_code == 200, r.text


def test_self_registration_requires_verified_email_and_only_grants_applicant(native, monkeypatch):
    client, source = native
    sent = []
    monkeypatch.setenv("ADMISSIONS_SIGNUP_SECRET", "fictitious-secret-for-testing-only-do-not-use")
    monkeypatch.setenv("ACADEMIC_EMAIL_ENABLED", "true")
    monkeypatch.setenv("ACADEMIC_EMAIL_MODE", "smtp")
    monkeypatch.setattr("app.admissions_signup.transport", lambda: ("smtp", lambda *args: sent.append(args)))
    assert client.get(API + "/signup").json()["enabled"]
    assert client.post(API + "/signup/request", json={"email": "nuevo@example.com"}).status_code == 202
    token = sent[0][2].split()[-1]
    payload = {"token": token, "first_name": "Nuevo", "last_name": "Ficticio", "password": PASSWORD}
    assert client.post(API + "/signup/confirm", json={**payload, "role": "ADMIN"}).status_code == 422
    assert client.post(API + "/signup/confirm", json={**payload, "token": token + "x"}).status_code == 422
    assert client.post(API + "/signup/confirm", json=payload).status_code == 201
    assert client.post(API + "/signup/confirm", json=payload).status_code == 409
    enter(client, "nuevo")
    assert client.get(API + "/workspace").json()["role"] == "POSTULANTE"
    assert client.get("/api/v1/academic/sections").status_code == 409
    with source.connect() as conn:
        assert conn.execute(text("SELECT TIPO_EVENTO FROM NOTIFICACIONES_ENVIADAS")).scalars().all() == [
            "REGISTRO_COMPLETADO"
        ]


def identifier(r):
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


def catalog_input(client, entity, **values):
    return identifier(client.post(API + "/manage/catalog/" + entity, json=values))


def test_activity_reminders_and_recalculation_use_saved_records(native):
    from app.admissions_notices import MILESTONES, enqueue_deadlines

    client, source = native
    today = day_now()
    enter(client, "admin")
    program = catalog_input(client, "programs", CODIGO="PLAZOS", NOMBRE="Programa de prueba")
    call = catalog_input(client, "calls", ID_PROGRAMA=program, NOMBRE="Convocatoria",
                         FECHA_INICIO=str(today), FECHA_CIERRE=str(today + timedelta(days=25)), ESTADO="ACTIVA")
    course = catalog_input(client, "courses", ID_CONVOCATORIA=call, CODIGO="PLAZOS",
                           NOMBRE="Curso", FECHA_LIMITE=str(today + timedelta(days=25)))
    approved = catalog_input(client, "activities", ID_CURSO=course, TIPO="ACTIVIDAD", TITULO="Calificada",
                             FECHA_LIMITE=str(today + timedelta(days=1)), PONDERACION=100)
    enter(client, "aspirante")
    assert client.put(API + "/me/profile", json={"identification": "FIC-PLAZO"}).status_code == 200
    enrollment = identifier(client.post(API + "/me/enrollments", json={"course_id": course}))
    with source.begin() as conn:
        conn.execute(text("INSERT INTO EVIDENCIAS_ENTREGA (ID_INSCRIPCION, ID_ACTIVIDAD, TIPO_ENTREGA,"
                          " NOMBRE_ARCHIVO, URL_ARCHIVO, ESTADO_REVISION, CALIFICACION)"
                          " VALUES (:eid,:aid,'PROYECTO','prueba.pdf','ficticio','APROBADA',92)"),
                     {"eid": enrollment, "aid": approved})
    enter(client, "admin")
    for days in MILESTONES:
        catalog_input(client, "activities", ID_CURSO=course, TIPO="ACTIVIDAD", TITULO=f"Pendiente {days}",
                      FECHA_LIMITE=str(today + timedelta(days=days)), PONDERACION=20)
    store = client.app.state.admissions
    with store.engine.begin() as conn:
        assert enqueue_deadlines(conn, store.tables, today) == 5
        assert enqueue_deadlines(conn, store.tables, today) == 0
        events = conn.execute(text("SELECT TIPO_EVENTO FROM NOTIFICACIONES_ENVIADAS WHERE TIPO_EVENTO LIKE 'ACT%'")).scalars()
        assert {int(event.split("_")[2][:-1]) for event in events} == set(MILESTONES)
    update = client.put(API + f"/manage/catalog/activities/{approved}", json={"PONDERACION": 50})
    assert update.status_code == 200, update.text
    row, = client.get(API + "/workspace").json()["enrollments"]
    assert row["PORCENTAJE_AVANCE"] == 16.67
    assert row["CALIFICACION_ACTUAL"] == 30.67
    assert row["DIAS_RESTANTES"] == 25
    assert "Plazo próximo" in row["MOTIVOS_RIESGO"]


def test_postulacion_to_review_audit_and_live_nora(native):
    client, store = native
    assert client.get(API + "/workspace").status_code == 401
    enter(client, "local")
    assert client.get(API + "/workspace").status_code == 403
    assert client.get("/api/v1/academic/overview").status_code == 200
    enter(client, "admin")
    assert client.get(API + "/workspace").json()["role"] == "ADMIN"
    catalog_input(client, "configuration", CLAVE="DOCUMENTOS_OBLIGATORIOS", VALOR="CEDULA")
    account = {"first_name":"Persona", "last_name":"Ficticia", "email":"nueva@example.com", "role":"POSTULANTE"}
    new_user = client.post(API + "/manage/users", json=account)
    assert new_user.status_code == 201 and new_user.json()["portal_provisioning_required"]
    assert client.post(API + "/manage/users", json=account).status_code == 409
    enter(client, "coord")
    assert client.get(API + "/workspace").json()["role"] == "COORDINADOR"
    assert client.post(API + "/manage/users", json=account).status_code == 403
    assert client.post(API + "/manage/catalog/configuration", json={"CLAVE": "A", "VALOR": "B"}).status_code == 403
    start = day_now() - timedelta(days=1)
    end = day_now() + timedelta(days=7)
    p = catalog_input(client, "programs", CODIGO="P-NATIVO", NOMBRE="Maestría nativa")
    call = catalog_input(client, "calls", ID_PROGRAMA=p, NOMBRE="Convocatoria abierta",
                         FECHA_INICIO=str(start), FECHA_CIERRE=str(end), ESTADO="ACTIVA")
    program = client.get(API + "/catalog")
    assert program.status_code == 200, program.text
    assert program.json()["programs"][0]["NOMBRE"] == "Maestría nativa"
    catalog_input(client, "requirements", ID_CONVOCATORIA=call, DESCRIPCION="Documento de identidad",
                  OBLIGATORIO=True)
    course = catalog_input(client, "courses", ID_CONVOCATORIA=call, CODIGO="CUR-01",
                           NOMBRE="Nivelación nativa", FECHA_LIMITE=str(end))
    other_course = catalog_input(client, "courses", ID_CONVOCATORIA=call, CODIGO="CUR-02",
                           NOMBRE="Otro curso", FECHA_LIMITE=str(end))
    activity = catalog_input(client, "activities", ID_CURSO=course, TIPO="PROYECTO",
                             TITULO="Trabajo nativo", FECHA_LIMITE=str(end), PONDERACION=100,
                             REQUIERE_PDF=True)
    other_activity = catalog_input(client, "activities", ID_CURSO=other_course, TIPO="PROYECTO",
                             TITULO="Privado de otro curso", FECHA_LIMITE=str(end), PONDERACION=100)
    assert not client.get(API + "/catalog").json()["activities"]
    assert "PASSWORD_HASH" not in client.get(API + "/workspace").text

    profile = {"identification":"FIC-0001", "city":"Quito"}
    enter(client, "aspirante")
    assert client.get("/api/v1/academic/overview").status_code == 409
    assert client.put(API + "/me/profile", json=profile).status_code == 200
    enroll_uri = API + "/me/enrollments"
    assert client.post(enroll_uri, json={"course_id":course}).status_code == 409
    pdf = b"%PDF-1.4 Ficticio"
    upload_doc = API + "/me/documents?filename=identidad.pdf&kind=CEDULA"
    assert client.post(upload_doc, headers={"Content-Type":"application/pdf"}, content=b"invalid").status_code == 422
    document = identifier(client.post(upload_doc, headers={"Content-Type":"application/pdf"}, content=pdf))
    assert client.post(enroll_uri, json={"course_id":course}).status_code == 409
    enter(client, "otro-aspirante")
    assert client.get(API + f"/files/documents/{document}").status_code == 404
    assert client.get(API + "/workspace").json()["documents"] == []
    enter(client, "coord")
    assert client.put(API + f"/review/documents/{document}", json={"status":"APROBADO"}).status_code == 200
    enter(client, "aspirante")
    eid = identifier(client.post(enroll_uri, json={"course_id":course}))
    case_uri = API + f"/enrollments/{eid}/case"
    assert client.get(case_uri).status_code == 403
    assert client.get(API + "/dashboard").status_code == 403
    assert client.get(API + "/workspace").json()["enrollments"][0]["TIENE_TUTOR_ACTIVO"] is False
    assert client.post(enroll_uri, json={"course_id":course}).status_code == 409
    assert [a["ID_ACTIVIDAD"] for a in client.get(API + "/workspace").json()["catalog"]["activities"]] == [activity]
    assert "Trabajo nativo" in client.post(WA, json={"option":"plazos"}).json()["reply"]
    assert "Privado de otro curso" not in client.post(WA, json={"option":"plazos"}).json()["reply"]
    answer = client.post(WA.replace("/assistant", "/question"), json={"question": "¿Cuáles son mis asignaciones pendientes?"}).json()
    assert "Trabajo nativo" in answer["reply"] and "Privado de otro curso" not in answer["reply"]
    path = API + f"/me/evidence?filename=trabajo.pdf&kind=PROYECTO&enrollment_id={eid}"
    assert client.post(path + f"&activity_id={other_activity}", headers={"Content-Type":"application/pdf"}, content=pdf).status_code == 404
    evidence = identifier(client.post(path + f"&activity_id={activity}", headers={"Content-Type":"application/pdf"}, content=pdf))
    assert "Trabajo nativo" not in client.post(WA, json={"option":"plazos"}).json()["reply"]

    enter(client, "otro-tutor")
    assert client.get(API + f"/files/evidence/{evidence}").status_code == 404
    assert client.get(case_uri).status_code == 404
    assert client.get(API + "/applicants/24/report.pdf").status_code == 404
    assert client.get(API + "/workspace").json()["evidence"] == []
    enter(client, "coord")
    summary = client.get(API + "/dashboard")
    assert summary.status_code == 200, summary.text
    assert summary.json()["students"] == 1
    assert summary.json()["activity"]["in_review"] == 1
    assert summary.json()["activity"]["on_time"] == 1
    assert client.put(API + f"/enrollments/{eid}/status", json={"status":"APROBADO"}).status_code == 409
    tutor = next(row["ID_USUARIO"] for row in client.get(API + "/workspace").json()["tutors"] if row["NOMBRES"] == "tutor")
    assert client.post(API + f"/enrollments/{eid}/tutors", json={"tutor_id": tutor}).status_code in (200, 201)
    assert client.get(API + "/workspace").json()["enrollments"][0]["TIENE_TUTOR_ACTIVO"] is True
    enter(client, "tutor")
    assert client.get(API + "/workspace").json()["enrollments"][0]["TIENE_TUTOR_ACTIVO"] is True
    assert client.get(API + f"/files/evidence/{evidence}").content == pdf
    assert client.get(API + f"/files/documents/{document}").status_code == 403
    assert client.post(API + f"/enrollments/{eid}/followups", json={
        "channel": "LLAMADA", "result": "Atendido", "action": "=Revisar el borrador",
        "commitments": "Corregir el índice", "recommendations": "Consultar la guía", "evidence_id": evidence,
    }).status_code == 201
    assert "Corregir el índice" in client.get(API + "/export/followups").text
    trace = client.get(API + f"/export/followups?format=xlsx&enrollment_id={eid}")
    assert trace.status_code == 200, trace.text[:200]
    sheet = load_workbook(BytesIO(trace.content)).active
    assert sheet["G2"].value == "=Revisar el borrador" and sheet["G2"].data_type == "s"
    assert client.get(API + "/export/followups?format=pdf").content.startswith(b"%PDF-")
    case = client.get(case_uri).json()
    assert case["followups"][0]["COMPROMISOS"] == "Corregir el índice"
    assert case["followups"][0]["RESPONSABLE"] == "tutor Ficticio"
    assert case["enrollment"]["RIESGO_CALCULADO"] == "ALTO"
    assert case["activities"][0]["ESTADO_EVIDENCIA"] == "PENDIENTE"
    assert "URL_ARCHIVO" not in case["evidence"][0]
    assert client.put(API + f"/review/evidence/{evidence}", json={"status":"APROBADA","grade":92}).status_code == 200
    enter(client, "coord")
    assert client.put(API + f"/enrollments/{eid}/status", json={"status":"APROBADO"}).status_code == 200
    classroom = API + f"/enrollments/{eid}/classroom"
    assert client.put(classroom, json={"section_id": 1}).status_code == 403
    enter(client, "admin")
    section = identifier(client.post("/api/v1/academic/sections", json={
        "subject": "Aula de nivelación", "section": "A", "term": "2026-A",
    }))
    for _ in range(2):
        assert client.put(classroom, json={"section_id": section}).status_code == 200
    enter(client, "aspirante")
    assert {row["id"] for row in client.get("/api/v1/academic/sections").json()} == {section}
    enter(client, "admin")
    assert client.delete(classroom).status_code == 204
    enter(client, "aspirante")
    assert client.get("/api/v1/academic/sections").json() == []
    enter(client, "admin")
    catalog_input(client, "configuration", CLAVE="COORDINACION_PROGRAMAS_21", VALOR=str(p + 1000))
    enter(client, "coord")
    filtered = client.get(API + "/workspace").json()
    assert filtered["enrollments"] == filtered["evidence"] == filtered["documents"] == []
    assert filtered["catalog"]["programs"] == []
    assert client.get(API + "/dashboard").json()["students"] == 0
    assert client.get(case_uri).status_code == 404
    assert client.get(API + f"/files/evidence/{evidence}").status_code == 404
    assert client.put(API + f"/manage/catalog/programs/{p}", json={"NOMBRE": "Fuera de alcance"}).status_code == 403
    enter(client, "admin")
    policy = next(row for row in client.get(API + "/workspace").json()["configuration"]
                  if row["CLAVE"] == "COORDINACION_PROGRAMAS_21")
    assert client.put(API + f"/manage/catalog/configuration/{policy['ID_PARAMETRO']}",
                      json={"VALOR": str(p)}).status_code == 200
    enter(client, "coord")
    assert {row["ID_INSCRIPCION"] for row in client.get(API + "/workspace").json()["enrollments"]} == {eid}
    report = client.get(API + "/export/enrollments")
    assert report.status_code == 200 and "APROBADO" in report.text
    assert "NOMBRE_PROGRAMA" in report.text and "NUM_SEGUIMIENTOS" in report.text
    matrix = client.get(API + "/export/enrollments?format=xlsx")
    assert matrix.status_code == 200, matrix.text[:200]
    assert load_workbook(BytesIO(matrix.content)).active["B2"].value == "aspirante Ficticio"
    assert client.get(API + "/export/enrollments?format=pdf").content.startswith(b"%PDF-")
    assert client.get(API + "/applicants/24/report.pdf").content.startswith(b"%PDF-")
    assert client.get(API + f"/enrollments/{eid}/report.pdf").content.startswith(b"%PDF-")
    enter(client, "admin")
    work = client.get(API + "/workspace").json()
    assert work["enrollments"][0]["CALIFICACION_ACTUAL"] == 92
    assert work["enrollments"][0]["PORCENTAJE_AVANCE"] == 100
    assert work["evidence"][0]["NOMBRE_REVISOR"] == "tutor Ficticio"
    assert work["indicators"] == {"APROBADO": 1}
    assert len(work["history"]) >= 4
    assert {row["ESTADO_ENVIO"] for row in work["notices"]} == {"PENDIENTE"}
    from app.admissions_notices import process
    native_store = client.app.state.admissions
    assert process(native_store, set())["SIMULADO"] == len(work["notices"])
    assert process(native_store, set()) == {}
    timeline = client.get(case_uri).json()["timeline"]
    assert any(item["kind"] == "CORREO" and item["result"] == "SIMULADO" for item in timeline)
    assert any(item["actor"] == "tutor Ficticio" and item["action"] == "Revisión de evidencia" and
               item["result"] == "APROBADA" for item in timeline)
    sent = []
    def fake_send(email, subject, body):
        sent.append(email)
        return True
    assert process(native_store, {"aspirante@example.com"}, fake_send)["ENVIADO"] == len(work["notices"])
    assert set(sent) == {"aspirante@example.com"}
    assert process(native_store, {"aspirante@example.com"}, fake_send) == {}
    enter(client, "admin")
    assert client.get(API + "/workspace").json()["audit"]
    enter(client, "aspirante")
    assert "aprobado" in client.post(WA, json={"option":"estado"}).json()["reply"]
    with store.begin() as source:
        source.execute(text("UPDATE USUARIOS SET ACTIVO=0 WHERE EMAIL='aspirante@example.com'"))
    assert client.get(API + "/workspace").status_code == 403
    assert "No puedo verificar" in client.post(WA, json={"option":"estado"}).json()["reply"]


def test_same_professor_identity_teaches_assigned_parallel_and_tutors_separately(native):
    client, store = native
    academic = "/api/v1/academic"
    enter(client, "coord")
    assert client.get(academic + "/access/me").json()["roles"] == []
    assert client.get(academic + "/sections").status_code == 409

    # A stray legacy role must not elevate a native tutor past the active source role.
    with Session(client.app.state.engine) as db, db.begin():
        teacher = db.execute(text("SELECT id FROM users WHERE email='tutor@example.com'")).scalar_one()
        db.add(UserRole(user_id=teacher, role="administrador"))
    enter(client, "tutor")
    assert client.get(academic + "/access/me").json()["roles"] == ["profesor"]
    assert client.get(academic + "/sections").json() == []
    assert client.get(API + "/workspace").json()["role"] == "TUTOR"
    assert client.post(academic + "/sections", json={
        "subject":"No permitido","section":"Z","term":"2026-A",
    }).status_code == 403

    enter(client, "admin")
    first = identifier(client.post(academic + "/sections", json={
        "subject":"Proyecto académico","section":"A","term":"2026-A",
    }))
    second = identifier(client.post(academic + "/sections", json={
        "subject":"Grupo no asignado","section":"B","term":"2026-A",
    }))
    people = {row["email"]: row["id"] for row in client.get(academic + "/users").json()}
    teacher = people["tutor@example.com"]
    student = people["aspirante@example.com"]
    assert client.put(f"{academic}/sections/{first}/members/{teacher}").status_code == 200
    assert client.put(f"{academic}/sections/{first}/members/{student}").status_code == 200

    enter(client, "tutor")
    assert {row["id"] for row in client.get(academic + "/sections").json()} == {first}
    activity = {"kind":"tarea", "title":"Tarea del grupo A", "published":True,
                "starts_at":f"{day_now() + timedelta(days=2)}T14:00:00-05:00"}
    assert client.post(f"{academic}/sections/{second}/items", json=activity).status_code == 404
    task = identifier(client.post(f"{academic}/sections/{first}/items", json=activity))
    assert client.post(f"{academic}/sections/{first}/notices",
                       json={"title":"Aviso A", "body":"Solo para el grupo A."}).status_code == 201

    enter(client, "aspirante")
    assert client.get(academic + "/access/me").json()["roles"] == ["estudiante"]
    assert {row["id"] for row in client.get(academic + "/sections").json()} == {first}
    assert client.get(f"{academic}/sections/{first}/items").json()[0]["title"] == "Tarea del grupo A"
    assert client.get(academic + "/overview").json()["upcoming"][0]["title"] == "Tarea del grupo A"
    assert {row["id"] for row in client.get(academic + "/overview").json()["pending"]} == {task}
    assert client.get(f"{academic}/sections/{second}/grade-summary").status_code == 404
    assert client.get(f"{academic}/sections/{first}/grade-summary").json() == []
    assert client.post(f"{academic}/items/{task}/submissions", json={"body":"Respuesta de prueba"}).status_code == 201
    assert client.get(academic + "/overview").json()["pending"] == []
    enter(client, "tutor")
    assert client.put(f"{academic}/items/{task}/grades/{student}", json={"score":92}).status_code == 200
    assert client.get(f"{academic}/sections/{first}/grade-summary").json() == [{"item_id":task,"graded_count":1}]
    enter(client, "aspirante")
    assert client.get(f"{academic}/sections/{first}/grade-summary").json() == [{"item_id":task,"score":92}]
    home = client.get(academic + "/student-home").json()
    assert [(row["id"], row["average"]) for row in home["courses"]] == [(first, 92)]
    assert [(row["id"], row["status"]) for row in home["assignments"]] == [(task, "entregada")]
    assert [(row["id"], row["section_id"]) for row in home["teachers"]] == [(teacher, first)]
    assert [row["title"] for row in home["notices"]] == ["Aviso A"]

    assert client.get(academic + "/inbox").json()[0]["title"] == "Aviso A"
    assert client.post(f"{academic}/sections/{first}/items", json=activity).status_code == 404

    enter(client, "admin")
    assert client.put(f"{academic}/access/{student}", json={"enabled":False}).status_code == 200
    enter(client, "aspirante")
    assert client.get(academic + "/sections").status_code == 409
    assert client.get(API + "/workspace").json()["role"] == "POSTULANTE"
