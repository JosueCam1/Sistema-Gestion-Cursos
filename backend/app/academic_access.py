"""Explicit academic access for users also represented in the admissions database."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import ForeignKey, String, select, true
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base
from .mil22_models import MilLink
from .models import User
from .security import current_user, db_session, require_origin, user_roles

router = APIRouter(prefix="/academic/access", tags=["Acceso académico"])
ACADEMIC_ROLES = ("administrador", "profesor", "estudiante")
NATIVE_ACADEMIC = {"ADMIN": "administrador", "TUTOR": "profesor", "POSTULANTE": "estudiante"}


class AcademicAccess(Base):
    __tablename__ = "academic_access"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[str] = mapped_column(String(32))


def native_identifier(db, identifier):
    return db.scalar(select(MilLink.source_id).where(
        MilLink.entity == "user", MilLink.portal_id == identifier))


def role_from_source(store, source_id, user):
    tables = store.tables
    native, catalog = tables["USUARIOS"], tables["ROLES"]
    try:
        with store.engine.connect() as conn:
            match = conn.execute(select(native.c.EMAIL, catalog.c.NOMBRE)
                .join(catalog, catalog.c.ID_ROL == native.c.ID_ROL)
                .where(native.c.ID_USUARIO == source_id, native.c.ACTIVO == true())).one_or_none()
    except SQLAlchemyError:
        return None
    if not match or match.EMAIL.casefold().strip() != user.email.casefold().strip():
        return None
    return NATIVE_ACADEMIC.get(match.NOMBRE)


def academic_roles_for(db, user, store):
    if not user.active:
        return []
    roles = [role for role in ACADEMIC_ROLES if role in user_roles(db, user.id)]
    source_id = native_identifier(db, user.id) if store is not None else None
    if source_id is None:
        return roles
    # A tutor is the same account as a professor, but academic group membership is separate.
    authority = role_from_source(store, source_id, user)
    if not authority or authority not in roles:
        return []
    if authority in {"administrador", "profesor"}:
        return [authority]
    grant = db.get(AcademicAccess, user.id)
    return [authority] if grant and grant.role == authority else []


def require_academic(request: Request, user=Depends(current_user), db=Depends(db_session)):
    effective = academic_roles_for(db, user, request.app.state.admissions)
    if not effective:
        raise HTTPException(409, "Esta cuenta no tiene acceso académico. Administración debe habilitarlo por separado.")
    db.info["academic_actor"] = (user.id, effective)
    return user


def academic_user_roles(db, user_id):
    actor = db.info.get("academic_actor")
    if actor and actor[0] == user_id:
        return actor[1]
    return user_roles(db, user_id)


@router.get("/me")
def get_access(request: Request, user=Depends(current_user), db=Depends(db_session)):
    return {"roles": academic_roles_for(db, user, request.app.state.admissions)}


class GrantRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


@router.put("/{user_id}", dependencies=[Depends(require_origin)])
def grant_access(user_id: int, data: GrantRequest, request: Request,
                 actor=Depends(require_academic), db=Depends(db_session)):
    store = request.app.state.admissions
    if "administrador" not in academic_roles_for(db, actor, store):
        raise HTTPException(403, "Solo administración puede habilitar el acceso académico.")
    user = db.get(User, user_id)
    source_id = native_identifier(db, user_id)
    if not user or not source_id or store is None:
        raise HTTPException(404, "Esta cuenta no usa el vínculo de admisiones.")
    grant = db.get(AcademicAccess, user_id)
    if not data.enabled:
        if grant:
            db.delete(grant)
            db.commit()
        return {"enabled": False}
    role = role_from_source(store, source_id, user)
    if not user.active or role != "estudiante" or role not in user_roles(db, user_id):
        raise HTTPException(409, "Solo se habilita a un postulante activo y verificado.")
    if grant and grant.role != role:
        raise HTTPException(409, "Revisa el rol vinculado antes de habilitar el acceso.")
    if not grant:
        db.add(AcademicAccess(user_id=user_id, role=role))
        db.commit()
    return {"enabled": True, "role": role}
