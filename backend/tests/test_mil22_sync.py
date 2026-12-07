from datetime import date, timedelta

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from app.main import create_app
from app.mil22_models import MilLink
from app.mil22_sync import read_snapshot, sync
from app.models import User, UserRole
from app.security import password_hasher
from app.whatsapp_models import PilotEnrollment

BASE = "/api/v1/academic"
PILOT = "/api/v1/whatsapp/pilot/me/assistant"
PASSWORD = "test-portal-Password-890"


def native_fixture():
    # Native names/columns, minimal test-only SQLite DDL; source production DDL remains T-SQL.
    engine = create_engine("sqlite://")
    due = str(date.today() + timedelta(days=3))
    statements = [
        ("CREATE TABLE ROLES(ID_ROL int, NOMBRE text)", None),
        ("CREATE TABLE USUARIOS(ID_USUARIO int, ID_ROL int, EMAIL text, NOMBRES text, APELLIDOS text, ACTIVO int, PASSWORD_HASH text, TELEFONO text)", None),
        ("CREATE TABLE PROGRAMAS_MAESTRIA(ID_PROGRAMA int, CODIGO text, NOMBRE text, ACTIVO int)", None),
        ("CREATE TABLE CONVOCATORIAS(ID_CONVOCATORIA int, NOMBRE text, ESTADO text, ID_PROGRAMA int)", None),
        ("CREATE TABLE CURSOS_PREPARATORIOS(ID_CURSO int, CODIGO text, NOMBRE text, FECHA_LIMITE text, ACTIVO int, ID_CONVOCATORIA int)", None),
        ("CREATE TABLE INSCRIPCIONES_CURSO(ID_INSCRIPCION int, ID_CURSO int, ID_POSTULANTE int, ESTADO_PROCESO text, NIVEL_RIESGO text, PORCENTAJE_AVANCE numeric, CALIFICACION_ACTUAL numeric)", None),
        ("CREATE TABLE REQUISITOS_PROGRAMA(ID_REQUISITO int, ID_CONVOCATORIA int, DESCRIPCION text, OBLIGATORIO int)", None),
        ("CREATE TABLE ALERTAS_RIESGO(ID_INSCRIPCION int, RESUELTA int)", None),
        ("CREATE TABLE SEGUIMIENTOS_TUTOR(ID_INSCRIPCION int, FECHA_CONTACTO text)", None),
        ("CREATE TABLE ASIGNACIONES_TUTOR(ID_INSCRIPCION int, ID_TUTOR int, ACTIVO int)", None),
        ("CREATE TABLE ACTIVIDADES_CURSO(ID_ACTIVIDAD int, ID_CURSO int, TITULO text, DESCRIPCION text, TIPO text, FECHA_LIMITE text, PONDERACION numeric, REQUIERE_PDF int)", None),
        ("CREATE TABLE EVIDENCIAS_ENTREGA(ID_EVIDENCIA int, ID_INSCRIPCION int, ID_ACTIVIDAD int, ESTADO_REVISION text, CALIFICACION numeric, FECHA_CARGA text)", None),
        ("INSERT INTO ROLES VALUES (1, 'ADMIN'), (2, 'COORDINADOR'), (3, 'TUTOR'), (4, 'POSTULANTE')", None),
        ("""INSERT INTO USUARIOS VALUES
            (10, 2, 'coordinador@example.com','Coordinadora','Sin asignar',1,'no importar','+593990000000'),
            (20, 3, 'tutor-a@example.com','Tutor','Uno',1,'no importar','+593990000001'),
            (21, 3, 'tutor-b@example.com','Tutor','Dos',1,'no importar','+593990000002'),
            (30, 4, 'estudiante-a@example.com','Adriana','Alumna',1,'no importar','+593990000003'),
            (31, 4, 'estudiante-b@example.com','Bernardo','Alumno',1,'no importar','+593990000004')""", None),
        ("INSERT INTO PROGRAMAS_MAESTRIA VALUES (80,'MBA','Programa de negocios',1)", None),
        ("INSERT INTO CONVOCATORIAS VALUES (90,'Convocatoria diciembre','ACTIVA',80)", None),
        ("INSERT INTO CURSOS_PREPARATORIOS VALUES (40,'C-I','Cursos de admisión',:d,1,90)", {"d": due}),
        ("INSERT INTO INSCRIPCIONES_CURSO VALUES (50,40,30,'EN_CURSO','BAJO',40,85),(51,40,31,'EN_CURSO','ALTO',10,42)", None),
        ("INSERT INTO REQUISITOS_PROGRAMA VALUES (49,90,'Certificado de grado',1)", None),
        ("INSERT INTO ALERTAS_RIESGO VALUES (51,0),(51,1)", None),
        ("INSERT INTO SEGUIMIENTOS_TUTOR VALUES (51,:d)", {"d": due}),
        ("INSERT INTO ASIGNACIONES_TUTOR VALUES (50,20,1),(51,21,1)", None),
        ("""INSERT INTO ACTIVIDADES_CURSO VALUES
            (60,40,'Proyecto de ingreso','Indicaciones privadas','PROYECTO',:d,60,1),
            (61,40,'Evidencia anterior',NULL,'ACTIVIDAD',:d,40,1)""", {"d": due}),
        ("INSERT INTO EVIDENCIAS_ENTREGA VALUES (70,50,61,'APROBADA',92,:d)", {"d": due}),
    ]
    with engine.begin() as conn:
        for command_, parameters in statements:
            conn.execute(text(command_), parameters or {})
    return engine


@pytest.fixture
def portal(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'portal.db'}")
    monkeypatch.setenv("APP_ORIGIN", "https://testserver")
    monkeypatch.setenv("COOKIE_SECURE", "true")
    monkeypatch.setenv("WHATSAPP_PILOT_ENABLED", "true")
    monkeypatch.setenv("WHATSAPP_MODE", "simulation")
    command.upgrade(Config("alembic.ini"), "head")
    app = create_app()
    with TestClient(app, base_url="https://testserver", headers={"Origin": "https://testserver"}) as client:
        with Session(app.state.engine) as db, db.begin():
            author = User(email="local-admin@example.com", name="Admin de pruebas",
                          password_hash=password_hasher.hash(PASSWORD), active=True)
            db.add(author)
            db.flush()
            author_id = author.id
            db.add(UserRole(role="administrador", user_id=author_id))
        yield client, author_id


def login(client, email):
    result = client.post("/api/v1/auth/session", json={"email": email, "password": PASSWORD})
    assert result.status_code == 200, result.text


def test_import_through_native_queries_and_portal_workflow(portal):
    client, actor = portal
    src = native_fixture()
    with src.connect() as conn:
        snapshot = read_snapshot(conn)
    assert all("password_hash" not in row and "telefono" not in row for row in snapshot["users"])
    with Session(client.app.state.engine) as db:
        sync(db, snapshot, "prueba-mil22", actor)
        db.rollback()
        assert not list(db.scalars(select(MilLink)))
    with Session(client.app.state.engine) as db, db.begin():
        result = sync(db, snapshot, "prueba-mil22", actor)
        assert result["tutorias"] == 2 and result["roles_no_importados"] == 1
    with Session(client.app.state.engine) as db, db.begin():
        sync(db, snapshot, "prueba-mil22", actor)
        assert len(db.scalars(select(MilLink)).all()) == 8
        student = db.get(MilLink, ("user", 30)).portal_id
        other = db.get(MilLink, ("user", 31)).portal_id
        course = db.get(MilLink, ("course", 40)).portal_id
        task = db.get(MilLink, ("activity", 60)).portal_id
        native_evidence = db.get(MilLink, ("activity", 61)).portal_id
        for source in [20, 21, 30, 31]:
            user = db.get(User, db.get(MilLink, ("user", source)).portal_id)
            assert user.password_hash != "no importar"
            user.password_hash = password_hasher.hash(PASSWORD)

    login(client, "estudiante-a@example.com")
    own_course, = client.get(BASE + "/sections").json()
    assert own_course["id"] == course and own_course["source_course"]["code"] == "C-I"
    item_view = next(row for row in client.get(f"{BASE}/sections/{course}/items").json() if row["id"] == task)
    assert item_view["source_evaluation"] == {"type": "PROYECTO", "weight": 60.0, "requires_pdf": True}
    assert own_course["source_course"]["requirements"] == [{"description": "Certificado de grado", "required": True}]
    assert client.get(BASE + "/mil22/me").json()[0]["progress"] == 40
    assert client.get(BASE + "/mil22/tutoring").status_code == 403
    reply = client.post(PILOT, json={"option": "tutor"}).json()["reply"]
    assert "Tutor Uno" in reply and "Tutor Dos" not in reply
    reply = client.post(PILOT, json={"option": "pendientes"}).json()["reply"]
    assert "Proyecto de ingreso" in reply and "Evidencia anterior" not in reply
    assert client.get(f"{BASE}/items/{native_evidence}/submissions").json()[0]["source_status"] == "APROBADA"
    assert client.post(f"{BASE}/items/{task}/submissions", json={"body": "texto"}).status_code == 422
    uri = f"{BASE}/items/{task}/submissions/pdf?filename=proyecto.pdf"
    headers = {"Content-Type": "application/pdf"}
    assert client.post(uri, content=b"invalido", headers=headers).status_code == 422
    assert client.post(uri, content=b"%PDF-1.4 fixture", headers=headers).status_code == 201
    assert client.post(uri, content=b"%PDF-1.4 fixture", headers=headers).status_code == 409
    assert client.get(f"{BASE}/items/{task}/submissions/{student}/pdf").content == b"%PDF-1.4 fixture"
    assert "Proyecto de ingreso" not in client.post(PILOT, json={"option": "pendientes"}).json()["reply"]

    login(client, "estudiante-b@example.com")
    assert client.get(f"{BASE}/items/{task}/submissions/{student}/pdf").status_code == 404
    assert client.get(f"{BASE}/items/{native_evidence}/submissions").json() == []
    login(client, "tutor-a@example.com")
    assert {row["student"] for row in client.get(BASE + "/mil22/tutoring").json()} == {"Adriana Alumna"}
    assert client.get(f"{BASE}/items/{task}/submissions/{student}/pdf").status_code == 404
    login(client, "local-admin@example.com")
    assert client.get(f"{BASE}/items/{task}/submissions/{student}/pdf").status_code == 200
    assert next(row for row in client.get(BASE + "/mil22/tutoring").json() if row["student"] == "Bernardo Alumno")["open_alerts"] == 1
    assert client.put(f"{BASE}/sections/{course}/members/{other}?enabled=false").status_code == 409

    with src.begin() as conn:
        conn.execute(text("UPDATE INSCRIPCIONES_CURSO SET ESTADO_PROCESO='RETIRADO' WHERE ID_INSCRIPCION=50"))
        snapshot = read_snapshot(conn)
    with Session(client.app.state.engine) as db, db.begin():
        sync(db, snapshot, "prueba-mil22", actor)
        assert db.get(PilotEnrollment, (course, student)) is None
        assert db.get(PilotEnrollment, (course, other)) is not None
    login(client, "estudiante-a@example.com")
    assert client.get(BASE + "/sections").json() == []
    assert client.get(f"{BASE}/items/{task}/submissions/{student}/pdf").status_code == 404
    src.dispose()


def test_import_refuses_unverified_identity_match(portal):
    client, actor = portal
    source = native_fixture()
    with source.connect() as connection:
        snapshot = read_snapshot(connection)
    snapshot["users"][1]["email"] = "local-admin@example.com"
    with Session(client.app.state.engine) as db:
        with pytest.raises(ValueError, match="correo local"):
            sync(db, snapshot, "prueba-mil22", actor)
        db.rollback()
        assert not list(db.scalars(select(MilLink)))
    source.dispose()
