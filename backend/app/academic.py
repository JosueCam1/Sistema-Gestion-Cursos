from datetime import datetime, timedelta, timezone
import json
from os import environ
from urllib.parse import quote
from uuid import uuid4
from time import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, EmailStr, Field, HttpUrl, SecretStr
from sqlalchemy import Float, case, cast, delete, func, select, true
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .academic_access import AcademicAccess, academic_user_roles, native_identifier, role_from_source
from .academic_models import (AcademicAttendance, AcademicComment, AcademicCover, AcademicGrade,
                              AcademicFile, AcademicItem, AcademicNotice, AcademicSubmission, TeachingAssignment)
from .mil22_models import MilActivity, MilCourse, MilEnrollment, MilEvidence, MilLink, MilTutor, PortalEvidenceFile
from .models import LoginSession, Program, User, UserRole, UserPreferences
from .security import current_user, db_session, password_hasher, require_origin
from .whatsapp_models import PilotActivity, PilotContact, PilotEnrollment, PilotSection

router = APIRouter(prefix="/academic", tags=["Gestión académica"])
writes = [Depends(require_origin)]
db_dep = Depends(db_session)
user_dep = Depends(current_user)
RoleName = Literal["administrador", "profesor", "estudiante"]
ASSESSMENTS = {"tarea", "actividad", "examen", "evaluacion", "cuestionario"}
FILE_TYPES = {"application/pdf": b"%PDF-", "image/png": b"\x89PNG\r\n\x1a\n",
              "image/jpeg": b"\xff\xd8\xff"}
MAX_FILE_SIZE = 8 * 1024 * 1024


class CleanModel(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)


class AccountInput(CleanModel):
    name: str = Field(min_length=1, max_length=160)
    email: EmailStr
    role: RoleName
    active: bool = True


class AccountCreate(AccountInput):
    password: SecretStr = Field(min_length=12, max_length=256)


class PasswordInput(CleanModel):
    password: SecretStr = Field(min_length=12, max_length=256)


class SectionInput(CleanModel):
    subject: str = Field(min_length=1, max_length=100)
    section: str = Field(min_length=1, max_length=40)
    term: str = Field(min_length=1, max_length=40)


class ItemInput(CleanModel):
    title: str = Field(min_length=1, max_length=160)
    body: str = Field(default="", max_length=16000)
    kind: Literal["tema", "material", "clase", "tarea", "actividad", "cuestionario", "examen", "evaluacion"]
    starts_at: AwareDatetime | None = None
    published: bool = False
    parent_id: int | None = None


class CommentInput(CleanModel):
    body: str = Field(min_length=1, max_length=4000)


class NoticeInput(CommentInput):
    body: str = Field(min_length=1, max_length=2200)
    title: str = Field(min_length=1, max_length=160, pattern=r"^[^\r\n]+$")
    student_id: int | None = None
    email: bool = False


class GradeInput(CleanModel):
    score: int = Field(ge=0, le=100)
    rubric: str = Field(default="", max_length=8000)
    feedback: str = Field(default="", max_length=8000)


class AttendanceInput(BaseModel):
    status: Literal["presente", "ausente", "tarde", "justificado"]


class CoverInput(BaseModel):
    url: HttpUrl


def is_admin(db, user):
    return "administrador" in academic_user_roles(db, user.id)


def admin_only(user: User = user_dep, db: Session = db_dep):
    if not is_admin(db, user):
        raise HTTPException(403, "Se requiere el rol de administrador.")
    return user


def fail_missing():
    raise HTTPException(404, "Recurso académico no disponible.")


def can_teach(db, user, section_id):
    return is_admin(db, user) or (
        "profesor" in academic_user_roles(db, user.id)
        and db.get(TeachingAssignment, (section_id, user.id)) is not None
    )


def enrolled(db, section_id, user_id):
    return db.get(PilotEnrollment, (section_id, user_id)) is not None


def academic_section_available(db, section_id):
    # A native admissions course is not a teacher's academic parallel.
    return not (environ.get("MIL22_NATIVE_DATABASE_URL", "").strip() and db.get(MilCourse, section_id))


def course_access(db, user, section_id, manage=False):
    section = db.get(PilotSection, section_id)
    if not academic_section_available(db, section_id):
        fail_missing()
    if not section or not (can_teach(db, user, section_id) or
                           (not manage and "estudiante" in academic_user_roles(db, user.id) and enrolled(db, section_id, user.id))):
        fail_missing()
    return section


def get_item(db, user, item_id, manage=False):
    item = db.get(AcademicItem, item_id)
    if not item or item.deleted:
        fail_missing()
    course_access(db, user, item.section_id, manage)
    if manage and not is_admin(db, user) and item.author_id != user.id:
        fail_missing()
    if not can_teach(db, user, item.section_id):
        parent = db.get(AcademicItem, item.parent_id) if item.parent_id else None
        if not item.published or (parent and (parent.deleted or not parent.published)):
            fail_missing()
    return item


def fields(record, *names):
    return {name: getattr(record, name) for name in names}


def source_evaluation(native):
    return {"type": native.source_type, "weight": float(native.weight),
            "requires_pdf": native.requires_pdf} if native else None


def view_item(item, db):
    native = db.get(MilActivity, item.id)
    return {**fields(item, "id", "section_id", "author_id", "parent_id", "kind",
                     "title", "body", "starts_at", "published"),
            "source_evaluation": source_evaluation(native),
            "has_file": db.scalar(select(AcademicFile.item_id).where(AcademicFile.item_id == item.id)) is not None}


def save(db):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "La operación entra en conflicto con un registro existente.") from None


def user_view(db, user):
    return {**fields(user, "id", "name", "email", "active"), "roles": academic_user_roles(db, user.id),
            "source_managed": identity_is_managed(db, user.id)}


def identity_is_managed(db, user_id):
    return db.scalar(select(MilLink.source_id).where(
        MilLink.entity == "user", MilLink.portal_id == user_id)) is not None


def target_user(db, user_id):
    user = db.get(User, user_id)
    if not user:
        fail_missing()
    return user


def validate_email(email):
    email = str(email).lower()
    if len(email) > 254:
        raise HTTPException(422, "El correo es demasiado largo.")
    return email


@router.get("/users", dependencies=[Depends(admin_only)])
def accounts(request: Request, db: Session = db_dep):
    store = request.app.state.admissions
    result = []
    for person in db.scalars(select(User).order_by(User.id)):
        view = user_view(db, person)
        grant = db.get(AcademicAccess, person.id) if store is not None and view["source_managed"] else None
        view["academic_enabled"] = (bool(grant and grant.role == "estudiante")
                                    if store is not None and view["source_managed"]
                                    and "estudiante" in view["roles"] else None)
        result.append(view)
    return result


@router.post("/users", status_code=201, dependencies=writes + [Depends(admin_only)])
def create_account(data: AccountCreate, db: Session = db_dep):
    with db.no_autoflush:
        user = User(name=data.name, email=validate_email(data.email), active=data.active,
                    password_hash=password_hasher.hash(data.password.get_secret_value()))
        db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "El correo ya está registrado.") from None
    db.add(UserRole(user_id=user.id, role=data.role))
    save(db)
    return user_view(db, user)


@router.put("/users/{user_id}", dependencies=writes)
def edit_account(user_id: int, data: AccountInput, actor: User = Depends(admin_only), db: Session = db_dep):
    if identity_is_managed(db, user_id):
        raise HTTPException(409, "Edita la identidad y el acceso desde la base de admisiones.")
    user = target_user(db, user_id)
    if actor.id == user_id and (not data.active or data.role != "administrador"):
        raise HTTPException(409, "Conserva tu cuenta de administrador activa.")
    previous = academic_user_roles(db, user_id)
    user.name, user.email, user.active = data.name, validate_email(data.email), data.active
    if previous != [data.role]:
        db.execute(delete(UserRole).where(UserRole.user_id == user_id))
        db.execute(delete(TeachingAssignment).where(TeachingAssignment.user_id == user_id))
        db.execute(delete(PilotEnrollment).where(PilotEnrollment.user_id == user_id))
        db.add(UserRole(user_id=user_id, role=data.role))
    if not data.active or previous != [data.role]:
        db.execute(delete(LoginSession).where(LoginSession.user_id == user_id))
    save(db)
    return user_view(db, user)


@router.put("/users/{user_id}/password", status_code=204, dependencies=writes + [Depends(admin_only)])
def reset_password(user_id: int, data: PasswordInput, db: Session = db_dep):
    target_user(db, user_id).password_hash = password_hasher.hash(data.password.get_secret_value())
    db.execute(delete(LoginSession).where(LoginSession.user_id == user_id))
    save(db)
    return Response(status_code=204)


@router.delete("/users/{user_id}", status_code=204, dependencies=writes)
def remove_account(user_id: int, actor: User = Depends(admin_only), db: Session = db_dep):
    if identity_is_managed(db, user_id):
        raise HTTPException(409, "Retira esta cuenta en la base de admisiones.")
    if actor.id == user_id:
        raise HTTPException(409, "No puedes retirar tu propia cuenta de administrador.")
    user = target_user(db, user_id)
    user.active = False
    user.name = "Cuenta eliminada"
    user.email = f"eliminada-{uuid4().hex}@example.invalid"
    user.password_hash = password_hasher.hash(uuid4().hex)
    for model in (UserRole, TeachingAssignment, PilotEnrollment, LoginSession, PilotContact, UserPreferences):
        db.execute(delete(model).where(model.user_id == user_id))
    save(db)
    return Response(status_code=204)


def section_scope(roles, user_id):
    query = select(PilotSection.id)
    if environ.get("MIL22_NATIVE_DATABASE_URL", "").strip():
        query = query.where(~select(MilCourse.section_id).where(MilCourse.section_id == PilotSection.id).exists())
    if "administrador" in roles:
        return query
    relationship = TeachingAssignment if "profesor" in roles else PilotEnrollment
    return query.join(relationship, relationship.section_id == PilotSection.id).where(
        relationship.user_id == user_id
    )


def published_item():
    parent = AcademicItem.__table__.alias("visible_parent")
    return (AcademicItem.published == true()) & (
        AcademicItem.parent_id.is_(None) | select(parent.c.id).where(
            parent.c.id == AcademicItem.parent_id,
            parent.c.section_id == AcademicItem.section_id,
            parent.c.published == true(),
            parent.c.deleted != true(),
        ).exists()
    )


@router.get("/overview")
def overview(user: User = user_dep, db: Session = db_dep):
    roles = academic_user_roles(db, user.id)
    admin, teacher = "administrador" in roles, "profesor" in roles
    if not (admin or teacher or "estudiante" in roles):
        raise HTTPException(403, "La cuenta no tiene un rol asignado.")
    scope = section_scope(roles, user.id)
    metrics = {"sections": db.scalar(select(func.count()).select_from(scope.subquery()))}
    notices = select(func.count()).select_from(AcademicNotice)
    if not admin:
        notices = notices.where(AcademicNotice.recipient_id == user.id)
    metrics["notices"] = db.scalar(notices)
    if admin:
        metrics["programs"] = db.scalar(select(func.count()).select_from(Program))
        metrics["accounts"] = db.scalar(select(func.count()).select_from(User).where(User.active == true()))
        return {"metrics": metrics, "upcoming": []}

    filters = [AcademicItem.section_id.in_(scope), AcademicItem.deleted != true()]
    if not teacher:
        filters.append(published_item())
    items = select(func.count()).select_from(AcademicItem).where(*filters)
    metrics["assessments"] = db.scalar(items.where(AcademicItem.kind.in_(ASSESSMENTS)))
    metrics["published" if teacher else "classes"] = db.scalar(
        items.where(published_item() if teacher else AcademicItem.kind == "clase")
    )
    overview_items = select(
        AcademicItem.id, AcademicItem.section_id, AcademicItem.kind, AcademicItem.title,
        AcademicItem.starts_at, PilotSection.subject, PilotSection.section,
    ).join(PilotSection, PilotSection.id == AcademicItem.section_id).where(*filters)
    now = int(time())
    upcoming = db.execute(overview_items.where(
        AcademicItem.starts_at >= now, AcademicItem.kind.in_(ASSESSMENTS | {"clase"}),
    ).order_by(AcademicItem.starts_at, AcademicItem.id).limit(4))
    result = {"metrics": metrics, "upcoming": [dict(row._mapping) for row in upcoming]}
    if not teacher:
        def own_record(model):
            return select(model.item_id).where(
                model.item_id == AcademicItem.id, model.user_id == user.id,
            )
        pending = db.execute(overview_items.where(
            AcademicItem.kind.in_(ASSESSMENTS), ~own_record(AcademicSubmission).exists(),
            ~own_record(AcademicGrade).exists(),
            ~own_record(MilEvidence).where(MilEvidence.status != "RECHAZADA").exists(),
        ).order_by(
            case((AcademicItem.starts_at >= now, 0), (AcademicItem.starts_at.is_not(None), 1), else_=2),
            case((AcademicItem.starts_at < now, -AcademicItem.starts_at), else_=AcademicItem.starts_at),
            AcademicItem.id,
        ).limit(6))
        result["pending"] = [dict(row._mapping) for row in pending]
    return result


@router.get("/student-home")
def student_home(user: User = user_dep, db: Session = db_dep):
    if "estudiante" not in academic_user_roles(db, user.id):
        raise HTTPException(403, "Este tablero corresponde al estudiante.")
    scope = section_scope(["estudiante"], user.id)
    enrolled_courses = db.execute(
        select(PilotSection, AcademicCover.approved_url)
        .outerjoin(AcademicCover, AcademicCover.section_id == PilotSection.id)
        .where(PilotSection.id.in_(scope))
        .order_by(PilotSection.subject, PilotSection.section, PilotSection.id)
    ).all()
    active_items = [AcademicItem.section_id.in_(scope), AcademicItem.deleted != true(),
                    published_item(), AcademicItem.kind.in_(ASSESSMENTS)]
    grade_rows = db.execute(
        select(AcademicItem.section_id, func.avg(cast(AcademicGrade.score, Float)).label("mean"))
        .select_from(AcademicItem).join(AcademicGrade, AcademicGrade.item_id == AcademicItem.id)
        .where(*active_items, AcademicGrade.user_id == user.id).group_by(AcademicItem.section_id)
    ).all()
    scores = {section_id: round(float(mean), 1) for section_id, mean in grade_rows}
    courses = [{**fields(course, "id", "subject", "section", "term"), "cover": cover,
                "average": scores.get(course.id)} for course, cover in enrolled_courses]

    def has_record(model, *extra):
        return select(model.item_id).where(model.item_id == AcademicItem.id, model.user_id == user.id, *extra).exists()

    completed = has_record(AcademicSubmission) | has_record(AcademicGrade) | has_record(MilEvidence, MilEvidence.status != "RECHAZADA")
    status = case((completed, "entregada"),
                  (AcademicItem.starts_at < int(time()), "atrasada"), else_="pendiente")
    assignments = select(AcademicItem.id, AcademicItem.title, AcademicItem.kind, AcademicItem.starts_at,
                         AcademicItem.section_id, status.label("status")).where(*active_items).subquery()
    counts = db.execute(select(assignments.c.section_id, assignments.c.status, func.count().label("total"))
                        .group_by(assignments.c.section_id, assignments.c.status)).all()
    rows = db.execute(select(assignments).order_by(
        case((assignments.c.status == "pendiente", 0), (assignments.c.status == "atrasada", 1), else_=2),
        case((assignments.c.starts_at.is_(None), 1), else_=0),
        case((assignments.c.status == "pendiente", assignments.c.starts_at), else_=-assignments.c.starts_at),
        assignments.c.id.desc(),
    ).limit(250)).all()
    notices = db.execute(
        select(AcademicNotice.id, AcademicNotice.title, AcademicNotice.body, AcademicNotice.created_at,
               AcademicNotice.section_id, User.name.label("sender"))
        .join(User, User.id == AcademicNotice.sender_id)
        .where(AcademicNotice.recipient_id == user.id, AcademicNotice.section_id.in_(scope),
               AcademicNotice.source.in_(["profesor", "administrador"]))
        .order_by(AcademicNotice.created_at.desc(), AcademicNotice.id.desc()).limit(12)
    ).all()
    teachers = db.execute(
        select(User.id, User.name, TeachingAssignment.section_id)
        .join(TeachingAssignment, TeachingAssignment.user_id == User.id)
        .where(TeachingAssignment.section_id.in_(scope), User.active == true())
        .order_by(User.name, TeachingAssignment.section_id)
    ).all()
    return {"courses": courses, **{
        key: [dict(row._mapping) for row in result]
        for key, result in (("assignments", rows), ("counts", counts), ("notices", notices), ("teachers", teachers))
    }}


def mil22_course_view(db, identifier):
    course = db.get(MilCourse, identifier)
    if not course:
        return None
    return {"program_id": course.program_id, "call": course.call_name,
            "code": course.code, "deadline": course.deadline, "requirements": json.loads(course.requirements)}


@router.get("/mil22/me")
def my_mil22_enrollments(user: User = user_dep, db: Session = db_dep):
    if "estudiante" not in academic_user_roles(db, user.id):
        raise HTTPException(403, "Esta consulta requiere una cuenta de estudiante.")
    rows = db.execute(select(MilEnrollment, MilCourse, PilotSection, Program)
        .join(MilCourse, MilCourse.section_id == MilEnrollment.section_id)
        .join(PilotSection, PilotSection.id == MilCourse.section_id)
        .join(Program, Program.id == MilCourse.program_id)
        .where(MilEnrollment.user_id == user.id).order_by(PilotSection.subject)).all()
    return [{"course": section.subject, "program": program.name, "call": course.call_name,
             "deadline": course.deadline, "status": row.status, "progress": float(row.progress),
             "grade": float(row.grade)} for row, course, section, program in rows]


@router.get("/mil22/tutoring")
def mil22_tutoring(user: User = user_dep, db: Session = db_dep):
    roles = academic_user_roles(db, user.id)
    if "profesor" not in roles and "administrador" not in roles:
        raise HTTPException(403, "Esta consulta corresponde al equipo académico.")
    query = (select(MilEnrollment, User.name, PilotSection.subject)
        .join(User, User.id == MilEnrollment.user_id)
        .join(PilotSection, PilotSection.id == MilEnrollment.section_id)
        .join(PilotEnrollment, (PilotEnrollment.section_id == MilEnrollment.section_id)
             & (PilotEnrollment.user_id == MilEnrollment.user_id)))
    if "administrador" not in roles:
        query = query.join(MilTutor, (MilTutor.section_id == MilEnrollment.section_id)
                           & (MilTutor.student_id == MilEnrollment.user_id)).where(MilTutor.tutor_id == user.id)
    return [{"student": name, "course": course, "risk": row.risk, "status": row.status,
             "progress": float(row.progress),
             "open_alerts": row.open_alerts if "administrador" in roles else None,
             "latest_contact": row.latest_contact if "administrador" in roles else None}
            for row, name, course in db.execute(query.order_by(User.name).limit(300))]


@router.get("/sections")
def sections(user: User = user_dep, db: Session = db_dep):
    roles = academic_user_roles(db, user.id)
    query = select(PilotSection).where(PilotSection.id.in_(section_scope(roles, user.id))).order_by(
        PilotSection.subject, PilotSection.section
    )
    return [
        {**fields(section, "id", "subject", "section", "term"),
         "source_course": mil22_course_view(db, section.id),
         "cover": cover.approved_url if (cover := db.get(AcademicCover, section.id)) else None,
         "teacher_ids": list(db.scalars(select(TeachingAssignment.user_id).where(
             TeachingAssignment.section_id == section.id))) if "administrador" in roles else []}
        for section in db.scalars(query)
    ]


@router.post("/sections", status_code=201, dependencies=writes + [Depends(admin_only)])
def add_section(data: SectionInput, db: Session = db_dep):
    section = PilotSection(**data.model_dump(), tutor="Por asignar")
    db.add(section)
    save(db)
    return fields(section, "id", "subject", "section", "term")


@router.put("/sections/{section_id}", dependencies=writes + [Depends(admin_only)])
def edit_section(section_id: int, data: SectionInput, db: Session = db_dep):
    section = db.get(PilotSection, section_id)
    if not section or not academic_section_available(db, section_id):
        fail_missing()
    for key, value in data.model_dump().items():
        setattr(section, key, value)
    save(db)
    return fields(section, "id", "subject", "section", "term")


@router.put("/sections/{section_id}/members/{user_id}", dependencies=writes + [Depends(admin_only)])
def membership(section_id: int, user_id: int, request: Request, enabled: bool = True, db: Session = db_dep):
    if not db.get(PilotSection, section_id):
        fail_missing()
    user = target_user(db, user_id)
    roles = academic_user_roles(db, user_id)
    if not academic_section_available(db, section_id):
        raise HTTPException(409, "Gestiona este curso desde Admisiones, no desde los paralelos académicos.")
    source = request.app.state.admissions
    source_id = native_identifier(db, user_id) if source is not None else None
    if enabled and source_id is not None:
        role = role_from_source(source, source_id, user)
        if not user.active or role not in {"profesor", "estudiante"} or role not in roles:
            raise HTTPException(409, "La cuenta de admisiones no está activa para esta asignación.")
        # Placing a verified applicant in an academic group is an explicit administrator grant.
        if role == "estudiante" and not db.get(AcademicAccess, user.id):
            db.add(AcademicAccess(user_id=user.id, role="estudiante"))
    if "estudiante" in roles:
        if db.get(MilCourse, section_id):
            raise HTTPException(409, "Gestiona esta inscripción en la base de admisiones.")
        model = PilotEnrollment
    elif "profesor" in roles:
        model = TeachingAssignment
    else:
        raise HTTPException(422, "Asigna una cuenta de profesor o estudiante.")
    member = db.get(model, (section_id, user_id))
    if enabled and not user.active:
        raise HTTPException(409, "La cuenta está suspendida.")
    if enabled and member is None:
        db.add(model(section_id=section_id, user_id=user_id))
    elif not enabled and member is not None:
        db.delete(member)
    save(db)
    return {"enabled": enabled}


@router.get("/sections/{section_id}/members")
def roster(section_id: int, user: User = user_dep, db: Session = db_dep):
    course_access(db, user, section_id, True)
    result = []
    for model, role in ((TeachingAssignment, "profesor"), (PilotEnrollment, "estudiante")):
        query = select(User).join(model, model.user_id == User.id).where(model.section_id == section_id)
        result.extend({**fields(row, "id", "name", "active"), "role": role} for row in db.scalars(query))
    return result


@router.get("/sections/{section_id}/items")
def list_items(section_id: int, user: User = user_dep, db: Session = db_dep):
    course_access(db, user, section_id)
    q = select(AcademicItem).where(AcademicItem.section_id == section_id, AcademicItem.deleted != true()).order_by(AcademicItem.id)
    if not can_teach(db, user, section_id):
        q = q.where(published_item())
    file_ids = select(AcademicFile.item_id).where(AcademicFile.item_id == AcademicItem.id)
    query = q.outerjoin(MilActivity, MilActivity.item_id == AcademicItem.id).add_columns(
        case((file_ids.exists(), True), else_=False), MilActivity)
    return [{**fields(item, "id", "section_id", "author_id", "parent_id", "kind",
                      "title", "body", "starts_at", "published"), "has_file": has_file,
             "source_evaluation": source_evaluation(native)}
            for item, has_file, native in db.execute(query)]


@router.get("/sections/{section_id}/grade-summary")
def section_grade_summary(section_id: int, user: User = user_dep, db: Session = db_dep):
    course_access(db, user, section_id)
    staff = can_teach(db, user, section_id)
    items = select(AcademicItem.id).where(
        AcademicItem.section_id == section_id, AcademicItem.deleted != true(),
        AcademicItem.kind.in_(ASSESSMENTS),
    )
    if not staff:
        items = items.where(published_item())
        query = select(AcademicGrade.item_id, AcademicGrade.score).where(
            AcademicGrade.item_id.in_(items), AcademicGrade.user_id == user.id,
        )
        return [{"item_id": row.item_id, "score": row.score} for row in db.execute(query)]
    query = select(AcademicGrade.item_id, func.count().label("graded_count")).where(
        AcademicGrade.item_id.in_(items),
    ).group_by(AcademicGrade.item_id)
    return [dict(row._mapping) for row in db.execute(query)]


def apply_item(db, item, data):
    if data.parent_id:
        parent = db.get(AcademicItem, data.parent_id)
        if (not parent or parent.deleted or parent.id == item.id or parent.section_id != item.section_id or
                parent.kind != "tema" or parent.parent_id is not None or data.kind == "tema"):
            raise HTTPException(422, "Selecciona un tema principal del mismo curso.")
    if item.id and data.kind != item.kind:
        raise HTTPException(422, "La categoría de una actividad existente es fija.")
    for key, value in data.model_dump(exclude={"starts_at"}).items():
        setattr(item, key, value)
    item.starts_at = int(data.starts_at.timestamp()) if data.starts_at else None


def sync_reminder(db, item):
    existing = db.scalar(select(PilotActivity).where(PilotActivity.academic_item_id == item.id))
    active = item.kind in ASSESSMENTS and item.published and not item.deleted and item.starts_at is not None
    if item.parent_id:
        parent = db.get(AcademicItem, item.parent_id)
        active = active and parent is not None and parent.published and not parent.deleted
    if active:
        day = datetime.fromtimestamp(item.starts_at, timezone(timedelta(hours=-5))).date()
        if existing is None:
            existing = PilotActivity(section_id=item.section_id, academic_item_id=item.id)
            db.add(existing)
        existing.title, existing.due_on, existing.reminder_on = item.title, day, day - timedelta(days=1)
    if existing is not None:
        existing.enabled = active


@router.post("/sections/{section_id}/items", status_code=201, dependencies=writes)
def add_item(section_id: int, data: ItemInput, user: User = user_dep, db: Session = db_dep):
    course_access(db, user, section_id, True)
    item = AcademicItem(section_id=section_id, author_id=user.id)
    apply_item(db, item, data)
    db.add(item)
    db.flush()
    sync_reminder(db, item)
    save(db)
    return view_item(item, db)


@router.put("/items/{item_id}", dependencies=writes)
def edit_item(item_id: int, data: ItemInput, user: User = user_dep, db: Session = db_dep):
    item = get_item(db, user, item_id, True)
    apply_item(db, item, data)
    sync_reminder(db, item)
    if item.kind == "tema":
        for child in db.scalars(select(AcademicItem).where(AcademicItem.parent_id == item.id)):
            sync_reminder(db, child)
    save(db)
    return view_item(item, db)


@router.delete("/items/{item_id}", status_code=204, dependencies=writes)
def delete_item(item_id: int, user: User = user_dep, db: Session = db_dep):
    item = get_item(db, user, item_id, True)
    item.deleted = True
    item.published = False
    sync_reminder(db, item)
    for child in db.scalars(select(AcademicItem).where(AcademicItem.parent_id == item.id)):
        child.deleted = True
        child.published = False
        sync_reminder(db, child)
    save(db)
    return Response(status_code=204)


@router.get("/items/{item_id}/comments")
def comments(item_id: int, user: User = user_dep, db: Session = db_dep):
    item = get_item(db, user, item_id)
    query = select(AcademicComment).where(AcademicComment.item_id == item.id).order_by(AcademicComment.id)
    if not can_teach(db, user, item.section_id):
        query = query.where(AcademicComment.user_id == user.id)
    return [fields(row, "id", "user_id", "body", "created_at") for row in db.scalars(query)]


@router.post("/items/{item_id}/comments", status_code=201, dependencies=writes)
def comment(item_id: int, data: CommentInput, user: User = user_dep, db: Session = db_dep):
    item = get_item(db, user, item_id)
    if (item.kind != "tema" or "estudiante" not in academic_user_roles(db, user.id)
            or not enrolled(db, item.section_id, user.id)):
        raise HTTPException(403, "Solo un estudiante matriculado puede comentar su tema.")
    now = int(time())
    row = AcademicComment(item_id=item.id, user_id=user.id, body=data.body, created_at=now)
    db.add(row)
    for assigned in db.scalars(select(TeachingAssignment).where(TeachingAssignment.section_id == item.section_id)):
        db.add(AcademicNotice(section_id=item.section_id, sender_id=user.id, recipient_id=assigned.user_id,
                              source="estudiante", title=f"Comentario: {item.title}"[:160],
                              body=data.body, created_at=now))
    save(db)
    return fields(row, "id", "body", "created_at")


@router.get("/notification-channels")
def notification_channels():
    enabled = environ.get("ACADEMIC_EMAIL_ENABLED") == "true"
    return {"email": environ.get("ACADEMIC_EMAIL_MODE", "simulation") if enabled else None}


@router.get("/inbox")
def inbox(user: User = user_dep, db: Session = db_dep):
    query = select(AcademicNotice).order_by(AcademicNotice.created_at.desc(), AcademicNotice.id.desc())
    if not is_admin(db, user):
        query = query.where(AcademicNotice.recipient_id == user.id)
    return [fields(row, "id", "section_id", "sender_id", "recipient_id", "source", "title", "body", "created_at")
            for row in db.scalars(query.limit(250))]


@router.post("/sections/{section_id}/notices", status_code=201, dependencies=writes)
def announce(section_id: int, data: NoticeInput, user: User = user_dep, db: Session = db_dep):
    course_access(db, user, section_id, True)
    source = "administrador" if is_admin(db, user) else "profesor"
    query = select(PilotEnrollment.user_id).join(User, User.id == PilotEnrollment.user_id).where(
        PilotEnrollment.section_id == section_id, User.active == true())
    if data.student_id is not None:
        query = query.where(PilotEnrollment.user_id == data.student_id)
    recipients = set(db.scalars(query))
    if data.student_id is not None and not recipients:
        fail_missing()
    email_recipients = sorted(recipients)
    if data.email and environ.get("ACADEMIC_EMAIL_ENABLED") != "true":
        raise HTTPException(409, "El canal de correo académico está desactivado.")
    if source == "administrador" and data.student_id is None:
        recipients.update(db.scalars(select(TeachingAssignment.user_id)
            .join(User, User.id == TeachingAssignment.user_id)
            .where(TeachingAssignment.section_id == section_id, User.active == true())))
    for user_id in sorted(recipients):
        db.add(AcademicNotice(section_id=section_id, sender_id=user.id, recipient_id=user_id,
                              source=source, title=data.title, body=data.body, created_at=int(time())))
    result = {"recipients": len(recipients)}
    if data.email:
        from .academic_email import enqueue_for

        result["email_queued"] = enqueue_for(
            db, f"academic:{uuid4().hex}", section_id, data.title, data.body, email_recipients,
        )
    save(db)
    return result


def student_record(db, user, item_id, student_id, kinds):
    item = get_item(db, user, item_id, True)
    if item.kind not in kinds or not enrolled(db, item.section_id, student_id):
        fail_missing()
    return item


@router.put("/items/{item_id}/grades/{student_id}", dependencies=writes)
def grade(item_id: int, student_id: int, data: GradeInput, user: User = user_dep, db: Session = db_dep):
    student_record(db, user, item_id, student_id, {"tarea", "actividad", "examen", "evaluacion", "cuestionario"})
    db.merge(AcademicGrade(item_id=item_id, user_id=student_id, **data.model_dump()))
    save(db)
    return data


@router.get("/items/{item_id}/grades")
def grades(item_id: int, user: User = user_dep, db: Session = db_dep):
    item = get_item(db, user, item_id)
    query = select(AcademicGrade).where(AcademicGrade.item_id == item.id)
    if not can_teach(db, user, item.section_id):
        query = query.where(AcademicGrade.user_id == user.id)
    return [fields(row, "user_id", "score", "rubric", "feedback") for row in db.scalars(query)]


@router.put("/items/{item_id}/attendance/{student_id}", dependencies=writes)
def attendance(item_id: int, student_id: int, data: AttendanceInput, user: User = user_dep, db: Session = db_dep):
    student_record(db, user, item_id, student_id, {"clase"})
    db.merge(AcademicAttendance(item_id=item_id, user_id=student_id, status=data.status))
    save(db)
    return data


@router.get("/items/{item_id}/attendance")
def attendance_rows(item_id: int, user: User = user_dep, db: Session = db_dep):
    item = get_item(db, user, item_id)
    course_access(db, user, item.section_id, True)
    return [fields(row, "user_id", "status") for row in db.scalars(select(AcademicAttendance).where(
        AcademicAttendance.item_id == item.id))]


@router.get("/sections/{section_id}/cover")
def cover_state(section_id: int, user: User = user_dep, db: Session = db_dep):
    course_access(db, user, section_id, True)
    row = db.get(AcademicCover, section_id)
    return fields(row, "proposed_url", "approved_url") if row else {}


@router.put("/sections/{section_id}/cover", dependencies=writes)
def propose_cover(section_id: int, data: CoverInput, user: User = user_dep, db: Session = db_dep):
    course_access(db, user, section_id, True)
    url = str(data.url)
    if data.url.scheme != "https" or len(url) > 500:
        raise HTTPException(422, "Usa una URL HTTPS de hasta 500 caracteres.")
    row = db.get(AcademicCover, section_id) or AcademicCover(section_id=section_id)
    row.proposed_url = url
    db.add(row)
    save(db)
    return {"proposed_url": url}


@router.post("/sections/{section_id}/cover/approve", dependencies=writes + [Depends(admin_only)])
def approve_cover(section_id: int, db: Session = db_dep):
    if not academic_section_available(db, section_id):
        fail_missing()
    cover = db.get(AcademicCover, section_id)
    if not cover or not cover.proposed_url:
        fail_missing()
    cover.approved_url = cover.proposed_url
    cover.proposed_url = None
    save(db)
    return {"approved_url": cover.approved_url}


@router.get("/items/{item_id}/file")
def material(item_id: int, user: User = user_dep, db: Session = db_dep):
    get_item(db, user, item_id)
    attachment = db.get(AcademicFile, item_id)
    if not attachment:
        fail_missing()
    return Response(attachment.data, media_type=attachment.media_type, headers={
        "Content-Disposition": "attachment; filename*=UTF-8''" + quote(attachment.filename, safe=""),
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
    })


@router.put("/items/{item_id}/file", status_code=204, dependencies=writes)
async def upload(item_id: int, request: Request, filename: str, user: User = user_dep, db: Session = db_dep):
    item = get_item(db, user, item_id, True)
    media_type = request.headers.get("content-type", "")
    if (media_type not in FILE_TYPES or not 1 <= len(filename) <= 160
            or any(ord(char) < 32 or char in "/\\" for char in filename)):
        raise HTTPException(422, "Carga un PDF, PNG o JPEG con un nombre válido.")
    buffer = bytearray()
    async for chunk in request.stream():
        if len(buffer) + len(chunk) > MAX_FILE_SIZE:
            raise HTTPException(413, "El archivo supera 8 MB.")
        buffer.extend(chunk)
    if not buffer.startswith(FILE_TYPES[media_type]):
        raise HTTPException(422, "El contenido del archivo no coincide con el formato.")
    db.merge(AcademicFile(item_id=item.id, filename=filename, media_type=media_type, data=bytes(buffer)))
    save(db)
    return Response(status_code=204)


@router.get("/items/{item_id}/submissions")
def submissions(item_id: int, user: User = user_dep, db: Session = db_dep):
    item = get_item(db, user, item_id)
    query = select(AcademicSubmission).where(AcademicSubmission.item_id == item.id)
    if not can_teach(db, user, item.section_id):
        query = query.where(AcademicSubmission.user_id == user.id)
    output = []
    ids = set()
    staff = can_teach(db, user, item.section_id)
    for row in db.scalars(query):
        ids.add(row.user_id)
        names = db.scalar(select(PortalEvidenceFile.filename).where(
            PortalEvidenceFile.item_id == item.id, PortalEvidenceFile.user_id == row.user_id))
        output.append({**fields(row, "user_id", "body", "submitted_at"), "filename": names})
    source = select(MilEvidence).where(MilEvidence.item_id == item.id)
    if not staff:
        source = source.where(MilEvidence.user_id == user.id)
    for row in db.scalars(source):
        if row.user_id not in ids:
            output.append({"user_id": row.user_id, "source_status": row.status,
                           "source_grade": float(row.grade) if row.grade is not None else None})
    return output


@router.post("/items/{item_id}/submissions", status_code=201, dependencies=writes)
def submit_answer(item_id: int, data: CommentInput, user: User = user_dep, db: Session = db_dep):
    item = get_item(db, user, item_id)
    if (item.kind not in ASSESSMENTS or not item.published or "estudiante" not in academic_user_roles(db, user.id)
            or not enrolled(db, item.section_id, user.id)):
        fail_missing()
    if item.starts_at and time() > item.starts_at:
        raise HTTPException(409, "Ya pasó el plazo de entrega.")
    if (prior := db.get(MilEvidence, (item.id, user.id))) and prior.status != "RECHAZADA":
        raise HTTPException(409, "Ya existe una evidencia registrada en admisiones.")
    native = db.get(MilActivity, item.id)
    if native and native.requires_pdf:
        raise HTTPException(422, "Esta asignación requiere un PDF.")
    row = AcademicSubmission(item_id=item.id, user_id=user.id, body=data.body, submitted_at=int(time()))
    db.add(row)
    save(db)
    return fields(row, "user_id", "body", "submitted_at")

@router.post("/items/{item_id}/submissions/pdf", status_code=201, dependencies=writes)
async def submit_pdf(item_id: int, request: Request, filename: str, user: User = user_dep, db: Session = db_dep):
    item = get_item(db, user, item_id)
    native = db.get(MilActivity, item.id)
    if (not native or not native.requires_pdf or not item.published
            or "estudiante" not in academic_user_roles(db, user.id) or not enrolled(db, item.section_id, user.id)):
        fail_missing()
    if item.starts_at and time() > item.starts_at:
        raise HTTPException(409, "Ya pasó el plazo de entrega.")
    prior = db.get(MilEvidence, (item.id, user.id))
    if (prior and prior.status != "RECHAZADA") or db.get(AcademicSubmission, (item.id, user.id)):
        raise HTTPException(409, "La actividad ya tiene una entrega registrada.")
    if (request.headers.get("content-type") != "application/pdf" or not 5 <= len(filename) <= 160
            or not filename.lower().endswith(".pdf") or any(ord(ch) < 32 or ch in "/\\" for ch in filename)):
        raise HTTPException(422, "Selecciona un archivo PDF con un nombre válido.")
    buffer = bytearray()
    async for chunk in request.stream():
        if len(buffer) + len(chunk) > MAX_FILE_SIZE:
            raise HTTPException(413, "El archivo supera 8 MB.")
        buffer.extend(chunk)
    if not buffer.startswith(b"%PDF-"):
        raise HTTPException(422, "El archivo no tiene el formato PDF.")
    db.add(AcademicSubmission(item_id=item.id, user_id=user.id, body="", submitted_at=int(time())))
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "La actividad ya tiene una entrega registrada.") from None
    db.add(PortalEvidenceFile(item_id=item.id, user_id=user.id, filename=filename, data=bytes(buffer)))
    save(db)
    return {"filename": filename}


@router.get("/items/{item_id}/submissions/{student_id}/pdf")
def download_submission(item_id: int, student_id: int, user: User = user_dep, db: Session = db_dep):
    item = get_item(db, user, item_id)
    if student_id != user.id and not can_teach(db, user, item.section_id):
        fail_missing()
    document = db.get(PortalEvidenceFile, (item_id, student_id))
    if not document:
        fail_missing()
    return Response(document.data, media_type="application/pdf", headers={
        "Content-Disposition": "attachment; filename*=UTF-8''" + quote(document.filename, safe=""),
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
    })
