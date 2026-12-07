"""Carga datos ficticios en una base local elegida explícitamente."""
import argparse
from datetime import datetime, time, timedelta, timezone
from getpass import getpass

from sqlalchemy import select
from sqlalchemy.orm import Session

from .academic_models import AcademicItem, AcademicNotice, TeachingAssignment
from .db import database_engine
from .models import User, UserRole
from .security import password_hasher
from .whatsapp_models import PilotActivity, PilotContact, PilotEnrollment, PilotSection
from .whatsapp_pilot import pilot_today

ACCOUNTS = (
    ("coordinacion-wa@example.com", "Coordinación piloto", "administrador"),
    ("estudiante-wa@example.com", "Estudiante piloto", "estudiante"),
    ("otra-estudiante-wa@example.com", "Otra estudiante piloto", "estudiante"),
    ("profesor-wa@example.com", "Profesor piloto", "profesor"),
)


def seed(db: Session, password: str, *, academic_demo: bool = False, connected_tasks: bool = True):
    if db.scalar(select(User.id).where(User.email.in_([account[0] for account in ACCOUNTS]))):
        raise ValueError("La base ya contiene cuentas del piloto. Usa una base de pruebas nueva.")
    password_hash = password_hasher.hash(password)
    users = [User(email=email, name=name, password_hash=password_hash) for email, name, _ in ACCOUNTS]
    db.add_all(users)
    db.flush()
    db.add_all(
        UserRole(user_id=user.id, role=account[2]) for user, account in zip(users, ACCOUNTS)
    )
    for user, subject, section_name, tutor, activity, number, opted_in in (
        (users[1], "Metodología", "A", "Tutoría A", "Borrador del proyecto", "+12025550101", True),
        (users[2], "Estadística", "B", "Tutoría B", "Ejercicios de muestreo", "+12025550102", False),
    ):
        section = PilotSection(subject=subject, section=section_name, term="Piloto local", tutor=tutor)
        db.add(section)
        db.flush()
        if user.id == users[1].id:
            db.add(TeachingAssignment(section_id=section.id, user_id=users[3].id))
        item_id = None
        due_day = pilot_today() + timedelta(days=2)
        if connected_tasks:
            due = datetime.combine(due_day, time(17), tzinfo=timezone(timedelta(hours=-5)))
            item = AcademicItem(section_id=section.id, author_id=users[0].id, kind="tarea",
                                title=activity, body="Actividad ficticia de demostración.",
                                starts_at=int(due.timestamp()), published=True)
            db.add(item)
            db.flush()
            item_id = item.id
        db.add_all([
            PilotEnrollment(user_id=user.id, section_id=section.id),
            PilotContact(user_id=user.id, number=number, opted_in=opted_in),
            PilotActivity(section_id=section.id, title=activity, reminder_on=pilot_today(),
                          due_on=due_day, academic_item_id=item_id),
        ])
        if academic_demo and section_name == "A":
            seed_academic_examples(db, section.id, users[3].id, user.id)



def seed_academic_examples(db: Session, section_id: int, teacher_id: int, student_id: int):
    local_zone = timezone(timedelta(hours=-5))
    today = pilot_today()
    topic = AcademicItem(section_id=section_id, author_id=teacher_id, kind="tema",
                         title="Fundamentos de investigación",
                         body="Cómo delimitar un problema y formular una pregunta investigable.",
                         published=True)
    db.add(topic)
    db.flush()
    for kind, title, body, days, hour in (
        ("clase", "Clase de metodología", "Revisión de preguntas de investigación en clase.", 1, 18),
        ("cuestionario", "Pregunta de investigación", "Escribe una pregunta para tu proyecto.", 2, 17),
    ):
        scheduled = datetime.combine(today + timedelta(days=days), time(hour), tzinfo=local_zone)
        db.add(AcademicItem(section_id=section_id, author_id=teacher_id, parent_id=topic.id,
                            kind=kind, title=title, body=body,
                            starts_at=int(scheduled.timestamp()), published=True))
    db.add(AcademicNotice(section_id=section_id, sender_id=teacher_id, recipient_id=student_id,
                          source="profesor", title="Bienvenida a Metodología",
                          body="El tema y el primer cuestionario ya están disponibles.",
                          created_at=int(datetime.now(timezone.utc).timestamp())))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local-test-database", action="store_true", required=True)
    parser.parse_args()
    password = getpass("Contraseña para las cuentas ficticias (12 a 256 caracteres): ")
    if not 12 <= len(password) <= 256 or password != getpass("Repite la contraseña: "):
        parser.error("Revisa la longitud y la confirmación.")
    engine = database_engine()
    try:
        with Session(engine) as db, db.begin():
            seed(db, password)
    except ValueError as exc:
        parser.error(str(exc))
    finally:
        engine.dispose()
    for email, _, role in ACCOUNTS:
        print(f"{role}: {email}")


if __name__ == "__main__":
    main()
