"""Read the institutional number for the same active, mapped admissions identity."""
from dataclasses import dataclass
import logging
import re

from sqlalchemy import select, true
from sqlalchemy.exc import SQLAlchemyError

from .mil22_models import MilLink
from .models import User

logger = logging.getLogger(__name__)
PHONE = re.compile(r"[1-9][0-9]{7,14}")


@dataclass(frozen=True)
class RegisteredPhone:
    native: bool
    number: str | None = None


def normalize_registered_phone(value):
    if not isinstance(value, str) or not re.fullmatch(r"[+0-9 ().-]{8,30}", value):
        return None
    phone = re.sub(r"[ ().-]", "", value)
    if phone.startswith("+"):
        phone = phone[1:]
    elif phone.startswith("00"):
        phone = phone[2:]
    elif re.fullmatch(r"09[0-9]{8}", phone):
        phone = "593" + phone[1:]
    elif not re.fullmatch(r"5939[0-9]{8}", phone):
        return None
    return "+" + phone if PHONE.fullmatch(phone) else None


def registered_phone(db, store, portal_id):
    if store is None:
        return RegisteredPhone(False)
    source_id = db.scalar(select(MilLink.source_id).where(
        MilLink.entity == "user", MilLink.portal_id == portal_id,
    ))
    if source_id is None:
        return RegisteredPhone(False)
    portal = db.get(User, portal_id)
    if portal is None or not portal.active:
        return RegisteredPhone(True)
    users, roles = store.tables["USUARIOS"], store.tables["ROLES"]
    try:
        with store.engine.connect() as conn:
            row = conn.execute(select(users.c.EMAIL, users.c.TELEFONO).join(
                roles, users.c.ID_ROL == roles.c.ID_ROL,
            ).where(users.c.ID_USUARIO == source_id, users.c.ACTIVO == true(),
                    roles.c.NOMBRE == "POSTULANTE")).one_or_none()
    except SQLAlchemyError:
        logger.warning("No se pudo verificar el teléfono institucional de WhatsApp.")
        return RegisteredPhone(True)
    if row is None or row.EMAIL.strip().casefold() != portal.email.strip().casefold():
        return RegisteredPhone(True)
    return RegisteredPhone(True, normalize_registered_phone(row.TELEFONO))


def eligible_number(cloud, registry, number):
    """Require live identity match in registered mode, even at the point of use."""
    if not isinstance(number, str) or not number.startswith("+") or not PHONE.fullmatch(number[1:]):
        return False
    if registry.native and registry.number != number:
        return False
    if cloud and cloud.registered_only:
        return registry.native and (not cloud.allowlist or number[1:] in cloud.allowlist)
    return not cloud or number[1:] in cloud.allowlist
