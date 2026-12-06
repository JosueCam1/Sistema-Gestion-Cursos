"""Vincula un número autorizado a una cuenta ficticia del piloto."""
import argparse
from os import environ

from sqlalchemy import select, true
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .db import database_engine
from .models import User
from .seed_whatsapp_pilot import ACCOUNTS
from .whatsapp_cloud import CloudSettings
from .whatsapp_models import PilotContact


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", required=True, choices=[email for email, _, role in ACCOUNTS if role == "estudiante"])
    parser.add_argument("--number", required=True, help="Número de prueba en E.164")
    parser.add_argument("--consent-confirmed", action="store_true", required=True)
    args = parser.parse_args()
    cloud = CloudSettings.from_env()
    if environ.get("WHATSAPP_PILOT_ENABLED") != "true" or not cloud:
        parser.error("Se requiere la configuración Cloud del piloto.")
    number = args.number.removeprefix("+")
    if number not in cloud.allowlist:
        parser.error("El número debe estar en WHATSAPP_ALLOWLIST.")
    engine = database_engine()
    try:
        with Session(engine) as db, db.begin():
            user_id = db.scalar(select(User.id).where(User.email == args.email, User.active == true()))
            contact = db.get(PilotContact, user_id) if user_id is not None else None
            if not contact:
                parser.error("Carga primero las cuentas ficticias del piloto.")
            contact.number = "+" + number
            contact.opted_in = True
    except IntegrityError:
        parser.error("Ese número ya está vinculado a otra cuenta del piloto.")
    finally:
        engine.dispose()
    print("Número de prueba vinculado.")


if __name__ == "__main__":
    main()
