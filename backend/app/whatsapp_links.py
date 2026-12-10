from hashlib import sha256
from secrets import token_urlsafe
from time import time
from urllib.parse import quote

from fastapi import HTTPException
from sqlalchemy import and_, delete, or_, select, true
from sqlalchemy.exc import IntegrityError

from .models import User, UserRole
from .whatsapp_models import PilotContact, PilotLink
from .whatsapp_registry import eligible_number, registered_phone


def digest(code):
    return sha256(code.encode("ascii")).hexdigest()


def start_link(db, user_id, number, cloud, admissions=None):
    if not cloud or not cloud.business_number:
        raise HTTPException(409, "La vinculación por WhatsApp todavía no está configurada.")
    cloud.require_active()
    registry = registered_phone(db, admissions, user_id)
    if registry.native:
        if not registry.number:
            raise HTTPException(422, "No hay un teléfono institucional válido. Solicita que lo actualicen en Admisiones.")
        if number is not None and number != registry.number:
            raise HTTPException(422, "Usa únicamente el teléfono registrado en Admisiones.")
        number = registry.number
    elif cloud.registered_only:
        raise HTTPException(403, "Se requiere una cuenta de estudiante con teléfono en Admisiones.")
    if not eligible_number(cloud, registry, number):
        raise HTTPException(422, "Ese número no está habilitado para vincular WhatsApp.")
    code = token_urlsafe(24)
    expires_at = int(time()) + 600
    challenge_digest = digest(code)
    try:
        db.execute(delete(PilotLink).where(or_(PilotLink.user_id == user_id, PilotLink.expires_at <= int(time()))))
        db.add(PilotLink(user_id=user_id, number=number, digest=challenge_digest, expires_at=expires_at))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Ya hay otra solicitud en curso. Vuelve a intentarlo.") from None
    return {"url": f"https://wa.me/{cloud.business_number}?text={quote('VINCULAR ' + code)}",
            "expires_at": expires_at, "request_id": challenge_digest[:24]}


def confirm_link(db, number, code, cloud, admissions=None):
    link = db.scalar(
        select(PilotLink).join(User, User.id == PilotLink.user_id)
        .join(UserRole, and_(UserRole.user_id == User.id, UserRole.role == "estudiante"))
        .where(PilotLink.digest == digest(code), PilotLink.number == "+" + number,
               PilotLink.expires_at > int(time()), User.active == true())
    )
    if link is None:
        return None
    user_id, phone, challenge_digest = link.user_id, link.number, link.digest
    if not eligible_number(cloud, registered_phone(db, admissions, user_id), phone):
        return None
    try:
        claim = db.execute(delete(PilotLink).where(
            PilotLink.user_id == user_id, PilotLink.digest == challenge_digest,
            PilotLink.expires_at > int(time()),
        ).execution_options(synchronize_session=False))
        if not claim.rowcount:
            db.rollback()
            return None
        owner = db.scalar(select(PilotContact.user_id).where(PilotContact.number == phone))
        if owner is not None and owner != user_id:
            db.commit()
            return None
        contact = db.get(PilotContact, user_id)
        if not contact:
            contact = PilotContact(user_id=user_id, number=phone, opted_in=False)
            db.add(contact)
        elif contact.number != phone or (cloud.registered_only and not contact.last_link_id):
            contact.number = phone
            contact.opted_in = False
        contact.last_link_id = challenge_digest[:24]
        db.commit()
    except IntegrityError:
        db.rollback()
        return None
    return "Tu número quedó vinculado. Escribe 1 para pendientes, 2 para plazos, 3 para tutor o 4 para avisos. Los avisos son opcionales y se activan desde el portal."
