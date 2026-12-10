import argparse
from getpass import getpass

from email_validator import EmailNotValidError, validate_email
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import database_engine
from .models import User, UserRole
from .security import ROLES, password_hasher


def main():
    parser = argparse.ArgumentParser(description="Crear una cuenta del portal")
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--role", required=True, choices=ROLES, action="append")
    args = parser.parse_args()
    try:
        email = validate_email(args.email, check_deliverability=False).normalized.lower()
    except EmailNotValidError as exc:
        parser.error(str(exc))
    name = args.name.strip()
    if not 1 <= len(name) <= 160 or len(email) > 254:
        parser.error("Revisa la longitud del nombre y del correo.")
    password = getpass("Contraseña (12 a 256 caracteres): ")
    if not 12 <= len(password) <= 256 or password != getpass("Repite la contraseña: "):
        parser.error("La contraseña no cumple la longitud o las contraseñas no coinciden.")

    engine = database_engine()
    try:
        with Session(engine) as db, db.begin():
            if db.scalar(select(User.id).where(User.email == email)):
                parser.error("El correo ya está registrado.")
            user = User(email=email, password_hash=password_hasher.hash(password), name=name)
            db.add(user)
            db.flush()
            db.add_all(UserRole(user_id=user.id, role=role) for role in sorted(set(args.role)))
    finally:
        engine.dispose()
    print("Cuenta creada.")


if __name__ == "__main__":
    main()
