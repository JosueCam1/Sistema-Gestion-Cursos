from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Literal
from uuid import uuid4
from os import environ
from time import time

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import and_, case, delete, select, true, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .admissions_nora import is_native_account, native_reply
from .academic import ASSESSMENTS, published_item
from .academic_access import AcademicAccess, academic_roles_for
from .academic_models import AcademicItem, AcademicNotice, AcademicSubmission, TeachingAssignment
from .mil22_models import MilCourse, MilEvidence, MilLink, MilTutor
from .models import User, UserRole
from .security import current_user, db_session, require_origin, user_roles
from .whatsapp_models import PilotActivity, PilotContact, PilotEnrollment, PilotLink, PilotNotice, PilotSection
from .whatsapp_links import start_link
from .whatsapp_registry import eligible_number, registered_phone

router = APIRouter(prefix="/whatsapp/pilot", tags=["WhatsApp local"])
mutating = [Depends(require_origin)]


def pilot_today() -> date:
    return datetime.now(timezone(timedelta(hours=-5))).date()


def require_staff(user: User = Depends(current_user), db: Session = Depends(db_session)):
    if "administrador" not in user_roles(db, user.id):
        raise HTTPException(403, "Esta acción requiere el rol de administrador.")


def require_student(user: User = Depends(current_user), db: Session = Depends(db_session)):
    if "estudiante" not in user_roles(db, user.id):
        raise HTTPException(403, "Esta acción requiere el rol de estudiante.")
    return user


def reminder_due_for(user_id, registered=False):
    old_only = true()
    if registered:
        old_only = (PilotActivity.academic_item_id.is_not(None)
                    & select(AcademicAccess.user_id).where(
                        AcademicAccess.user_id == user_id, AcademicAccess.role == "estudiante",
                    ).correlate(PilotEnrollment, PilotNotice).exists()
                    & ~select(MilCourse.section_id).where(
                        MilCourse.section_id == PilotActivity.section_id,
                    ).correlate(PilotActivity).exists())
    elif environ.get("MIL22_NATIVE_DATABASE_URL", "").strip():
        old_only = ~select(MilLink.source_id).where(
            MilLink.entity == "user", MilLink.portal_id == user_id,
        ).correlate(PilotEnrollment, PilotNotice).exists()
    return old_only & (PilotActivity.due_on >= pilot_today()) & (
        PilotActivity.academic_item_id.is_(None) | select(AcademicItem.id).where(
            AcademicItem.id == PilotActivity.academic_item_id,
            AcademicItem.starts_at >= int(time()), AcademicItem.deleted != true(), published_item(),
            ~select(AcademicSubmission.item_id).where(
                AcademicSubmission.item_id == AcademicItem.id, AcademicSubmission.user_id == user_id,
            ).correlate(AcademicItem, PilotEnrollment, PilotNotice).exists(),
            ~select(MilEvidence.item_id).where(
                MilEvidence.item_id == AcademicItem.id, MilEvidence.user_id == user_id,
                MilEvidence.status.in_(("PENDIENTE", "APROBADA")),
            ).correlate(AcademicItem, PilotEnrollment, PilotNotice).exists(),
        ).correlate(PilotActivity, PilotEnrollment, PilotNotice).exists()
    )


def reminder_due_flag(user_id, registered=False):
    # SQL Server uses CASE to project predicates as values.
    return case((reminder_due_for(user_id, registered), 1), else_=0)


def eligible_recipients(db: Session, registered=False):
    return db.execute(
        select(PilotActivity, PilotEnrollment.user_id)
        .join(PilotEnrollment, PilotEnrollment.section_id == PilotActivity.section_id)
        .join(PilotContact, PilotContact.user_id == PilotEnrollment.user_id)
        .join(User, User.id == PilotEnrollment.user_id)
        .join(UserRole, and_(UserRole.user_id == User.id, UserRole.role == "estudiante"))
        .outerjoin(PilotNotice, and_(
            PilotNotice.user_id == PilotEnrollment.user_id,
            PilotNotice.activity_id == PilotActivity.id,
        ))
        .where(PilotActivity.reminder_on <= pilot_today(), reminder_due_for(PilotEnrollment.user_id, registered), PilotActivity.enabled == true(),
               PilotContact.opted_in == true(), User.active == true(), PilotNotice.id.is_(None),
               PilotContact.last_link_id.is_not(None) if registered else true())
    ).all()


def enqueue_reminders(db: Session, registered=False) -> int:
    queued = 0
    for activity, user_id in eligible_recipients(db, registered):
        try:
            with db.begin_nested():
                db.add(PilotNotice(
                    activity_id=activity.id, user_id=user_id, status="pendiente",
                    body=f"Recordatorio: «{activity.title}» vence el {activity.due_on:%d/%m/%Y}. Revisa el portal académico.",
                ))
                db.flush()
        except IntegrityError:
            if db.scalar(select(PilotNotice.id).where(
                PilotNotice.activity_id == activity.id, PilotNotice.user_id == user_id
            )) is None:
                raise
        else:
            queued += 1
    db.commit()
    return queued


def simulate_dispatch(db: Session) -> int:
    pending = db.execute(
        select(PilotNotice.id, PilotContact.opted_in, User.active, UserRole.user_id, PilotEnrollment.user_id, PilotActivity.enabled,
               reminder_due_flag(PilotNotice.user_id))
        .join(User, User.id == PilotNotice.user_id)
        .outerjoin(PilotContact, PilotContact.user_id == User.id)
        .join(PilotActivity, PilotActivity.id == PilotNotice.activity_id)
        .outerjoin(PilotEnrollment, and_(PilotEnrollment.user_id == User.id,
                                        PilotEnrollment.section_id == PilotActivity.section_id))
        .outerjoin(UserRole, and_(UserRole.user_id == User.id, UserRole.role == "estudiante"))
        .where(PilotNotice.status == "pendiente")
    ).all()
    sent = 0
    for notice_id, opted_in, active, student_role, enrolled, enabled, due in pending:
        eligible = bool(opted_in and active and student_role is not None and enrolled is not None and enabled and due)
        result = db.execute(update(PilotNotice).where(
            PilotNotice.id == notice_id, PilotNotice.status == "pendiente"
        ).values(
            status="enviado_simulado" if eligible else "cancelado",
            provider_id=f"local-{uuid4().hex}" if eligible else None,
        ))
        if eligible:
            sent += result.rowcount
    db.commit()
    return sent


class Invite(BaseModel):
    url: Annotated[str, StringConstraints(
        max_length=255, pattern=r"^https://chat\.whatsapp\.com/[A-Za-z0-9_-]{12,64}$"
    )]


class AssistantInput(BaseModel):
    option: Literal["pendientes", "plazos", "tutor", "avisos", "ayuda", "detalle", "estado"]
    item_id: int | None = Field(default=None, gt=0, le=2147483647)


class LinkInput(BaseModel):
    number: Annotated[str, StringConstraints(pattern=r"^\+[1-9][0-9]{7,14}$", max_length=16)] | None = None


class Consent(BaseModel):
    enabled: bool


class Delivery(BaseModel):
    status: Literal["entregado_simulado", "fallido_simulado"]


class NoticeView(BaseModel):
    id: int
    activity_id: int
    body: str
    status: str
    provider_id: str | None


def student_sections(db: Session, user_id: int):
    return (
        select(PilotSection)
        .join(PilotEnrollment, PilotEnrollment.section_id == PilotSection.id)
        .where(PilotEnrollment.user_id == user_id)
        .order_by(PilotSection.subject, PilotSection.section, PilotSection.id)
    )


@router.get("/mode", dependencies=[Depends(current_user)])
def mode(request: Request):
    cloud = request.app.state.whatsapp_cloud
    return {"mode": "cloud" if cloud else "simulation",
            "scope": ("registered" if cloud.registered_only else "pilot") if cloud else None,
            "expires_at": cloud.expires_at if cloud else None,
            "reminders_available": not cloud or cloud.reminders_available,
            "link_available": bool(cloud and cloud.active() and cloud.business_number)}


@router.get("/me/groups")
def my_groups(request: Request, user: User = Depends(require_student), db: Session = Depends(db_session)):
    if is_native_account(db, request.app.state.admissions, user.id):
        return []
    return [
        {"subject": section.subject, "section": section.section,
         "term": section.term, "invite_url": section.invite_url}
        for section in db.scalars(student_sections(db, user.id))
    ]


@router.get("/sections", dependencies=[Depends(require_staff)])
def sections(db: Session = Depends(db_session)):
    return [
        {"id": section.id, "subject": section.subject, "section": section.section,
         "term": section.term, "invite_url": section.invite_url}
        for section in db.scalars(select(PilotSection).order_by(PilotSection.id))
    ]


@router.put("/sections/{section_id}/invite", dependencies=[*mutating, Depends(require_staff)])
def save_invite(section_id: int, data: Invite, db: Session = Depends(db_session)):
    section = db.get(PilotSection, section_id)
    if not section:
        raise HTTPException(404, "Materia o paralelo no disponible.")
    section.invite_url = data.url
    db.commit()
    return {"invite_url": data.url}


def current_verified_contact(db, user, request, registry=None):
    contact = db.get(PilotContact, user.id)
    cloud = request.app.state.whatsapp_cloud
    return contact if (contact and (not cloud or not cloud.registered_only or contact.last_link_id)
                       and eligible_number(cloud, registry or registered_phone(
                           db, request.app.state.admissions, user.id,
                       ), contact.number)) else None


def student_contact(db: Session, user: User, request: Request) -> PilotContact:
    contact = current_verified_contact(db, user, request)
    if not contact or "estudiante" not in user_roles(db, user.id):
        raise HTTPException(404, "Esta cuenta no tiene un número vinculado en el piloto.")
    return contact


@router.get("/me/chat")
def chat_entry(request: Request, user: User = Depends(require_student), db: Session = Depends(db_session)):
    cloud = request.app.state.whatsapp_cloud
    if not (cloud and cloud.active() and cloud.business_number and current_verified_contact(db, user, request)):
        return {"url": None}
    return {"url": f"https://wa.me/{cloud.business_number}"}


@router.get("/me/link")
def link_status(request: Request, user: User = Depends(require_student), db: Session = Depends(db_session)):
    registry = registered_phone(db, request.app.state.admissions, user.id)
    cloud = request.app.state.whatsapp_cloud
    contact = current_verified_contact(db, user, request, registry)
    result = {"linked": contact is not None, "last_digits": contact.number[-4:] if contact else None,
              "enabled": bool(contact and contact.opted_in),
              "last_link_id": contact.last_link_id if contact else None}
    if registry.native or (cloud and cloud.registered_only):
        result.update(source_phone_required=True,
                      registered_last_digits=registry.number[-4:] if registry.number else None)
    return result


@router.post("/me/link", status_code=201, dependencies=mutating)
def create_link(data: LinkInput, request: Request, user: User = Depends(require_student),
                db: Session = Depends(db_session)):
    return start_link(db, user.id, data.number, request.app.state.whatsapp_cloud, request.app.state.admissions)


@router.delete("/me/link", status_code=204, dependencies=mutating)
def unlink(user: User = Depends(require_student), db: Session = Depends(db_session)):
    db.execute(delete(PilotLink).where(PilotLink.user_id == user.id))
    db.execute(delete(PilotContact).where(PilotContact.user_id == user.id))
    db.commit()


@router.get("/me/consent")
def get_consent(request: Request, user: User = Depends(current_user), db: Session = Depends(db_session)):
    return {"enabled": student_contact(db, user, request).opted_in}


@router.put("/me/consent", dependencies=mutating)
def save_consent(data: Consent, request: Request, user: User = Depends(current_user), db: Session = Depends(db_session)):
    student_contact(db, user, request).opted_in = data.enabled
    db.commit()
    return {"enabled": data.enabled}


@router.post("/me/assistant", dependencies=mutating)
def assistant(
    data: AssistantInput, request: Request, user: User = Depends(require_student), db: Session = Depends(db_session),
):
    if data.option == "detalle" and data.item_id is None:
        raise HTTPException(422, "Selecciona un tema o una asignación.")
    return {"reply": nora_reply(db, request.app.state.admissions, user.id, data.option,
                                data.item_id if data.option == "detalle" else None)}


class NoraQuestion(BaseModel):
    question: str = Field(min_length=1, max_length=750)
    item_id: int | None = Field(default=None, ge=1, le=2147483647)
    context_item_id: int | None = Field(default=None, ge=1, le=2147483647)
    previous_question: str | None = Field(default=None, max_length=750)


@router.post("/me/question", dependencies=mutating)
def natural_question(data: NoraQuestion, request: Request, user: User = Depends(require_student),
                     db: Session = Depends(db_session)):
    from .nora_chat import answer
    return answer(db, request.app.state.admissions, user.id, data.question, data.item_id, data.context_item_id, data.previous_question)


def nora_reply(db, admissions, user_id, option, item_id=None):
    if item_id is not None:
        user = db.get(User, user_id)
        if user is None or "estudiante" not in academic_roles_for(db, user, admissions):
            return "Ese tema o asignación no está disponible en tus cursos."
        return contextual_reply(db, user_id, item_id, classroom_only=is_native_account(db, admissions, user_id))
    native = native_reply(db, admissions, user_id, option)
    if native is None:
        return assistant_reply(db, user_id, option)
    if option in {"pendientes", "plazos", "tutor", "avisos"}:
        user = db.get(User, user_id)
        if user is not None and "estudiante" in academic_roles_for(db, user, admissions):
            classroom = assistant_reply(db, user_id, option, classroom_only=True)
            return (f"Aula académica:\n{classroom}\n\nAdmisiones:\n{native}")[:3900]
    return native[:3900]


def non_admissions_section(section_id):
    return ~select(MilCourse.section_id).where(MilCourse.section_id == section_id).exists()


def contextual_reply(db: Session, user_id: int, item_id: int, classroom_only=False) -> str:
    query = select(AcademicItem.title, AcademicItem.kind, AcademicItem.starts_at, PilotSection.subject)
    item = db.execute(
        query
        .join(PilotEnrollment, PilotEnrollment.section_id == AcademicItem.section_id)
        .join(PilotSection, PilotSection.id == AcademicItem.section_id)
        .where(AcademicItem.id == item_id, PilotEnrollment.user_id == user_id,
               AcademicItem.kind.in_(ASSESSMENTS | {"tema"}), published_item(),
               AcademicItem.deleted != true(), non_admissions_section(AcademicItem.section_id)
               if classroom_only else true())
    ).one_or_none()
    if not item:
        return "Ese tema o asignación no está disponible en tus cursos."
    title, kind, starts_at, subject = item
    reply = f"{subject}: «{title}»."
    if kind in ASSESSMENTS and starts_at is not None:
        local = datetime.fromtimestamp(starts_at, timezone(timedelta(hours=-5)))
        reply += f" Fecha de entrega: {local:%d/%m/%Y %H:%M} (Ecuador)."
    reply += "\nAbre esta actividad en el portal para ver sus indicaciones. Escribe 3 para consultar quién es tu tutor."
    return reply



def assistant_reply(db: Session, linked_user_id: int, option: str, classroom_only=False) -> str:
    if option in {"ayuda", "estado"}:
        reply = "Escribe 1 (Pendientes), 2 (Plazos), 3 (Tutor) o 4 (Avisos). Si necesitas ayuda adicional, contacta a coordinación desde el portal."
    elif option == "tutor":
        lines = []
        query = student_sections(db, linked_user_id)
        if classroom_only:
            query = query.where(non_admissions_section(PilotSection.id))
        for section in db.scalars(query):
            if db.get(MilCourse, section.id):
                teachers = db.scalars(select(User.name).join(MilTutor, MilTutor.tutor_id == User.id)
                    .where(MilTutor.section_id == section.id, MilTutor.student_id == linked_user_id,
                           User.active == true()).order_by(User.name)).all()
            else:
                teachers = db.scalars(select(User.name).join(TeachingAssignment, TeachingAssignment.user_id == User.id)
                    .where(TeachingAssignment.section_id == section.id, User.active == true()).order_by(User.name)).all()
            lines.append(f"{section.subject} ({section.section}): {', '.join(teachers) or section.tutor}.")
        reply = "\n".join(lines) or "Todavía no tienes un tutor asignado. Contacta a coordinación desde el portal."
    elif option == "avisos":
        titles = db.scalars(
            select(AcademicNotice.title).where(AcademicNotice.recipient_id == linked_user_id,
                non_admissions_section(AcademicNotice.section_id) if classroom_only else true())
            .order_by(AcademicNotice.created_at.desc(), AcademicNotice.id.desc()).limit(5)
        ).all()
        reply = "\n".join(titles) or "No tienes avisos recientes."
        if titles:
            reply += "\nAbre el portal para leerlos completos."
    else:
        activities = (
            select(AcademicItem, PilotSection.subject)
            .join(PilotSection, PilotSection.id == AcademicItem.section_id)
            .join(PilotEnrollment, PilotEnrollment.section_id == PilotSection.id)
            .where(PilotEnrollment.user_id == linked_user_id, published_item(), AcademicItem.deleted != true(),
                   AcademicItem.kind.in_(ASSESSMENTS), AcademicItem.starts_at >= int(time()),
                   non_admissions_section(AcademicItem.section_id) if classroom_only else true(),
                   ~select(AcademicSubmission.item_id).where(
                       AcademicSubmission.item_id == AcademicItem.id,
                       AcademicSubmission.user_id == linked_user_id,
                   ).exists(),
                   ~select(MilEvidence.item_id).where(
                       MilEvidence.item_id == AcademicItem.id, MilEvidence.user_id == linked_user_id,
                       MilEvidence.status.in_(("PENDIENTE", "APROBADA")),
                   ).exists())
            .order_by(AcademicItem.starts_at, AcademicItem.id).limit(10)
        )
        rows = db.execute(activities).all()
        lines = [
            f"{subject}: {activity.title}"
            + (f" · {datetime.fromtimestamp(activity.starts_at, timezone(timedelta(hours=-5))):%d/%m/%Y %H:%M} (Ecuador)" if option == "plazos" else "")
            for activity, subject in rows
        ]
        reply = "\n".join(lines) or "No tienes entregas pendientes con un plazo próximo."
    return reply[:3900]


@router.get("/me/notices", response_model=list[NoticeView])
def my_notices(request: Request, user: User = Depends(require_student), db: Session = Depends(db_session)):
    store = request.app.state.admissions
    cloud = request.app.state.whatsapp_cloud
    if is_native_account(db, store, user.id) and not (
            cloud and cloud.registered_only and "estudiante" in academic_roles_for(db, user, store)):
        return []
    return list(db.scalars(select(PilotNotice).where(PilotNotice.user_id == user.id)
                           .order_by(PilotNotice.id.desc()).limit(50)))


@router.get("/notices", dependencies=[Depends(require_staff)], response_model=list[NoticeView])
def notices(db: Session = Depends(db_session)):
    return list(db.scalars(select(PilotNotice).order_by(PilotNotice.id.desc()).limit(50)))


@router.post("/reminders/run", dependencies=[*mutating, Depends(require_staff)])
def run_reminders(request: Request, db: Session = Depends(db_session)):
    return process_reminders(db, request.app.state.whatsapp_cloud, request.app.state.admissions)


def process_reminders(db: Session, cloud, admissions=None):
    if cloud:
        from .whatsapp_cloud import dispatch

        cloud.require_active()
        if not cloud.reminders_available:
            raise HTTPException(409, "Configura una plantilla de WhatsApp aprobada para enviar recordatorios.")
        return {"queued": enqueue_reminders(db, cloud.registered_only), "sent": dispatch(db, cloud, admissions), "mode": "cloud"}
    return {"queued": enqueue_reminders(db), "sent": simulate_dispatch(db), "mode": "simulation"}


@router.patch("/notices/{notice_id}/delivery", dependencies=[*mutating, Depends(require_staff)])
def update_delivery(notice_id: int, data: Delivery, request: Request, db: Session = Depends(db_session)):
    if request.app.state.whatsapp_cloud:
        raise HTTPException(409, "En modo Cloud los estados llegan desde Meta.")
    result = db.execute(update(PilotNotice).where(
        PilotNotice.id == notice_id,
        PilotNotice.status.in_(("enviado_simulado", data.status)),
    ).values(status=data.status))
    if not result.rowcount:
        notice = db.get(PilotNotice, notice_id)
        raise HTTPException(409 if notice else 404, "No se puede aplicar ese estado al aviso.")
    db.commit()
    return {"status": data.status}
