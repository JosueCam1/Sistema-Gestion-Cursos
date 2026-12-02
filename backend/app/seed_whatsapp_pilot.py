"""Carga datos ficticios en una base local elegida explícitamente."""
import argparse
from datetime import timedelta
from getpass import getpass

from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import database_engine
from .models import User, UserRole
from .security import password_hasher
from .whatsapp_models import PilotActivity, PilotContact, PilotEnrollment, PilotSection
from .whatsapp_pilot import pilot_today

ACCOUNTS = (
    ("coordinacion-wa@example.com", "Coordinación piloto", "coordinador"),
    ("estudiante-wa@example.com", "Estudiante piloto", "postulante"),
    ("otra-estudiante-wa@example.com", "Otra estudiante piloto", "postulante"),
)


def seed(db: Session, password: str):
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
        db.add_all([
            PilotEnrollment(user_id=user.id, section_id=section.id),
            PilotContact(user_id=user.id, number=number, opted_in=opted_in),
            PilotActivity(section_id=section.id, title=activity, reminder_on=pilot_today(),
                          due_on=pilot_today() + timedelta(days=2)),
        ])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local-test-database", action="store_true", required=True)
    parser.parse_args()
    password = getpass("Contraseña para las tres cuentas ficticias (12 a 256 caracteres): ")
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
