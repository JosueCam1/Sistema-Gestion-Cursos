"""Native admissions workflow for applicants and academic staff."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import csv
from io import BytesIO, StringIO
import re
from typing import Literal
from urllib.parse import quote
from secrets import token_urlsafe
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table as PdfTable, TableStyle
from sqlalchemy import case, func, select, true
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .admissions_core import NativeContext, native_actor, store_for
from .admissions_manage import evaluate_enrollment_risk
from .mil22_models import MilLink
from .models import User, UserRole
from .security import current_user, db_session, password_hasher, require_origin

router = APIRouter(prefix="/admissions", tags=["Admisiones nativas"])
ctx_dep = Depends(native_actor, scope="function")
write = [Depends(require_origin)]
ECUADOR = timezone(timedelta(hours=-5))
MAX_PDF = 8 * 1024 * 1024
BLOB_PREFIX = "portal-attachment:"
MANAGE = ("ADMIN", "COORDINADOR")
DOC_TYPES = Literal["CEDULA", "TITULO", "CV", "CERTIFICADO"]
EVIDENCE_TYPES = Literal["CERTIFICADO_PDF", "PROYECTO"]
MAX_ROWS = 500


def day_now():
    return datetime.now(ECUADOR).date()


def lost():
    raise HTTPException(404, "Registro no disponible para tu cuenta.")


def rejected(message):
    raise HTTPException(409, message)


def rows(conn, query, key, limit=MAX_ROWS, reverse=False):
    return [dict(row) for row in conn.execute(
        query.order_by(key.desc() if reverse else key).limit(limit)
    ).mappings()]


def pick(row, *keys):
    return {k: row[k] for k in keys}


def attachment_view(row, field, kind):
    url = row.pop(field, None)
    row["HAS_FILE"] = bool(url and re.fullmatch(BLOB_PREFIX + r"[0-9a-f]{32}", url))
    return row


class Clean(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ApplicantRegisterInput(Clean):
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    password: SecretStr = Field(min_length=12, max_length=256)
    phone: str | None = Field(default=None, max_length=30)


@router.post("/register", status_code=201, dependencies=write)
def self_register(data: ApplicantRegisterInput, request: Request, db: Session = Depends(db_session)):
    """Autorregistro público con rol de POSTULANTE y encolado de correo de registro completado."""
    store = store_for(request)
    email = str(data.email).lower()
    if len(email) > 150:
        raise HTTPException(422, "El correo supera el límite permitido.")
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise HTTPException(409, "El correo electrónico ya está registrado.")

    raw_password = data.password.get_secret_value()
    hashed = password_hasher.hash(raw_password)
    full_name = f"{data.first_name} {data.last_name}".strip()

    with store.engine.begin() as conn:
        u_tbl = store.tables["USUARIOS"]
        r_tbl = store.tables["ROLES"]
        n_tbl = store.tables["NOTIFICACIONES_ENVIADAS"]
        b_tbl = store.tables["BITACORA_AUDITORIA"]

        if conn.scalar(select(u_tbl.c.ID_USUARIO).where(func.lower(u_tbl.c.EMAIL) == email)) is not None:
            raise HTTPException(409, "El correo ya existe en el sistema de admisiones.")
        role_row = conn.execute(select(r_tbl.c.ID_ROL).where(r_tbl.c.NOMBRE == "POSTULANTE")).one_or_none()
        if not role_row:
            raise HTTPException(409, "El rol POSTULANTE no está configurado en admisiones.")

        native_id = conn.execute(
            u_tbl.insert().values(
                ID_ROL=role_row.ID_ROL,
                NOMBRES=data.first_name,
                APELLIDOS=data.last_name,
                EMAIL=email,
                PASSWORD_HASH=hashed,
                TELEFONO=data.phone,
                ACTIVO=True,
            )
        ).inserted_primary_key[0]

        conn.execute(
            n_tbl.insert().values(
                ID_USUARIO=native_id,
                ID_INSCRIPCION=None,
                TIPO_EVENTO="REGISTRO",
                ASUNTO="Registro completado en Admisiones",
                CUERPO=(
                    f"Hola {full_name}, tu cuenta de postulante ha sido creada exitosamente. "
                    "Inicia sesión para completar tu perfil, subir documentos e inscribirte."
                ),
                ESTADO_ENVIO="PENDIENTE",
            )
        )
        conn.execute(
            b_tbl.insert().values(
                ID_USUARIO=native_id,
                TABLA_AFECTADA="USUARIOS",
                REGISTRO_ID=str(native_id),
                ACCION="INSERT",
                DETALLE_JSON='{"origen": "autorregistro", "rol": "POSTULANTE"}',
            )
        )

    portal_user = User(name=full_name, email=email, active=True, password_hash=hashed)
    db.add(portal_user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "El correo electrónico ya está registrado.") from None
    db.add(UserRole(user_id=portal_user.id, role="estudiante"))
    db.add(MilLink(entity="user", portal_id=portal_user.id, source_id=native_id))
    db.commit()
    return {"id": native_id, "portal_user_id": portal_user.id, "role": "POSTULANTE"}


def catalog(conn, t, staff=False, own_enrollments=None, program_filter=None):
    p, v, r, c, a = (t[name] for name in ("PROGRAMAS_MAESTRIA", "CONVOCATORIAS",
                                          "REQUISITOS_PROGRAMA", "CURSOS_PREPARATORIOS", "ACTIVIDADES_CURSO"))
    today = day_now()
    open_calls = select(v.c.ID_CONVOCATORIA).join(p, p.c.ID_PROGRAMA == v.c.ID_PROGRAMA).where(
        v.c.ESTADO == "ACTIVA", v.c.FECHA_INICIO <= today, v.c.FECHA_CIERRE >= today, p.c.ACTIVO == true())
    pq, vq, rq, cq, aq = map(select, (p, v, r, c, a))
    if not staff:
        pq = pq.where(p.c.ACTIVO == true(), select(v.c.ID_PROGRAMA).where(
            v.c.ID_PROGRAMA == p.c.ID_PROGRAMA, v.c.ID_CONVOCATORIA.in_(open_calls)).exists())
        vq = vq.where(v.c.ID_CONVOCATORIA.in_(open_calls))
        rq = rq.where(r.c.ID_CONVOCATORIA.in_(open_calls))
        cq = cq.where(c.c.ID_CONVOCATORIA.in_(open_calls), c.c.ACTIVO == true(), c.c.FECHA_LIMITE >= today)
        aq = aq.where(a.c.ID_CURSO.in_(own_enrollments if own_enrollments is not None else []))
    elif program_filter is not None:
        pq = pq.where(program_filter)
        allowed_programs = select(p.c.ID_PROGRAMA).where(program_filter)
        vq = vq.where(v.c.ID_PROGRAMA.in_(allowed_programs))
        allowed_calls = select(v.c.ID_CONVOCATORIA).where(v.c.ID_PROGRAMA.in_(allowed_programs))
        rq = rq.where(r.c.ID_CONVOCATORIA.in_(allowed_calls))
        cq = cq.where(c.c.ID_CONVOCATORIA.in_(allowed_calls))
        aq = aq.where(a.c.ID_CURSO.in_(select(c.c.ID_CURSO).where(c.c.ID_CONVOCATORIA.in_(allowed_calls))))
    return {
        "programs": rows(conn, pq, p.c.ID_PROGRAMA),
        "calls": rows(conn, vq, v.c.ID_CONVOCATORIA),
        "requirements": rows(conn, rq, r.c.ID_REQUISITO),
        "courses": rows(conn, cq, c.c.ID_CURSO),
        "activities": rows(conn, aq, a.c.ID_ACTIVIDAD),
    }


@router.get("/availability")
def availability(request: Request, user=Depends(current_user), db=Depends(db_session)):
    source = db.scalar(select(MilLink.source_id).where(MilLink.entity == "user", MilLink.portal_id == user.id))
    return {"enabled": request.app.state.admissions is not None and source is not None}


@router.get("/catalog")
def public_catalog(request: Request):
    store = store_for(request)
    with store.engine.connect() as conn:
        return catalog(conn, store.tables)


def enrollments(ctx, limit=MAX_ROWS):
    e, c, v, p, u = (
        ctx.tables[k] for k in (
            "INSCRIPCIONES_CURSO", "CURSOS_PREPARATORIOS", "CONVOCATORIAS", "PROGRAMAS_MAESTRIA", "USUARIOS"
        )
    )
    assignment = ctx.tables["ASIGNACIONES_TUTOR"]
    followups = ctx.tables["SEGUIMIENTOS_TUTOR"]
    tutor = u.alias("tutor_activo")
    r = ctx.tables["ROLES"]

    active_tutor = (
        select(assignment.c.ID_ASIGNACION)
        .select_from(
            assignment.join(tutor, tutor.c.ID_USUARIO == assignment.c.ID_TUTOR)
            .join(r, r.c.ID_ROL == tutor.c.ID_ROL)
        )
        .where(
            assignment.c.ID_INSCRIPCION == e.c.ID_INSCRIPCION,
            assignment.c.ACTIVO == true(),
            tutor.c.ACTIVO == true(),
            r.c.NOMBRE == "TUTOR",
        )
        .correlate(e)
        .exists()
    )

    tutor_name_subq = (
        select(tutor.c.NOMBRES + " " + tutor.c.APELLIDOS)
        .select_from(assignment.join(tutor, tutor.c.ID_USUARIO == assignment.c.ID_TUTOR))
        .where(
            assignment.c.ID_INSCRIPCION == e.c.ID_INSCRIPCION,
            assignment.c.ACTIVO == true(),
            tutor.c.ACTIVO == true(),
        )
        .correlate(e)
        .limit(1)
        .scalar_subquery()
    )

    followups_count_subq = (
        select(func.count(followups.c.ID_SEGUIMIENTO))
        .where(followups.c.ID_INSCRIPCION == e.c.ID_INSCRIPCION)
        .correlate(e)
        .scalar_subquery()
    )

    q = (
        select(
            e,
            c.c.NOMBRE.label("NOMBRE_CURSO"),
            c.c.FECHA_LIMITE.label("FECHA_LIMITE_CURSO"),
            v.c.NOMBRE.label("NOMBRE_CONVOCATORIA"),
            p.c.NOMBRE.label("NOMBRE_PROGRAMA"),
            (u.c.NOMBRES + " " + u.c.APELLIDOS).label("NOMBRE_POSTULANTE"),
            case((active_tutor, 1), else_=0).label("TIENE_TUTOR_ACTIVO"),
            tutor_name_subq.label("NOMBRE_TUTOR"),
            followups_count_subq.label("NUMERO_SEGUIMIENTOS"),
        )
        .select_from(
            e.join(c, c.c.ID_CURSO == e.c.ID_CURSO)
             .join(v, v.c.ID_CONVOCATORIA == c.c.ID_CONVOCATORIA)
             .join(p, p.c.ID_PROGRAMA == v.c.ID_PROGRAMA)
             .join(u, u.c.ID_USUARIO == e.c.ID_POSTULANTE)
        )
        .where(ctx.enrollment_scope(e))
    )
    today = day_now()
    result = rows(ctx.conn, q, e.c.ID_INSCRIPCION, limit=limit)
    for row in result:
        row["TIENE_TUTOR_ACTIVO"] = bool(row["TIENE_TUTOR_ACTIVO"])
        deadline = row.get("FECHA_LIMITE_CURSO")
        row["DIAS_RESTANTES"] = max(0, (deadline - today).days) if deadline else 0
    return result


@router.get("/dashboard")
def dashboard(ctx: NativeContext = ctx_dep):
    """Tablero de indicadores calculado desde los registros y con los permisos del usuario."""
    t, conn = ctx.tables, ctx.conn
    e, ev, f, al = (
        t[k] for k in ("INSCRIPCIONES_CURSO", "EVIDENCIAS_ENTREGA", "SEGUIMIENTOS_TUTOR", "ALERTAS_RIESGO")
    )
    scope = ctx.enrollment_scope(e)
    scoped_ids = select(e.c.ID_INSCRIPCION).where(scope)

    total_enrollments = conn.scalar(select(func.count()).select_from(e).where(scope)) or 0
    avg_progress = conn.scalar(select(func.avg(e.c.PORCENTAJE_AVANCE)).where(scope))
    avg_grade = conn.scalar(select(func.avg(e.c.CALIFICACION_ACTUAL)).where(scope))

    by_status = {
        row.ESTADO_PROCESO: row.total
        for row in conn.execute(
            select(e.c.ESTADO_PROCESO, func.count().label("total")).where(scope).group_by(e.c.ESTADO_PROCESO)
        )
    }
    by_risk = {
        row.NIVEL_RIESGO: row.total
        for row in conn.execute(
            select(e.c.NIVEL_RIESGO, func.count().label("total")).where(scope).group_by(e.c.NIVEL_RIESGO)
        )
    }
    pending_evidence = conn.scalar(
        select(func.count()).select_from(ev).where(
            ev.c.ID_INSCRIPCION.in_(scoped_ids),
            ev.c.ESTADO_REVISION == "PENDIENTE",
        )
    ) or 0
    total_followups = conn.scalar(
        select(func.count()).select_from(f).where(f.c.ID_INSCRIPCION.in_(scoped_ids))
    ) or 0
    open_alerts = conn.scalar(
        select(func.count()).select_from(al).where(
            al.c.ID_INSCRIPCION.in_(scoped_ids),
            al.c.RESUELTA == false(),
        )
    ) or 0

    return {
        "role": ctx.role,
        "total_enrollments": total_enrollments,
        "by_status": by_status,
        "by_risk": by_risk,
        "average_progress": round(float(avg_progress or 0), 2),
        "average_grade": round(float(avg_grade or 0), 2),
        "pending_evidence": pending_evidence,
        "total_followups": total_followups,
        "open_alerts": open_alerts,
    }


@router.get("/workspace")
def workspace(ctx: NativeContext = ctx_dep):
    t, conn = ctx.tables, ctx.conn
    es = enrollments(ctx)
    e = t["INSCRIPCIONES_CURSO"]
    scoped = select(e.c.ID_INSCRIPCION).where(ctx.enrollment_scope(e))
    assigned_active = select(e.c.ID_CURSO).where(ctx.enrollment_scope(e), e.c.ESTADO_PROCESO != "RETIRADO")
    staff = ctx.role in MANAGE
    profile = ctx.row("POSTULANTES_PERFIL", "ID_POSTULANTE", ctx.actor_id) if ctx.role == "POSTULANTE" else None
    d = t["DOCUMENTOS_PERSONALES"]
    doc_user = t["USUARIOS"]
    q_docs = select(d, (doc_user.c.NOMBRES + " " + doc_user.c.APELLIDOS).label("NOMBRE_POSTULANTE")).join(
        doc_user, doc_user.c.ID_USUARIO == d.c.ID_POSTULANTE)
    if ctx.role == "POSTULANTE":
        q_docs = q_docs.where(d.c.ID_POSTULANTE == ctx.actor_id)
    elif ctx.role == "COORDINADOR" and ctx.coordinator_program_ids is not None:
        q_docs = q_docs.where(d.c.ID_POSTULANTE.in_(select(e.c.ID_POSTULANTE).where(ctx.enrollment_scope(e))))
    docs = [attachment_view(row, "URL_ALMACENAMIENTO", "documents") for row in rows(conn, q_docs, d.c.ID_DOCUMENTO, reverse=True)] if staff or ctx.role == "POSTULANTE" else []

    ev, activity, u = (t[k] for k in ("EVIDENCIAS_ENTREGA", "ACTIVIDADES_CURSO", "USUARIOS"))
    reviewer = u.alias("revisor_evidencia")
    q_ev = (
        select(
            ev,
            activity.c.TITULO,
            (u.c.NOMBRES + " " + u.c.APELLIDOS).label("NOMBRE_POSTULANTE"),
            (reviewer.c.NOMBRES + " " + reviewer.c.APELLIDOS).label("NOMBRE_REVISOR"),
        )
        .select_from(
            ev.join(e, e.c.ID_INSCRIPCION == ev.c.ID_INSCRIPCION)
              .join(activity, (activity.c.ID_ACTIVIDAD == ev.c.ID_ACTIVIDAD) & (activity.c.ID_CURSO == e.c.ID_CURSO))
              .join(u, u.c.ID_USUARIO == e.c.ID_POSTULANTE)
              .outerjoin(reviewer, reviewer.c.ID_USUARIO == ev.c.REVISADO_POR)
        )
        .where(ev.c.ID_INSCRIPCION.in_(scoped))
    )
    evidence = [attachment_view(row, "URL_ARCHIVO", "evidence") for row in rows(conn, q_ev, ev.c.ID_EVIDENCIA, reverse=True)]

    x, f, h, alert, n = (t[k] for k in ("ASIGNACIONES_TUTOR", "SEGUIMIENTOS_TUTOR",
                             "HISTORIAL_TRAZABILIDAD", "ALERTAS_RIESGO", "NOTIFICACIONES_ENVIADAS"))
    assignment_role = t["ROLES"]
    assignment_q = (select(x, (u.c.NOMBRES + " " + u.c.APELLIDOS).label("NOMBRE_TUTOR"))
        .join(u, u.c.ID_USUARIO == x.c.ID_TUTOR).join(assignment_role, assignment_role.c.ID_ROL == u.c.ID_ROL)
        .where(x.c.ID_INSCRIPCION.in_(scoped), x.c.ACTIVO == true(), u.c.ACTIVO == true(),
               assignment_role.c.NOMBRE == "TUTOR"))
    if ctx.role == "TUTOR":
        assignment_q = assignment_q.where(x.c.ID_TUTOR == ctx.actor_id)

    tutor_f = u.alias("tutor_seguimiento")
    qf = (
        select(f, (tutor_f.c.NOMBRES + " " + tutor_f.c.APELLIDOS).label("NOMBRE_TUTOR"))
        .select_from(f.join(tutor_f, tutor_f.c.ID_USUARIO == f.c.ID_TUTOR))
        .where(f.c.ID_INSCRIPCION.in_(scoped))
    )
    if ctx.role == "TUTOR":
        qf = qf.where(f.c.ID_TUTOR == ctx.actor_id)

    actor_u = u.alias("actor_evento")
    qh = (
        select(h, (actor_u.c.NOMBRES + " " + actor_u.c.APELLIDOS).label("NOMBRE_ACTOR"))
        .select_from(h.outerjoin(actor_u, actor_u.c.ID_USUARIO == h.c.ID_ACTOR))
        .where(h.c.ID_INSCRIPCION.in_(scoped))
    )
    if ctx.role == "POSTULANTE":
        qh = qh.where(h.c.CATEGORIA_EVENTO != "ALERTA")
    history = rows(conn, qh, h.c.ID_EVENTO, reverse=True)

    not_q = select(n.c.ID_NOTIFICACION, n.c.ID_INSCRIPCION, n.c.TIPO_EVENTO, n.c.ASUNTO,
                   n.c.CUERPO, n.c.ESTADO_ENVIO, n.c.ENVIADO_EN)
    if ctx.role == "POSTULANTE":
        not_q = not_q.where(n.c.ID_USUARIO == ctx.actor_id)

    t_roles = t["ROLES"]
    user_query = select(u.c.ID_USUARIO, u.c.NOMBRES, u.c.APELLIDOS, u.c.EMAIL, u.c.ACTIVO,
                        t_roles.c.NOMBRE.label("ROL")).join(t_roles, u.c.ID_ROL == t_roles.c.ID_ROL)
    tutors = rows(conn, user_query.where(t_roles.c.NOMBRE == "TUTOR", u.c.ACTIVO == true()), u.c.ID_USUARIO) if staff else []
    configuration, audit = t["PARAMETROS_SISTEMA"], t["BITACORA_AUDITORIA"]
    q_audit = select(audit.c.ID_AUDITORIA, audit.c.ID_USUARIO, audit.c.TABLA_AFECTADA,
                     audit.c.REGISTRO_ID, audit.c.ACCION, audit.c.CREADO_EN)
    prog_filter = ctx.program_scope() if ctx.role == "COORDINADOR" else None
    return {
        "role": ctx.role, "catalog": catalog(conn, t, staff, assigned_active, prog_filter),
        "profile": dict(profile) if profile else None, "documents": docs, "enrollments": es,
        "evidence": evidence, "tutors": [pick(row, "ID_USUARIO", "NOMBRES", "APELLIDOS", "ACTIVO") for row in tutors],
        "assignments": rows(conn, assignment_q, x.c.ID_ASIGNACION),
        "followups": rows(conn, qf, f.c.ID_SEGUIMIENTO, reverse=True) if ctx.role != "POSTULANTE" else [],
        "alerts": rows(conn, select(alert).where(alert.c.ID_INSCRIPCION.in_(scoped)), alert.c.ID_ALERTA, reverse=True) if ctx.role != "POSTULANTE" else [],
        "notices": rows(conn, not_q, n.c.ID_NOTIFICACION, reverse=True) if staff or ctx.role == "POSTULANTE" else [],
        "history": history,
        "configuration": rows(conn, select(configuration), configuration.c.ID_PARAMETRO) if ctx.role == "ADMIN" else [],
        "audit": rows(conn, q_audit, audit.c.ID_AUDITORIA, reverse=True) if ctx.role == "ADMIN" else [],
        "users": rows(conn, user_query, u.c.ID_USUARIO) if ctx.role == "ADMIN" else [],
    }


class ProfileInput(Clean):
    identification: str = Field(min_length=3, max_length=30, pattern=r"^[A-Za-z0-9-]+$")
    birth_date: date | None = None
    city: str | None = Field(default=None, max_length=100)
    degree: str | None = Field(default=None, max_length=150)
    institution: str | None = Field(default=None, max_length=150)


class EnrollmentInput(Clean):
    course_id: int = Field(gt=0, le=2147483647)


@router.put("/me/profile", dependencies=write)
def save_profile(data: ProfileInput, ctx: NativeContext = ctx_dep):
    ctx.require("POSTULANTE")
    if data.birth_date is not None and data.birth_date >= day_now():
        raise HTTPException(422, "Revisa la fecha de nacimiento.")
    prior = ctx.row("POSTULANTES_PERFIL", "ID_POSTULANTE", ctx.actor_id)
    values = {"IDENTIFICACION": data.identification, "FECHA_NACIMIENTO": data.birth_date,
              "CIUDAD": data.city, "TITULO_GRADO": data.degree, "INSTITUCION_GRADO": data.institution,
              "ACTUALIZADO_EN": datetime.now(timezone.utc).replace(tzinfo=None)}
    if prior:
        ctx.update("POSTULANTES_PERFIL", "ID_POSTULANTE", ctx.actor_id, values)
    else:
        ctx.insert("POSTULANTES_PERFIL", {**values, "ID_POSTULANTE": ctx.actor_id})
    ctx.log("POSTULANTES_PERFIL", ctx.actor_id, "UPDATE" if prior else "INSERT")
    return {"ok": True}


@router.post("/me/enrollments", status_code=201, dependencies=write)
def enroll(data: EnrollmentInput, ctx: NativeContext = ctx_dep):
    ctx.require("POSTULANTE")
    if not ctx.row("POSTULANTES_PERFIL", "ID_POSTULANTE", ctx.actor_id):
        rejected("Completa tu perfil antes de inscribirte.")
    course = ctx.row("CURSOS_PREPARATORIOS", "ID_CURSO", data.course_id)
    if not course or not course["ACTIVO"]:
        lost()
    call = ctx.row("CONVOCATORIAS", "ID_CONVOCATORIA", course["ID_CONVOCATORIA"])
    program = ctx.row("PROGRAMAS_MAESTRIA", "ID_PROGRAMA", call["ID_PROGRAMA"]) if call else None
    if (not call or not program or not program["ACTIVO"] or call["ESTADO"] != "ACTIVA"
            or not call["FECHA_INICIO"] <= day_now() <= min(call["FECHA_CIERRE"], course["FECHA_LIMITE"])):
        rejected("La convocatoria no está abierta para inscripciones.")
    policy = ctx.row("PARAMETROS_SISTEMA", "CLAVE", "DOCUMENTOS_OBLIGATORIOS")
    if policy:
        required = {part.strip().upper() for part in policy["VALOR"].split(",") if part.strip()}
        if not required <= {"CEDULA", "TITULO", "CV", "CERTIFICADO"}:
            rejected("Coordinación debe corregir los requisitos de documentos.")
        docs = ctx.tables["DOCUMENTOS_PERSONALES"]
        approved = set(ctx.conn.scalars(select(docs.c.TIPO_DOCUMENTO).where(
            docs.c.ID_POSTULANTE == ctx.actor_id, docs.c.ESTADO_VALIDACION == "APROBADO")))
        if required - approved:
            rejected("Aún faltan documentos obligatorios aprobados.")
    identifier = ctx.insert("INSCRIPCIONES_CURSO", {
        "ID_CURSO": data.course_id, "ID_POSTULANTE": ctx.actor_id,
    })
    ctx.trace(identifier, "CAMBIO_ESTADO", f"Inscripción registrada en {course['NOMBRE']}", ESTADO_RESULTANTE="EN_CURSO")
    ctx.log("INSCRIPCIONES_CURSO", identifier, "INSERT")
    ctx.queue(
        ctx.actor_id, identifier, "INSCRIPCION",
        f"Inscripción registrada: {course['NOMBRE']}",
        body=f"Te has inscrito correctamente al curso preparatorio '{course['NOMBRE']}' del programa '{program['NOMBRE']}'.",
    )
    return {"id": identifier}


async def receive_pdf(request, filename):
    if (request.headers.get("content-type", "").partition(";")[0] != "application/pdf"
            or not 5 <= len(filename) <= 160 or not filename.lower().endswith(".pdf")
            or any(ord(c) < 32 or c in "/\\" for c in filename)):
        raise HTTPException(422, "Selecciona un PDF con un nombre válido.")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_PDF:
            raise HTTPException(413, "El PDF supera 8 MB.")
        data.extend(chunk)
    if not data.startswith(b"%PDF-"):
        raise HTTPException(422, "El archivo no tiene formato PDF.")
    return bytes(data)


def store_pdf(ctx, group, filename, data):
    key = uuid4().hex
    ctx.insert("PORTAL_ADJUNTOS", {"ID_ADJUNTO": key, "ID_USUARIO": ctx.actor_id,
               "TIPO": group, "NOMBRE_ARCHIVO": filename, "DATOS": data})
    return BLOB_PREFIX + key


@router.post("/me/documents", status_code=201, dependencies=write)
async def submit_document(request: Request, filename: str, kind: DOC_TYPES, ctx: NativeContext = ctx_dep):
    ctx.require("POSTULANTE")
    if not ctx.row("POSTULANTES_PERFIL", "ID_POSTULANTE", ctx.actor_id):
        rejected("Completa tu perfil antes de adjuntar documentos.")
    d = ctx.tables["DOCUMENTOS_PERSONALES"]
    existing = ctx.conn.scalar(select(d.c.ID_DOCUMENTO).where(d.c.ID_POSTULANTE == ctx.actor_id,
        d.c.TIPO_DOCUMENTO == kind, d.c.ESTADO_VALIDACION.in_(("PENDIENTE", "APROBADO"))).limit(1))
    if existing is not None:
        rejected("Ya hay un documento de ese tipo pendiente o aprobado.")
    url = store_pdf(ctx, "documents", filename, await receive_pdf(request, filename))
    identifier = ctx.insert("DOCUMENTOS_PERSONALES", {
        "ID_POSTULANTE": ctx.actor_id, "TIPO_DOCUMENTO": kind,
        "NOMBRE_ARCHIVO": filename, "URL_ALMACENAMIENTO": url,
    })
    ctx.log("DOCUMENTOS_PERSONALES", identifier, "INSERT")
    ctx.queue(
        ctx.actor_id, None, "DOC_CARGADA",
        f"Documento cargado: {kind}",
        body=f"Se recibió tu documento {kind} ({filename}) y quedó en estado PENDIENTE de validación.",
    )
    return {"id": identifier}


@router.post("/me/evidence", status_code=201, dependencies=write)
async def submit_evidence(request: Request, filename: str, kind: EVIDENCE_TYPES,
                          enrollment_id: int = Query(gt=0), activity_id: int = Query(gt=0),
                          ctx: NativeContext = ctx_dep):
    ctx.require("POSTULANTE")
    enrollment, activity = ctx.enrollment(enrollment_id), ctx.row("ACTIVIDADES_CURSO", "ID_ACTIVIDAD", activity_id)
    if not activity or activity["ID_CURSO"] != enrollment["ID_CURSO"]:
        lost()
    course = ctx.row("CURSOS_PREPARATORIOS", "ID_CURSO", enrollment["ID_CURSO"])
    if (enrollment["ESTADO_PROCESO"] != "EN_CURSO" or not course or not course["ACTIVO"]
            or day_now() > min(course["FECHA_LIMITE"], activity["FECHA_LIMITE"])):
        rejected("La actividad ya no admite entregas.")
    expected_kind = "PROYECTO" if activity["TIPO"] == "PROYECTO" else "CERTIFICADO_PDF"
    if kind != expected_kind:
        raise HTTPException(422, "El tipo de evidencia no corresponde a la actividad.")
    ev = ctx.tables["EVIDENCIAS_ENTREGA"]
    existing = ctx.conn.scalar(select(ev.c.ID_EVIDENCIA).where(ev.c.ID_INSCRIPCION == enrollment_id,
        ev.c.ID_ACTIVIDAD == activity_id, ev.c.ESTADO_REVISION.in_(("PENDIENTE", "APROBADA"))).limit(1))
    if existing is not None:
        rejected("Ya hay una evidencia pendiente o aprobada para esta actividad.")
    url = store_pdf(ctx, "evidence", filename, await receive_pdf(request, filename))
    identifier = ctx.insert("EVIDENCIAS_ENTREGA", {
        "ID_INSCRIPCION": enrollment_id, "ID_ACTIVIDAD": activity_id, "TIPO_ENTREGA": kind,
        "NOMBRE_ARCHIVO": filename, "URL_ARCHIVO": url,
    })
    ctx.trace(
        enrollment_id, "ENTREGA",
        f"Evidencia entregada para '{activity['TITULO']}' ({filename})",
        RESULTADO="PENDIENTE",
        ESTADO_RESULTANTE="PENDIENTE",
    )
    evaluate_enrollment_risk(ctx, enrollment_id)
    ctx.log("EVIDENCIAS_ENTREGA", identifier, "INSERT")
    ctx.queue(
        ctx.actor_id, enrollment_id, "EVIDENCIA_CARGADA",
        f"Evidencia recibida: {activity['TITULO']}",
        body=f"Se cargó el archivo '{filename}' para la actividad '{activity['TITULO']}'. Queda pendiente de revisión.",
    )
    return {"id": identifier}


@router.get("/files/{group}/{identifier}")
def download(group: Literal["documents", "evidence"], identifier: int, ctx: NativeContext = ctx_dep):
    if group == "documents":
        ctx.require("POSTULANTE", *MANAGE)
        row = ctx.row("DOCUMENTOS_PERSONALES", "ID_DOCUMENTO", identifier)
        if not row or (ctx.role == "POSTULANTE" and row["ID_POSTULANTE"] != ctx.actor_id):
            lost()
        owner, pointer = row["ID_POSTULANTE"], row["URL_ALMACENAMIENTO"]
    else:
        row = ctx.row("EVIDENCIAS_ENTREGA", "ID_EVIDENCIA", identifier)
        if not row:
            lost()
        parent = ctx.enrollment(row["ID_INSCRIPCION"])
        activity = ctx.row("ACTIVIDADES_CURSO", "ID_ACTIVIDAD", row["ID_ACTIVIDAD"])
        if not activity or activity["ID_CURSO"] != parent["ID_CURSO"]:
            lost()
        owner, pointer = parent["ID_POSTULANTE"], row["URL_ARCHIVO"]
    if not pointer or not re.fullmatch(BLOB_PREFIX + r"[0-9a-f]{32}", pointer):
        lost()
    blob = ctx.row("PORTAL_ADJUNTOS", "ID_ADJUNTO", pointer[len(BLOB_PREFIX):])
    if not blob or blob["ID_USUARIO"] != owner or blob["TIPO"] != group:
        lost()
    return Response(bytes(blob["DATOS"]), media_type="application/pdf", headers={
        "Content-Disposition": "attachment; filename*=UTF-8''" + quote(blob["NOMBRE_ARCHIVO"], safe=""),
        "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store",
    })


class UserState(Clean):
    active: bool


class NativeUserInput(Clean):
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    role: Literal["ADMIN", "COORDINADOR", "TUTOR", "POSTULANTE"]


@router.post("/manage/users", status_code=201, dependencies=write)
def create_native_user(data: NativeUserInput, ctx: NativeContext = ctx_dep):
    ctx.require("ADMIN")
    email = str(data.email).lower()
    if len(email) > 150:
        raise HTTPException(422, "El correo supera el límite del esquema de admisiones.")
    role = ctx.row("ROLES", "NOMBRE", data.role)
    if not role:
        raise HTTPException(409, "El rol no está provisionado en admisiones.")
    identifier = ctx.insert("USUARIOS", {
        "ID_ROL": role["ID_ROL"], "NOMBRES": data.first_name, "APELLIDOS": data.last_name,
        "EMAIL": email, "PASSWORD_HASH": password_hasher.hash(token_urlsafe(32)), "ACTIVO": True,
    })
    ctx.log("USUARIOS", identifier, "INSERT", {"role": data.role})
    return {"id": identifier, "portal_provisioning_required": True}


@router.put("/manage/users/{identifier}", dependencies=write)
def manage_user(identifier: int, data: UserState, ctx: NativeContext = ctx_dep):
    ctx.require("ADMIN")
    if identifier == ctx.actor_id and not data.active:
        rejected("No puedes suspender tu propia cuenta administrativa.")
    if not ctx.row("USUARIOS", "ID_USUARIO", identifier):
        lost()
    ctx.update("USUARIOS", "ID_USUARIO", identifier, {"ACTIVO": data.active})
    ctx.log("USUARIOS", identifier, "UPDATE", {"active": data.active})
    return {"ok": True}


def csv_safe(value):
    if isinstance(value, (int, Decimal)):
        return value
    text = str(value or "")
    return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) or text.startswith(("\r", "\t", "\n")) else text


@router.get("/export/enrollments")
def export(ctx: NativeContext = ctx_dep):
    """Matriz completa con programa, fecha de inscripción, días restantes, tutor y número de seguimientos."""
    ctx.require(*MANAGE)
    report = StringIO()
    writer = csv.writer(report)
    headers = [
        "ID_INSCRIPCION", "PROGRAMA", "NOMBRE_POSTULANTE", "NOMBRE_CURSO",
        "FECHA_INSCRIPCION", "DIAS_RESTANTES", "TUTOR", "NUMERO_SEGUIMIENTOS",
        "ESTADO_PROCESO", "PORCENTAJE_AVANCE", "CALIFICACION_ACTUAL", "NIVEL_RIESGO",
    ]
    writer.writerow(headers)
    data = enrollments(ctx, limit=10001)
    if len(data) > 10000:
        raise HTTPException(413, "El reporte supera 10.000 filas.")
    for row in data:
        fecha_insc = row.get("FECHA_INSCRIPCION")
        fecha_str = fecha_insc.strftime("%Y-%m-%d %H:%M") if isinstance(fecha_insc, datetime) else str(fecha_insc or "")
        writer.writerow([
            csv_safe(row.get("ID_INSCRIPCION")),
            csv_safe(row.get("NOMBRE_PROGRAMA")),
            csv_safe(row.get("NOMBRE_POSTULANTE")),
            csv_safe(row.get("NOMBRE_CURSO")),
            csv_safe(fecha_str),
            csv_safe(row.get("DIAS_RESTANTES")),
            csv_safe(row.get("NOMBRE_TUTOR") or "Sin asignar"),
            csv_safe(row.get("NUMERO_SEGUIMIENTOS") or 0),
            csv_safe(row.get("ESTADO_PROCESO")),
            csv_safe(row.get("PORCENTAJE_AVANCE")),
            csv_safe(row.get("CALIFICACION_ACTUAL")),
            csv_safe(row.get("NIVEL_RIESGO")),
        ])
    ctx.log("INSCRIPCIONES_CURSO", "reporte_matriz", "EXPORT", {"rows": len(data)})
    return Response("\ufeff" + report.getvalue(), media_type="text/csv", headers={
        "Content-Disposition": 'attachment; filename="matriz_inscripciones.csv"', "Cache-Control": "private, no-store",
    })


@router.get("/export/followups")
def export_followups(ctx: NativeContext = ctx_dep):
    """Exporta el detalle de cada seguimiento con número, fecha, responsable, medio, acción,
    resultado, respuesta, próxima acción y estado final.
    """
    ctx.require(*MANAGE, "TUTOR")
    t, conn = ctx.tables, ctx.conn
    f, e, u = t["SEGUIMIENTOS_TUTOR"], t["INSCRIPCIONES_CURSO"], t["USUARIOS"]
    tutor = u.alias("tutor_rep")
    postulante = u.alias("postulante_rep")

    q = (
        select(
            f,
            (tutor.c.NOMBRES + " " + tutor.c.APELLIDOS).label("RESPONSABLE"),
            (postulante.c.NOMBRES + " " + postulante.c.APELLIDOS).label("POSTULANTE"),
        )
        .select_from(
            f.join(e, e.c.ID_INSCRIPCION == f.c.ID_INSCRIPCION)
             .join(tutor, tutor.c.ID_USUARIO == f.c.ID_TUTOR)
             .join(postulante, postulante.c.ID_USUARIO == e.c.ID_POSTULANTE)
        )
        .where(ctx.enrollment_scope(e))
    )
    if ctx.role == "TUTOR":
        q = q.where(f.c.ID_TUTOR == ctx.actor_id)

    data = rows(conn, q, f.c.ID_SEGUIMIENTO, limit=10001)
    if len(data) > 10000:
        raise HTTPException(413, "El reporte supera 10.000 filas.")

    report = StringIO()
    writer = csv.writer(report)
    headers = [
        "NUMERO", "FECHA", "POSTULANTE", "RESPONSABLE", "MEDIO",
        "ACCION", "RESULTADO", "RESPUESTA", "PROXIMA_ACCION", "ESTADO_FINAL",
    ]
    writer.writerow(headers)
    for row in data:
        accion_parts = [p for p in (row.get("COMPROMISOS"), row.get("OBSERVACIONES"), row.get("RECOMENDACIONES")) if p]
        accion_texto = " | ".join(accion_parts)
        writer.writerow([
            csv_safe(row.get("ID_SEGUIMIENTO")),
            csv_safe(row.get("FECHA_CONTACTO")),
            csv_safe(row.get("POSTULANTE")),
            csv_safe(row.get("RESPONSABLE")),
            csv_safe(row.get("TIPO_CONTACTO")),
            csv_safe(accion_texto),
            csv_safe(row.get("RESULTADO_CONTACTO")),
            csv_safe(row.get("RESPUESTA_POSTULANTE") or ("SIN RESPUESTA" if row.get("SIN_RESPUESTA") else "")),
            csv_safe(row.get("PROXIMA_ACCION")),
            csv_safe(row.get("ESTADO_CASO")),
        ])
    ctx.log("SEGUIMIENTOS_TUTOR", "reporte_seguimientos", "EXPORT", {"rows": len(data)})
    return Response("\ufeff" + report.getvalue(), media_type="text/csv", headers={
        "Content-Disposition": 'attachment; filename="detalle_seguimientos.csv"', "Cache-Control": "private, no-store",
    })


@router.get("/export/enrollments/{id}/pdf")
def export_individual_pdf(id: int, ctx: NativeContext = ctx_dep):
    """Genera el PDF individual con datos personales, programa, cursos, actividades, evidencias,
    seguimientos, observaciones, estado y cumplimiento.
    """
    enrollment = ctx.enrollment(id)
    t, conn = ctx.tables, ctx.conn
    u, pf, c, v, p, a, ev, f = (
        t[k] for k in (
            "USUARIOS", "POSTULANTES_PERFIL", "CURSOS_PREPARATORIOS", "CONVOCATORIAS",
            "PROGRAMAS_MAESTRIA", "ACTIVIDADES_CURSO", "EVIDENCIAS_ENTREGA", "SEGUIMIENTOS_TUTOR"
        )
    )
    applicant = ctx.row("USUARIOS", "ID_USUARIO", enrollment["ID_POSTULANTE"])
    profile = ctx.row("POSTULANTES_PERFIL", "ID_POSTULANTE", enrollment["ID_POSTULANTE"]) or {}
    course = ctx.row("CURSOS_PREPARATORIOS", "ID_CURSO", enrollment["ID_CURSO"])
    call = ctx.row("CONVOCATORIAS", "ID_CONVOCATORIA", course["ID_CONVOCATORIA"])
    program = ctx.row("PROGRAMAS_MAESTRIA", "ID_PROGRAMA", call["ID_PROGRAMA"])

    activities = rows(conn, select(a).where(a.c.ID_CURSO == course["ID_CURSO"]), a.c.ID_ACTIVIDAD)
    reviewer = u.alias("rev_pdf")
    evidences = rows(
        conn,
        select(ev, (reviewer.c.NOMBRES + " " + reviewer.c.APELLIDOS).label("REVISOR"))
        .select_from(ev.outerjoin(reviewer, reviewer.c.ID_USUARIO == ev.c.REVISADO_POR))
        .where(ev.c.ID_INSCRIPCION == id),
        ev.c.ID_EVIDENCIA,
        reverse=True,
    )
    ev_by_act = {}
    for item in evidences:
        ev_by_act.setdefault(item["ID_ACTIVIDAD"], item)

    tutor_u = u.alias("tut_pdf")
    followups = rows(
        conn,
        select(f, (tutor_u.c.NOMBRES + " " + tutor_u.c.APELLIDOS).label("TUTOR_NOMBRE"))
        .select_from(f.join(tutor_u, tutor_u.c.ID_USUARIO == f.c.ID_TUTOR))
        .where(f.c.ID_INSCRIPCION == id),
        f.c.ID_SEGUIMIENTO,
    )

    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=32, leftMargin=32, topMargin=32, bottomMargin=32)
    styles = getSampleStyleSheet()
    story = []

    story.append(Paragraph(f"Reporte Individual de Admisión — Inscripción #{id}", styles["Title"]))
    story.append(Spacer(1, 8))

    story.append(Paragraph("1. Datos Personales y Programa", styles["Heading2"]))
    personal_data = [
        ["Postulante:", f"{applicant['NOMBRES']} {applicant['APELLIDOS']}", "Identificación:", str(profile.get("IDENTIFICACION") or "-")],
        ["Correo:", applicant["EMAIL"], "Teléfono:", str(applicant.get("TELEFONO") or "-")],
        ["Ciudad:", str(profile.get("CIUDAD") or "-"), "Título Grado:", str(profile.get("TITULO_GRADO") or "-")],
        ["Programa:", program["NOMBRE"], "Convocatoria:", call["NOMBRE"]],
        ["Curso:", f"{course['CODIGO']} - {course['NOMBRE']}", "Fecha Límite:", str(course["FECHA_LIMITE"])],
        ["Estado Proceso:", enrollment["ESTADO_PROCESO"], "Nivel Riesgo:", enrollment["NIVEL_RIESGO"]],
        ["Cumplimiento / Avance:", f"{enrollment['PORCENTAJE_AVANCE']}%", "Calificación Actual:", f"{enrollment['CALIFICACION_ACTUAL']} / 100"],
    ]
    t_pers = PdfTable(personal_data, colWidths=[115, 165, 110, 140])
    t_pers.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F1F5F9")),
        ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#F1F5F9")),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story.append(t_pers)
    story.append(Spacer(1, 12))

    story.append(Paragraph("2. Actividades, Evidencias y Observaciones", styles["Heading2"]))
    act_rows = [["Actividad", "Pond.", "Límite", "Estado Evidencia", "Nota", "Revisor", "Observaciones"]]
    for act in activities:
        ev_item = ev_by_act.get(act["ID_ACTIVIDAD"])
        act_rows.append([
            Paragraph(act["TITULO"], styles["Normal"]),
            f"{act['PONDERACION']}%",
            str(act["FECHA_LIMITE"]),
            ev_item["ESTADO_REVISION"] if ev_item else "SIN ENTREGA",
            str(ev_item["CALIFICACION"]) if ev_item and ev_item["CALIFICACION"] is not None else "-",
            str(ev_item.get("REVISOR") or "-") if ev_item else "-",
            Paragraph(str(ev_item.get("OBSERVACIONES") or "-") if ev_item else "-", styles["Normal"]),
        ])
    t_act = PdfTable(act_rows, colWidths=[115, 42, 60, 72, 38, 78, 125])
    t_act.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E293B")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story.append(t_act)
    story.append(Spacer(1, 12))

    story.append(Paragraph("3. Historial de Seguimientos del Tutor", styles["Heading2"]))
    seg_rows = [["#", "Fecha", "Responsable", "Medio", "Acción / Compromisos", "Resultado", "Estado"]]
    if followups:
        for seg in followups:
            accion = " / ".join(x for x in (seg.get("COMPROMISOS"), seg.get("OBSERVACIONES")) if x) or "-"
            seg_rows.append([
                str(seg["ID_SEGUIMIENTO"]),
                str(seg["FECHA_CONTACTO"]),
                seg["TUTOR_NOMBRE"],
                seg["TIPO_CONTACTO"],
                Paragraph(accion, styles["Normal"]),
                Paragraph(str(seg["RESULTADO_CONTACTO"]), styles["Normal"]),
                seg["ESTADO_CASO"],
            ])
    else:
        seg_rows.append(["-", "-", "-", "-", "Sin seguimientos registrados.", "-", "-"])
    t_seg = PdfTable(seg_rows, colWidths=[28, 58, 85, 65, 130, 104, 60])
    t_seg.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E293B")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story.append(t_seg)

    doc.build(story)
    ctx.log("INSCRIPCIONES_CURSO", id, "EXPORT", {"formato": "PDF"})
    return Response(buffer.getvalue(), media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="ficha_postulante_{id}.pdf"',
        "Cache-Control": "private, no-store",
    })


from .admissions_manage import router as manage_router
router.include_router(manage_router)
