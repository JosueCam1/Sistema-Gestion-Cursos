import hmac
import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from os import environ
from time import time
from typing import Annotated
from unicodedata import normalize

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy import and_, select, true, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from .models import User, UserRole
from .security import db_session
from .whatsapp_models import PilotActivity, PilotContact, PilotEnrollment, PilotInbound, PilotNotice
from .whatsapp_pilot import nora_reply, reminder_due_flag
from .whatsapp_links import confirm_link
from .whatsapp_registry import PHONE, eligible_number, registered_phone

router = APIRouter(prefix="/whatsapp/webhook", tags=["WhatsApp Cloud"])
logger = logging.getLogger(__name__)
GRAPH_STATUSES = {"sent": "enviado", "delivered": "entregado", "read": "leido", "failed": "fallido"}


@dataclass(frozen=True)
class CloudSettings:
    started: datetime | None
    version: str
    phone_id: str
    allowlist: frozenset[str]
    template: str | None
    language: str | None
    token: str = field(repr=False)
    app_secret: str = field(repr=False)
    verify_token: str = field(repr=False)
    business_number: str | None = None
    registered_only: bool = False

    @classmethod
    def from_env(cls):
        if environ.get("WHATSAPP_MODE", "simulation") == "simulation":
            return None
        if environ.get("WHATSAPP_MODE") != "cloud":
            raise ValueError("WHATSAPP_MODE debe ser simulation o cloud.")
        scope = environ.get("WHATSAPP_CLOUD_SCOPE", "pilot").strip()
        if scope not in {"pilot", "registered"}:
            raise ValueError("WHATSAPP_CLOUD_SCOPE debe ser pilot o registered.")
        registered = scope == "registered"
        names = ("GRAPH_VERSION", "PHONE_ID", "TOKEN", "APP_SECRET", "VERIFY_TOKEN")
        if not registered:
            names += ("PILOT_START", "ALLOWLIST", "TEMPLATE", "LANGUAGE")
        values = {name: environ.get(f"WHATSAPP_{name}", "").strip() for name in names}
        missing = [f"WHATSAPP_{name}" for name, value in values.items() if not value]
        if missing:
            raise ValueError("Falta configurar " + ", ".join(missing))
        business_number = environ.get("WHATSAPP_BUSINESS_NUMBER", "").strip().removeprefix("+")
        if business_number and not PHONE.fullmatch(business_number):
            raise ValueError("WHATSAPP_BUSINESS_NUMBER debe ser un número internacional.")
        if registered and (not business_number or not environ.get("MIL22_NATIVE_DATABASE_URL", "").strip()):
            raise ValueError("El modo registrado requiere WHATSAPP_BUSINESS_NUMBER y MIL22_NATIVE_DATABASE_URL.")
        started = None if registered else datetime.fromisoformat(values["PILOT_START"])
        recipient = environ.get("WHATSAPP_TEST_RECIPIENT", "").strip().removeprefix("+")
        if recipient and (not registered or not PHONE.fullmatch(recipient) or recipient == business_number):
            raise ValueError("WHATSAPP_TEST_RECIPIENT requiere un destinatario internacional distinto del remitente, en modo registered.")
        allowlist = frozenset(filter(None, (recipient,))) if registered else frozenset(
            number.strip().removeprefix("+") for number in values["ALLOWLIST"].split(","))
        if ((started is not None and started.tzinfo is None) or not re.fullmatch(r"v[0-9]+\.[0-9]+", values["GRAPH_VERSION"])
                or not values["PHONE_ID"].isascii() or not values["PHONE_ID"].isdigit()
                or any(not PHONE.fullmatch(number) for number in allowlist)):
            raise ValueError("Revisa fecha con zona, versión Graph, ID del número y lista de prueba.")
        template = environ.get("WHATSAPP_TEMPLATE", "").strip() or None
        language = environ.get("WHATSAPP_LANGUAGE", "").strip() or None
        if bool(template) != bool(language):
            raise ValueError("Configura juntos WHATSAPP_TEMPLATE y WHATSAPP_LANGUAGE.")
        return cls(started.astimezone(timezone.utc) if started else None,
                   values["GRAPH_VERSION"], values["PHONE_ID"], allowlist, template, language,
                   values["TOKEN"], values["APP_SECRET"], values["VERIFY_TOKEN"],
                   business_number or None, registered)

    @property
    def expires_at(self) -> datetime | None:
        return self.started + timedelta(days=30) if self.started is not None else None

    @property
    def reminders_available(self) -> bool:
        return bool(self.active() and self.template and self.language)

    def active(self) -> bool:
        if self.registered_only:
            return True
        return self.started is not None and self.started <= datetime.now(timezone.utc) < self.expires_at

    def require_active(self):
        if not self.active():
            raise HTTPException(410, "El piloto de WhatsApp Cloud está fuera de su ventana de 30 días.")

    def send(self, number: str, message: dict) -> str:
        self.require_active()
        if not PHONE.fullmatch(number) or (not self.registered_only and number not in self.allowlist):
            raise ValueError("El destinatario no es un número habilitado.")
        response = httpx.post(
            f"https://graph.facebook.com/{self.version}/{self.phone_id}/messages",
            headers={"Authorization": f"Bearer {self.token}"},
            json={"messaging_product": "whatsapp", "to": number, **message},
            timeout=8,
        )
        response.raise_for_status()
        provider_id = response.json()["messages"][0]["id"]
        if not isinstance(provider_id, str) or not 1 <= len(provider_id) <= 255:
            raise ValueError("Identificador de mensaje inválido.")
        return provider_id


def dispatch(db: Session, cloud: CloudSettings, admissions=None) -> int:
    cloud.require_active()
    if not cloud.reminders_available:
        return 0
    candidates = db.execute(
        select(PilotNotice.id, User.id, PilotActivity.title, PilotActivity.due_on,
               PilotContact.number, PilotContact.opted_in, PilotContact.last_link_id, User.active,
               UserRole.user_id, PilotEnrollment.user_id, PilotActivity.enabled,
               reminder_due_flag(PilotNotice.user_id, cloud.registered_only))
        .join(PilotActivity, PilotActivity.id == PilotNotice.activity_id)
        .join(User, User.id == PilotNotice.user_id)
        .outerjoin(PilotContact, PilotContact.user_id == User.id)
        .outerjoin(PilotEnrollment, and_(PilotEnrollment.user_id == User.id,
                                        PilotEnrollment.section_id == PilotActivity.section_id))
        .outerjoin(UserRole, and_(UserRole.user_id == User.id, UserRole.role == "estudiante"))
        .where(PilotNotice.status == "pendiente").order_by(PilotNotice.id).limit(25)
    ).all()
    sent = 0
    for notice_id, user_id, title, date, phone, consent, verified, active, student, enrolled, enabled, due in candidates:
        cloud.require_active()
        number = (phone or "").removeprefix("+")
        eligible = bool(consent and active and student is not None and enrolled is not None
                        and enabled and due and (verified or not cloud.registered_only) and eligible_number(
                            cloud, registered_phone(db, admissions, user_id), phone,
                        ))
        claim = db.execute(update(PilotNotice).where(
            PilotNotice.id == notice_id, PilotNotice.status == "pendiente",
        ).values(status="procesando" if eligible else "cancelado"))
        db.commit()
        if not eligible or not claim.rowcount:
            continue

        provider_id = None
        try:
            provider_id = cloud.send(number, {
                "type": "template",
                "biz_opaque_callback_data": f"portal-pilot-{notice_id}",
                "template": {
                    "name": cloud.template, "language": {"code": cloud.language},
                    "components": [{"type": "body", "parameters": [
                        {"type": "text", "text": title},
                        {"type": "text", "text": date.strftime("%d/%m/%Y")},
                    ]}],
                },
            })
        except httpx.HTTPStatusError as exc:
            status = "incierto" if exc.response.status_code >= 500 else "fallido"
        except (httpx.RequestError, ValueError, KeyError, IndexError, TypeError, HTTPException):
            status = "incierto"
        else:
            status = "aceptado"
            sent += 1

        db.execute(update(PilotNotice).where(
            PilotNotice.id == notice_id, PilotNotice.status == "procesando",
        ).values(status=status, provider_id=provider_id))
        db.commit()
    return sent


def update_cloud_status(db: Session, event: dict):
    status = GRAPH_STATUSES.get(event.get("status"))
    provider_id = event.get("id")
    reference = re.fullmatch(r"portal-pilot-([0-9]{1,9})", event.get("biz_opaque_callback_data") or "")
    if status is None or not isinstance(provider_id, str) or not 1 <= len(provider_id) <= 255:
        return

    allowed = {
        "enviado": ("procesando", "incierto", "aceptado"),
        "entregado": ("procesando", "incierto", "aceptado", "enviado"),
        "leido": ("procesando", "incierto", "aceptado", "enviado", "entregado"),
        "fallido": ("procesando", "incierto", "aceptado", "enviado"),
    }[status]
    match = PilotNotice.provider_id == provider_id
    if reference:
        match = match | ((PilotNotice.id == int(reference[1])) & PilotNotice.provider_id.is_(None))
    db.execute(update(PilotNotice).where(match, PilotNotice.status.in_(allowed)).values(
        status=status, provider_id=provider_id,
    ))
    db.commit()


def handle_inbound(db: Session, cloud: CloudSettings, message: dict, admissions=None):
    number = message.get("from")
    message_id = message.get("id")
    if (not isinstance(number, str) or not PHONE.fullmatch(number)
            or ((not cloud.registered_only or cloud.allowlist) and number not in cloud.allowlist)
            or not isinstance(message_id, str) or not 1 <= len(message_id) <= 255
            or message.get("group_id") or message.get("type") != "text"):
        return
    text_payload = message.get("text")
    body = text_payload.get("body") if isinstance(text_payload, dict) else None
    if not isinstance(body, str):
        return
    try:
        age = time() - int(message["timestamp"])
    except (KeyError, ValueError, TypeError):
        return
    if not 0 <= age < 24 * 60 * 60:
        return

    code = re.fullmatch(r"(?i:VINCULAR) ([A-Za-z0-9_-]{32})", body.strip())
    if code:
        if cloud.business_number:
            reply = confirm_link(db, number, code[1], cloud, admissions)
            if reply:
                send_reply(cloud, number, reply)
        return

    user_id = db.scalar(
        select(PilotContact.user_id).join(User, User.id == PilotContact.user_id)
        .join(UserRole, and_(UserRole.user_id == User.id, UserRole.role == "estudiante"))
        .where(PilotContact.number == "+" + number, User.active == true(),
               PilotContact.last_link_id.is_not(None) if cloud.registered_only else true())
    )
    if user_id is None or not eligible_number(cloud, registered_phone(db, admissions, user_id), "+" + number):
        return
    try:
        db.add(PilotInbound(message_id=message_id))
        db.commit()
    except IntegrityError:
        db.rollback()
        if db.get(PilotInbound, message_id) is None:
            raise
        return

    incoming = normalize("NFKD", body.casefold().strip())
    incoming = "".join(char for char in incoming if not 0x300 <= ord(char) <= 0x36F)
    options = {"1": "pendientes", "2": "plazos", "3": "tutor", "4": "avisos", "5": "estado",
               "pendientes": "pendientes", "plazos": "plazos", "tutor": "tutor", "avisos": "avisos", "estado": "estado"}
    if incoming in {"baja", "stop"}:
        db.execute(update(PilotContact).where(PilotContact.user_id == user_id).values(opted_in=False))
        db.commit()
        reply = "Desactivamos tus avisos por WhatsApp. Puedes activarlos de nuevo desde el portal."
    else:
        context = re.fullmatch(r"nora ([1-9][0-9]{0,9})", incoming)
        item_id = int(context[1]) if context else None
        if not context and incoming not in options and environ.get("NORA_WHATSAPP_CHAT_ENABLED") == "true":
            from .nora_chat import answer
            result = answer(db, admissions, user_id, body)
            reply = result["reply"]
            if result["sources"]:
                reply += "\n\nFuente: " + "; ".join(source["title"] for source in result["sources"])
        else:
            option = options.get(incoming, "ayuda")
            reply = nora_reply(db, admissions, user_id, option,
                               item_id if item_id is not None and item_id <= 2147483647 else None)

    send_reply(cloud, number, reply)


def send_reply(cloud, number, reply):
    try:
        cloud.send(number, {"type": "text", "text": {"body": reply}})
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, HTTPException):
        # Repeating an ambiguous request can send the same answer twice.
        logger.warning("No se pudo confirmar una respuesta del asistente.")


@router.get("", response_class=PlainTextResponse)
def verify(
    request: Request,
    mode: Annotated[str, Query(alias="hub.mode")],
    token: Annotated[str, Query(alias="hub.verify_token")],
    challenge: Annotated[str, Query(alias="hub.challenge")],
):
    cloud = request.app.state.whatsapp_cloud
    cloud.require_active()
    if mode != "subscribe" or not hmac.compare_digest(token.encode(), cloud.verify_token.encode()):
        raise HTTPException(403, "Verificación incorrecta.")
    return challenge


def handle_events(db: Session, cloud: CloudSettings, payload: dict, admissions=None):
    if payload.get("object") != "whatsapp_business_account":
        return
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            if change.get("field") != "messages" or value.get("metadata", {}).get("phone_number_id") != cloud.phone_id:
                continue
            for status in value.get("statuses", []):
                update_cloud_status(db, status)
            for message in value.get("messages", []):
                handle_inbound(db, cloud, message, admissions)


@router.post("")
async def webhook(request: Request, db: Session = Depends(db_session)):
    cloud = request.app.state.whatsapp_cloud
    cloud.require_active()
    # Enforce the limit on received bytes, not on a client-supplied header.
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 1024 * 1024:
            raise HTTPException(413, "El evento de WhatsApp supera el tamaño admitido.")
        body.extend(chunk)
    expected = "sha256=" + hmac.digest(cloud.app_secret.encode(), body, "sha256").hex()
    signature = request.headers.get("x-hub-signature-256", "")
    if not hmac.compare_digest(signature.encode(), expected.encode()):
        raise HTTPException(403, "Firma incorrecta.")
    try:
        payload = json.loads(body)
        if not isinstance(payload, dict):
            raise ValueError()
    except ValueError:
        raise HTTPException(400, "Cuerpo JSON inválido.") from None
    await run_in_threadpool(handle_events, db, cloud, payload, request.app.state.admissions)
    return {"received": True}
