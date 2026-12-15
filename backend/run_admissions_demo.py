from argparse import ArgumentParser
from datetime import timedelta
import os
from pathlib import Path
import runpy
import sys
from uuid import uuid4

sys.path.insert(0, str(Path.cwd()))
parser = ArgumentParser(description="Crea una demo aislada de Admisiones con SQLite.")
parser.add_argument("port", nargs="?", type=int, default=55732)
parser.add_argument("--seed-only", action="store_true")
args = parser.parse_args()
port = args.port
base = Path(".venv") / ("admissions-demo-" + uuid4().hex)
base.mkdir(parents=True)
os.environ.update({
    "DATABASE_URL": f"sqlite:///{base.as_posix()}/portal.db",
    "MIL22_NATIVE_DATABASE_URL": f"sqlite:///{base.as_posix()}/native.db",
    "APP_ORIGIN": f"http://127.0.0.1:{port}",
    "COOKIE_SECURE": "false",
    "ACADEMIC_EMAIL_ENABLED": "true",
    "ACADEMIC_EMAIL_MODE": "simulation",
    "ADMISSIONS_SIGNUP_SECRET": "",
    "WHATSAPP_PILOT_ENABLED": "true",
    "WHATSAPP_MODE": "simulation",
})

from alembic import command
from alembic.config import Config
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session
import uvicorn

from app.admissions import day_now
from app.db import database_engine
from app.main import create_app
from app.whatsapp_models import PilotSection

fixtures = runpy.run_path("tests/test_native_admissions.py")
source = fixtures["seed_native"](os.environ["MIL22_NATIVE_DATABASE_URL"])
today = day_now()
with source.begin() as conn:
    conn.execute(text("INSERT INTO PROGRAMAS_MAESTRIA (CODIGO,NOMBRE) VALUES "
                      "('DEMO','Maestría de demostración'),('OTRO','Programa de otro equipo')"))
    conn.execute(text("INSERT INTO CONVOCATORIAS (ID_PROGRAMA,NOMBRE,FECHA_INICIO,FECHA_CIERRE) VALUES "
                      "(1,'Convocatoria ficticia',:start,:end)"),
                 {"start": today - timedelta(days=2), "end": today + timedelta(days=15)})
    conn.execute(text("INSERT INTO CURSOS_PREPARATORIOS (ID_CONVOCATORIA,CODIGO,NOMBRE,FECHA_LIMITE) "
                      "VALUES (1,'MET','Metodología de investigación',:deadline)"),
                 {"deadline": today + timedelta(days=15)})
    conn.execute(text("INSERT INTO ACTIVIDADES_CURSO (ID_CURSO,TIPO,TITULO,PONDERACION,FECHA_LIMITE) "
                      "VALUES (1,'PROYECTO','Pregunta de investigación',100,:deadline)"),
                 {"deadline": today + timedelta(days=5)})
    conn.execute(text("INSERT INTO POSTULANTES_PERFIL (ID_POSTULANTE,IDENTIFICACION) VALUES "
                      "(24,'DEMO-24'),(25,'DEMO-25')"))
    conn.execute(text("INSERT INTO INSCRIPCIONES_CURSO "
                      "(ID_POSTULANTE,ID_CURSO,ESTADO_PROCESO,PORCENTAJE_AVANCE,CALIFICACION_ACTUAL) "
                      "VALUES (24,1,'APROBADO',100,92),(25,1,'EN_CURSO',0,0)"))
    conn.execute(text("INSERT INTO PARAMETROS_SISTEMA (CLAVE,VALOR) "
                      "VALUES ('COORDINACION_PROGRAMAS_21','1')"))
    conn.execute(text("INSERT INTO ASIGNACIONES_TUTOR (ID_INSCRIPCION,ID_TUTOR) VALUES (2,22)"))
    conn.execute(text("INSERT INTO EVIDENCIAS_ENTREGA "
                      "(ID_INSCRIPCION,ID_ACTIVIDAD,TIPO_ENTREGA,NOMBRE_ARCHIVO,URL_ARCHIVO,"
                      "ESTADO_REVISION,CALIFICACION,REVISADO_POR) "
                      "VALUES (1,1,'PROYECTO','evidencia-ficticia.pdf','ficticio','APROBADA',92,22)"))
source.dispose()
command.upgrade(Config("alembic.ini"), "head")
engine = database_engine()
fixtures["seed_auth"](engine)
with Session(engine) as db, db.begin():
    db.add(PilotSection(subject="Metodología de investigación", section="A", term="Demostración", tutor="Tutor ficticio"))
engine.dispose()
print(f"Bases de demostración: {base.resolve()}", flush=True)
if args.seed_only:
    sys.exit(0)
app = create_app()
app.mount("/", StaticFiles(directory=".venv/admissions-build", html=True))
uvicorn.run(app, host="127.0.0.1", port=port)
