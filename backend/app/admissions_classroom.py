"""Explicit classroom enrollment after an approved native admission."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import Boolean, ForeignKey, UniqueConstraint, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session, mapped_column

from .academic_access import AcademicAccess
from .admissions_core import native_actor
from .db import Base
from .mil22_models import MilLink
from .models import User
from .security import db_session, require_origin, user_roles
from .whatsapp_models import PilotEnrollment, PilotSection

router = APIRouter(dependencies=[Depends(require_origin)])


class AdmissionClassroom(Base):
    __tablename__ = "admission_classrooms"
    __table_args__ = (UniqueConstraint("section_id", "user_id"),)

    admission_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    section_id: Mapped[int] = mapped_column(ForeignKey("wa_pilot_sections.id", ondelete="CASCADE"))
    created_membership: Mapped[bool] = mapped_column(Boolean)


class ClassroomInput(BaseModel):
    section_id: Annotated[int, Field(gt=0)]


@router.put("/enrollments/{identifier}/classroom")
def enroll_in_classroom(identifier: int, data: ClassroomInput, ctx=Depends(native_actor, scope="function"),
                        db: Session = Depends(db_session)):
    ctx.require("ADMIN")
    enrollment = ctx.enrollment(identifier)
    if enrollment["ESTADO_PROCESO"] != "APROBADO":
        raise HTTPException(409, "La inscripción debe estar aprobada para pasar al aula.")
    source_id = enrollment["ID_POSTULANTE"]
    native = ctx.row("USUARIOS", "ID_USUARIO", source_id)
    link = db.get(MilLink, ("user", source_id))
    user = db.get(User, link.portal_id) if link else None
    if (not native or not native["ACTIVO"] or not user or not user.active
            or user.email.casefold().strip() != native["EMAIL"].casefold().strip()
            or "estudiante" not in user_roles(db, user.id)
            or ctx.row("ROLES", "ID_ROL", native["ID_ROL"])["NOMBRE"] != "POSTULANTE"):
        raise HTTPException(409, "La cuenta de postulante debe estar activa y vinculada al portal.")
    if db.get(PilotSection, data.section_id) is None:
        raise HTTPException(404, "El paralelo académico no existe.")
    handoff = db.get(AdmissionClassroom, identifier)
    if handoff and (handoff.section_id != data.section_id or handoff.user_id != user.id):
        raise HTTPException(409, "Retira primero el vínculo previo con el aula.")
    membership = db.get(PilotEnrollment, (data.section_id, user.id))
    if not handoff and db.scalar(select(AdmissionClassroom.admission_id).where(
        AdmissionClassroom.section_id == data.section_id, AdmissionClassroom.user_id == user.id,
    )) is not None:
        raise HTTPException(409, "Otra inscripción ya está vinculada a este paralelo.")
    if not handoff:
        db.add(AdmissionClassroom(admission_id=identifier, user_id=user.id, section_id=data.section_id,
                                  created_membership=membership is None))
    elif membership is None:
        handoff.created_membership = True
    if membership is None:
        db.add(PilotEnrollment(section_id=data.section_id, user_id=user.id))
    if db.get(AcademicAccess, user.id) is None:
        db.add(AcademicAccess(user_id=user.id, role="estudiante"))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "La matrícula cambió durante la operación. Vuelve a consultar.") from None
    return {"id": identifier, "section_id": data.section_id}


@router.delete("/enrollments/{identifier}/classroom", status_code=204)
def remove_from_classroom(identifier: int, ctx=Depends(native_actor, scope="function"),
                          db: Session = Depends(db_session)):
    ctx.require("ADMIN")
    ctx.enrollment(identifier)
    handoff = db.get(AdmissionClassroom, identifier)
    if handoff:
        membership = db.get(PilotEnrollment, (handoff.section_id, handoff.user_id))
        if handoff.created_membership and membership:
            db.delete(membership)
        db.delete(handoff)
        db.commit()
