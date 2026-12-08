from dataclasses import dataclass, field
from datetime import date
from email.errors import HeaderParseError
from email.headerregistry import Address
from email.message import EmailMessage
from os import environ
from smtplib import SMTP, SMTP_SSL, SMTPException
from ssl import create_default_context
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import ForeignKey, String, Unicode, and_, select, true, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session, mapped_column

from .academic_access import academic_roles_for, academic_user_roles, native_identifier, require_academic
from .db import Base
from .models import User, UserRole
from .security import db_session, require_origin
from .whatsapp_models import PilotActivity, PilotEnrollment, PilotSection
from .whatsapp_pilot import pilot_today, process_reminders as process_whatsapp_reminders

def require_mail_admin(user=Depends(require_academic), db: Session = Depends(db_session)):
    if "administrador" not in academic_user_roles(db, user.id):
        raise HTTPException(403, "Solo administración puede gestionar la cola de correo académico.")


router = APIRouter(prefix="/notifications/email", tags=["Correo académico"],
                   dependencies=[Depends(require_mail_admin)])


class EmailNotice(Base):
    __tablename__ = "academic_email_notices"

    event_key: Mapped[str] = mapped_column(String(80), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    section_id: Mapped[int] = mapped_column(ForeignKey("wa_pilot_sections.id"))
    subject: Mapped[str] = mapped_column(Unicode(180))
    body: Mapped[str] = mapped_column(Unicode(2200))
    status: Mapped[str] = mapped_column(String(24), index=True)


class Publication(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    event_id: UUID
    section_id: int
    category: Literal["Asignación", "Anuncio", "Aviso académico"]
    title: str = Field(min_length=1, max_length=140, pattern=r"^[^\r\n]+$")
    message: str = Field(min_length=1, max_length=2000)


def recipients(section_id):
    query = (select(User.id)
            .join(PilotEnrollment, PilotEnrollment.user_id == User.id)
            .join(UserRole, and_(UserRole.user_id == User.id, UserRole.role == "estudiante"))
            .where(PilotEnrollment.section_id == section_id, User.active == true()))
    return query


def enqueue(db, key, section_id, subject, body):
    return enqueue_for(db, key, section_id, subject, body, db.scalars(recipients(section_id)).all())


def enqueue_for(db, key, section_id, subject, body, user_ids):
    queued = 0
    for user_id in user_ids:
        try:
            with db.begin_nested():
                db.add(EmailNotice(event_key=key, user_id=user_id, section_id=section_id,
                                   subject=subject, body=body, status="pendiente"))
                db.flush()
        except IntegrityError:
            if db.get(EmailNotice, (key, user_id)) is None:
                raise
        else:
            queued += 1
    return queued


def enqueue_deadlines(db: Session, today: date):
    activities = db.scalars(select(PilotActivity).where(
        PilotActivity.reminder_on <= today, PilotActivity.due_on >= today, PilotActivity.enabled == true()
    )).all()
    queued = 0
    for activity in activities:
        queued += enqueue(db, f"deadline:{activity.id}", activity.section_id,
                          "Recordatorio de entrega",
                          f"La actividad «{activity.title}» vence el {activity.due_on:%d/%m/%Y}.")
    db.commit()
    return queued


def mailbox(value):
    """Accept a single bare mailbox, never a display name or recipient list."""
    if not isinstance(value, str) or any(char in value for char in "\r\n"):
        return None
    try:
        parsed = Address(addr_spec=value.strip())
    except (HeaderParseError, ValueError, IndexError):
        return None
    if not parsed.username or not parsed.domain:
        return None
    return parsed.addr_spec


@dataclass(frozen=True)
class SMTPConfig:
    host: str
    port: int
    tls: str
    sender: str
    username: str = field(repr=False)
    password: str = field(repr=False)
    allowlist: frozenset[str]
    allow_all: bool

    @classmethod
    def from_environment(cls):
        tls = environ.get("ACADEMIC_SMTP_TLS", "implicit").strip().lower()
        if tls not in {"implicit", "starttls"}:
            raise ValueError("ACADEMIC_SMTP_TLS debe ser implicit o starttls.")
        try:
            port = int(environ.get("ACADEMIC_SMTP_PORT", "465" if tls == "implicit" else "587"))
        except ValueError:
            raise ValueError("ACADEMIC_SMTP_PORT debe ser un puerto SMTP válido.") from None
        if not 1 <= port <= 65535:
            raise ValueError("ACADEMIC_SMTP_PORT debe ser un puerto SMTP válido.")
        host = environ.get("ACADEMIC_SMTP_HOST", "").strip()
        sender = mailbox(environ.get("ACADEMIC_SMTP_FROM", ""))
        username = environ.get("ACADEMIC_SMTP_USER", "").strip()
        password = environ.get("ACADEMIC_SMTP_PASSWORD", "")
        if not (host and sender and username and password.strip()):
            raise ValueError("Faltan datos SMTP: revisa host, remitente, usuario y contraseña.")
        allowlist = set()
        for address in environ.get("ACADEMIC_SMTP_TEST_RECIPIENTS", "").split(","):
            if address.strip():
                parsed = mailbox(address)
                if not parsed:
                    raise ValueError("La lista de destinatarios SMTP contiene una dirección inválida.")
                allowlist.add(parsed.casefold())
        allow_all = environ.get("ACADEMIC_SMTP_ALLOW_ALL_RECIPIENTS", "").strip().lower() == "true"
        if bool(allowlist) == allow_all:
            raise ValueError("SMTP requiere una lista de prueba o autorización explícita para todos, no ambas.")
        return cls(host, port, tls, sender, username, password, frozenset(allowlist), allow_all)

    def send(self, address, subject, body):
        address = mailbox(address)
        if not address or (not self.allow_all and address.casefold() not in self.allowlist):
            return False
        message = EmailMessage()
        message["From"], message["To"], message["Subject"] = self.sender, address, subject
        message.set_content(body)
        context = create_default_context()
        if self.tls == "implicit":
            connection = SMTP_SSL(self.host, self.port, timeout=10, context=context)
        else:
            connection = SMTP(self.host, self.port, timeout=10)
        try:
            if self.tls == "starttls":
                connection.starttls(context=context)
            connection.login(self.username, self.password)
            rejected = connection.send_message(message, from_addr=self.sender, to_addrs=[address])
        finally:
            # Do not confuse a failure closing the connection with acceptance.
            try:
                connection.close()
            except OSError:
                pass
        return not rejected


def transport():
    mode = environ.get("ACADEMIC_EMAIL_MODE", "simulation").strip().lower()
    if mode == "simulation":
        return mode, None
    if mode != "smtp":
        raise ValueError("ACADEMIC_EMAIL_MODE debe ser simulation o smtp.")
    if environ.get("ACADEMIC_EMAIL_ENABLED") != "true":
        raise ValueError("Activa ACADEMIC_EMAIL_ENABLED antes de habilitar SMTP.")
    return mode, SMTPConfig.from_environment().send


def process_pending(db: Session, send, store=None):
    pending = db.execute(select(EmailNotice.event_key, EmailNotice.user_id)
                         .where(EmailNotice.status == "pendiente")
                         .order_by(EmailNotice.event_key, EmailNotice.user_id).limit(100)).all()
    counts = {}
    for key, user_id in pending:
        conditions = (EmailNotice.event_key == key, EmailNotice.user_id == user_id)
        claimed = db.execute(update(EmailNotice).where(*conditions, EmailNotice.status == "pendiente")
                             .values(status="procesando")).rowcount
        db.commit()
        if not claimed:
            continue
        notice = db.get(EmailNotice, (key, user_id))
        eligible = db.scalar(recipients(notice.section_id).where(User.id == user_id))
        if key.startswith("deadline:"):
            activity = db.get(PilotActivity, int(key.split(":", 1)[1]))
            eligible = eligible and activity and activity.enabled and activity.due_on >= pilot_today()
        recipient = db.get(User, user_id) if eligible else None
        if recipient and environ.get("MIL22_NATIVE_DATABASE_URL", "").strip() and native_identifier(db, user_id) is not None:
            # The bridge's mirrored mailbox alone cannot authorize a send. It must
            # still match the active authoritative identity and have classroom access.
            if store is None or "estudiante" not in academic_roles_for(db, recipient, store):
                recipient = None
        address = mailbox(recipient.email) if recipient else None
        if address is None:
            status = "cancelado"
        elif send is None:
            status = "simulado"
        else:
            try:
                accepted = send(address, notice.subject, notice.body)
            except (OSError, SMTPException, ValueError):
                status = "sin_confirmacion"
            else:
                status = "cancelado" if accepted is False else "aceptado_smtp"
        notice.status = status
        db.commit()
        counts[status] = counts.get(status, 0) + 1
    return counts


@router.get("/settings")
def settings():
    return {"mode": transport()[0]}


@router.post("/publications", status_code=202, dependencies=[Depends(require_origin)])
def publish(data: Publication, db: Session = Depends(db_session)):
    section = db.get(PilotSection, data.section_id)
    if section is None:
        raise HTTPException(404, "Paralelo no encontrado.")
    queued = enqueue(db, f"publication:{data.event_id}", section.id,
                     f"{data.category}: {data.title}",
                     f"{section.subject} · Paralelo {section.section}\n\n{data.message}")
    db.commit()
    return {"queued": queued}


def process_email_reminders(db: Session, mode, send, store=None):
    return {"mode": mode, "reminders": enqueue_deadlines(db, pilot_today()),
            "processed": process_pending(db, send, store)}


@router.post("/run", dependencies=[Depends(require_origin)])
def run(request: Request, db: Session = Depends(db_session)):
    return process_email_reminders(db, *transport(), request.app.state.admissions)


@router.post("/run-all", dependencies=[Depends(require_origin)])
def run_all(request: Request, db: Session = Depends(db_session)):
    email = process_email_reminders(db, *transport(), request.app.state.admissions)
    if not hasattr(request.app.state, "whatsapp_cloud"):
        return {"email": email, "whatsapp": None}
    try:
        whatsapp = process_whatsapp_reminders(db, request.app.state.whatsapp_cloud)
    except HTTPException as exc:
        if exc.status_code != 410:
            raise
        whatsapp = {"mode": "cloud", "expired": True, "queued": 0, "sent": 0}
    return {"email": email, "whatsapp": whatsapp}