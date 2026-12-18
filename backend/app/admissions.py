"""Native admissions workflow for applicants and academic staff."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import re
from typing import Literal
from urllib.parse import quote
from secrets import token_urlsafe
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import func, select, true

from .admissions_classroom import AdmissionClassroom, router as classroom_router
from .admissions_core import NativeContext, native_actor, store_for
from .admissions_notices import activity_pending
from .admissions_signup import router as signup_router
from .security import current_user, db_session, password_hasher, require_origin
from .mil22_models import MilLink
from .whatsapp_models import PilotSection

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
    if kind == "documents":
        return row
    row.pop("REVISADO_POR", None)
    return row


def catalog(conn, t, staff=False, own_enrollments=None, programs=None):
    p, v, r, c, a = (t[name] for name in ("PROGRAMAS_MAESTRIA", "CONVOCATORIAS",
                                          "REQUISITOS_PROGRAMA", "CURSOS_PREPARATORIOS", "ACTIVIDADES_CURSO"))
    today = day_now()
    open_calls = select(v.c.ID_CONVOCATORIA).join(p, p.c.ID_PROGRAMA == v.c.ID_PROGRAMA).where(
        v.c.ESTADO == "ACTIVA", v.c.FECHA_INICIO <= today, v.c.FECHA_CIERRE >= today, p.c.ACTIVO == true())
    pq, vq, rq, cq, aq = map(select, (p, v, r, c, a))
    if programs is not None:
        calls = select(v.c.ID_CONVOCATORIA).where(v.c.ID_PROGRAMA.in_(programs))
        pq = pq.where(p.c.ID_PROGRAMA.in_(programs))
        vq = vq.where(v.c.ID_PROGRAMA.in_(programs))
        rq = rq.where(r.c.ID_CONVOCATORIA.in_(calls))
        cq = cq.where(c.c.ID_CONVOCATORIA.in_(calls))
        aq = aq.where(a.c.ID_CURSO.in_(select(c.c.ID_CURSO).where(c.c.ID_CONVOCATORIA.in_(calls))))
    if not staff:
        pq = pq.where(p.c.ACTIVO == true(), select(v.c.ID_PROGRAMA).where(
            v.c.ID_PROGRAMA == p.c.ID_PROGRAMA, v.c.ID_CONVOCATORIA.in_(open_calls)).exists())
        vq = vq.where(v.c.ID_CONVOCATORIA.in_(open_calls))
        rq = rq.where(r.c.ID_CONVOCATORIA.in_(open_calls))
        cq = cq.where(c.c.ID_CONVOCATORIA.in_(open_calls), c.c.ACTIVO == true(), c.c.FECHA_LIMITE >= today)
        aq = aq.where(a.c.ID_CURSO.in_(own_enrollments if own_enrollments is not None else []))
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


def enrollments(ctx, limit=MAX_ROWS, identifier=None):
    e, c, u = (ctx.tables[k] for k in ("INSCRIPCIONES_CURSO", "CURSOS_PREPARATORIOS", "USUARIOS"))
    calls, programs, followups, activities, evidence = (ctx.tables[k] for k in (
        "CONVOCATORIAS", "PROGRAMAS_MAESTRIA", "SEGUIMIENTOS_TUTOR", "ACTIVIDADES_CURSO", "EVIDENCIAS_ENTREGA",
    ))
    assignment = ctx.tables["ASIGNACIONES_TUTOR"]
    tutor = u.alias("tutor_activo")
    r = ctx.tables["ROLES"]
    active_tutor = (select(tutor.c.NOMBRES + " " + tutor.c.APELLIDOS)
        .select_from(assignment.join(tutor, tutor.c.ID_USUARIO == assignment.c.ID_TUTOR)
                     .join(r, r.c.ID_ROL == tutor.c.ID_ROL))
        .where(assignment.c.ID_INSCRIPCION == e.c.ID_INSCRIPCION, assignment.c.ACTIVO == true(),
               tutor.c.ACTIVO == true(), r.c.NOMBRE == "TUTOR")
        .correlate(e).order_by(assignment.c.ID_ASIGNACION.desc()).limit(1).scalar_subquery())
    contact = select(followups).where(followups.c.ID_INSCRIPCION == e.c.ID_INSCRIPCION).correlate(e)
    if ctx.role == "TUTOR":
        contact = contact.where(followups.c.ID_TUTOR == ctx.actor_id)
    latest = contact.order_by(followups.c.FECHA_CONTACTO.desc(), followups.c.HORA_CONTACTO.desc(),
                              followups.c.ID_SEGUIMIENTO.desc()).limit(1)
    received = select(func.max(evidence.c.FECHA_CARGA)).where(
        evidence.c.ID_INSCRIPCION == e.c.ID_INSCRIPCION).correlate(e).scalar_subquery()
    pending_deadline = select(func.min(activities.c.FECHA_LIMITE)).where(
        activities.c.ID_CURSO == c.c.ID_CURSO, activity_pending(ctx.tables, activities, e)
    ).correlate(e, c).scalar_subquery()
    pending_count = select(func.count()).select_from(activities).where(
        activities.c.ID_CURSO == c.c.ID_CURSO, activity_pending(ctx.tables, activities, e)
    ).correlate(e, c).scalar_subquery()
    q = (select(e, c.c.NOMBRE.label("NOMBRE_CURSO"),
                (u.c.NOMBRES + " " + u.c.APELLIDOS).label("NOMBRE_POSTULANTE"),
                programs.c.NOMBRE.label("NOMBRE_PROGRAMA"), active_tutor.label("NOMBRE_TUTOR"),
                c.c.FECHA_LIMITE.label("VENCIMIENTO_CURSO"), pending_deadline.label("PLAZO_PENDIENTE"),
                pending_count.label("ACTIVIDADES_PENDIENTES"),
                contact.with_only_columns(func.count(), maintain_column_froms=True).scalar_subquery().label("NUM_SEGUIMIENTOS"),
                latest.with_only_columns(followups.c.FECHA_CONTACTO).scalar_subquery().label("ULTIMO_CONTACTO"),
                latest.with_only_columns(followups.c.SIN_RESPUESTA).scalar_subquery().label("SIN_RESPUESTA"),
                received.label("ULTIMA_ENTREGA"))
         .select_from(e.join(c, c.c.ID_CURSO == e.c.ID_CURSO)
                      .join(calls, calls.c.ID_CONVOCATORIA == c.c.ID_CONVOCATORIA)
                      .join(programs, programs.c.ID_PROGRAMA == calls.c.ID_PROGRAMA)
                      .join(u, u.c.ID_USUARIO == e.c.ID_POSTULANTE))
         .where(ctx.enrollment_scope(e)))
    if identifier is not None:
        q = q.where(e.c.ID_INSCRIPCION == identifier)
    result = rows(ctx.conn, q, e.c.ID_INSCRIPCION, limit=limit)
    today = day_now()
    thresholds = {"RIESGO_INACTIVIDAD_DIAS": 7, "RIESGO_AVANCE_MINIMO": 50, "RIESGO_PLAZO_CERCANO_DIAS": 5}
    if ctx.role != "POSTULANTE":
        for key, default in thresholds.items():
            policy = ctx.row("PARAMETROS_SISTEMA", "CLAVE", key)
            value = policy["VALOR"].strip() if policy else ""
            thresholds[key] = int(value) if re.fullmatch(r"[0-9]{1,2}|100", value) else default
    for row in result:
        row["TIENE_TUTOR_ACTIVO"] = bool(row["NOMBRE_TUTOR"])
        deadline = row.pop("VENCIMIENTO_CURSO")
        row["DIAS_RESTANTES"] = (deadline - today).days
        pending = row.pop("PLAZO_PENDIENTE")
        row["DIAS_PROXIMA_ACTIVIDAD"] = (pending - today).days if pending is not None else None
        contacts = row.pop("ULTIMO_CONTACTO")
        received_at = row.pop("ULTIMA_ENTREGA")
        unanswered = row.pop("SIN_RESPUESTA")
        if ctx.role == "POSTULANTE":
            row.pop("NUM_SEGUIMIENTOS")
        elif row["ESTADO_PROCESO"] == "EN_CURSO":
            last = max(value for value in (row["FECHA_INSCRIPCION"].date(), contacts,
                       received_at.date() if received_at else None) if value is not None)
            conditions = {
                "Inactividad": (today - last).days >= thresholds["RIESGO_INACTIVIDAD_DIAS"],
                "Último contacto sin respuesta": unanswered,
                "Avance por debajo del mínimo": row["PORCENTAJE_AVANCE"] < thresholds["RIESGO_AVANCE_MINIMO"],
                "Actividad vencida": pending is not None and pending < today,
                "Actividades pendientes": row["ACTIVIDADES_PENDIENTES"] > 0,
                "Plazo próximo": 0 <= (min(pending, deadline) - today).days <= thresholds["RIESGO_PLAZO_CERCANO_DIAS"]
                if pending else 0 <= row["DIAS_RESTANTES"] <= thresholds["RIESGO_PLAZO_CERCANO_DIAS"],
            }
            reasons = [reason for reason, present in conditions.items() if present]
            high = any(conditions[key] for key in ("Inactividad", "Último contacto sin respuesta", "Actividad vencida"))
            row["RIESGO_CALCULADO"] = "ALTO" if high else (
                "MEDIO" if reasons else "BAJO")
            row["MOTIVOS_RIESGO"] = reasons
    return result


@router.get("/workspace")
def workspace(ctx: NativeContext = ctx_dep, portal_db=Depends(db_session)):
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
    programs = ctx.program_ids
    if programs is not None:
        q_docs = q_docs.where(d.c.ID_POSTULANTE.in_(ctx.visible_applicants()))
    docs = [attachment_view(row, "URL_ALMACENAMIENTO", "documents") for row in rows(conn, q_docs, d.c.ID_DOCUMENTO, reverse=True)] if staff or ctx.role == "POSTULANTE" else []
    ev, activity, u = (t[k] for k in ("EVIDENCIAS_ENTREGA", "ACTIVIDADES_CURSO", "USUARIOS"))
    reviewer = u.alias("reviewer")
    q_ev = (select(ev, activity.c.TITULO, (u.c.NOMBRES + " " + u.c.APELLIDOS).label("NOMBRE_POSTULANTE"),
                   (reviewer.c.NOMBRES + " " + reviewer.c.APELLIDOS).label("NOMBRE_REVISOR"))
            .select_from(ev.join(e, e.c.ID_INSCRIPCION == ev.c.ID_INSCRIPCION)
                .join(activity, (activity.c.ID_ACTIVIDAD == ev.c.ID_ACTIVIDAD) & (activity.c.ID_CURSO == e.c.ID_CURSO))
                .join(u, u.c.ID_USUARIO == e.c.ID_POSTULANTE)
                .outerjoin(reviewer, reviewer.c.ID_USUARIO == ev.c.REVISADO_POR))
            .where(ev.c.ID_INSCRIPCION.in_(scoped)))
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
    qf = followup_query(ctx)
    # Applicants see their current status and evidence, not staff case notes or private trace summaries.
    actor = u.alias("actor_historial")
    history = rows(conn, select(h, (actor.c.NOMBRES + " " + actor.c.APELLIDOS).label("NOMBRE_ACTOR"))
                   .outerjoin(actor, actor.c.ID_USUARIO == h.c.ID_ACTOR).where(h.c.ID_INSCRIPCION.in_(scoped)),
                   h.c.ID_EVENTO, reverse=True) if staff else []
    delivery = t["PORTAL_ENVIO"]
    smtp, simulation = delivery.alias("smtp"), delivery.alias("simulation")
    not_q = (select(n.c.ID_NOTIFICACION, n.c.ID_INSCRIPCION, n.c.TIPO_EVENTO, n.c.ASUNTO,
                    n.c.ESTADO_ENVIO, n.c.ENVIADO_EN, smtp.c.ESTADO.label("RESULTADO_SMTP"),
                    simulation.c.ESTADO.label("RESULTADO_SIMULACION"))
             .outerjoin(smtp, (smtp.c.ID_NOTIFICACION == n.c.ID_NOTIFICACION) & (smtp.c.MODO == "SMTP"))
             .outerjoin(simulation, (simulation.c.ID_NOTIFICACION == n.c.ID_NOTIFICACION) & (simulation.c.MODO == "SIMULACION")))
    if ctx.role == "POSTULANTE":
        not_q = not_q.where(n.c.ID_USUARIO == ctx.actor_id)
    if programs is not None:
        not_q = not_q.where(n.c.ID_INSCRIPCION.in_(scoped))
    t_roles = t["ROLES"]
    user_query = select(u.c.ID_USUARIO, u.c.NOMBRES, u.c.APELLIDOS, u.c.EMAIL, u.c.ACTIVO,
                        t_roles.c.NOMBRE.label("ROL")).join(t_roles, u.c.ID_ROL == t_roles.c.ID_ROL)
    tutors = rows(conn, user_query.where(t_roles.c.NOMBRE == "TUTOR", u.c.ACTIVO == true()), u.c.ID_USUARIO) if staff else []
    configuration, audit = t["PARAMETROS_SISTEMA"], t["BITACORA_AUDITORIA"]
    # Historical audit JSON and IP addresses may contain free text or personal data and are never returned.
    q_audit = select(audit.c.ID_AUDITORIA, audit.c.ID_USUARIO, audit.c.TABLA_AFECTADA,
                     audit.c.REGISTRO_ID, audit.c.ACCION, audit.c.CREADO_EN)
    classroom_sections = []
    if ctx.role == "ADMIN":
        classroom_sections = [dict(row) for row in portal_db.execute(
            select(PilotSection.id, PilotSection.subject, PilotSection.section, PilotSection.term)
            .order_by(PilotSection.subject, PilotSection.section, PilotSection.term).limit(MAX_ROWS)
        ).mappings()]
        links = dict(portal_db.execute(select(AdmissionClassroom.admission_id, AdmissionClassroom.section_id).where(
            AdmissionClassroom.admission_id.in_([row["ID_INSCRIPCION"] for row in es])
        )).all())
        for row in es:
            row["AULA_PARALELO_ID"] = links.get(row["ID_INSCRIPCION"])
    return {
        "role": ctx.role, "program_scope": programs, "catalog": catalog(conn, t, staff, assigned_active, programs),
        "profile": dict(profile) if profile else None, "documents": docs, "enrollments": es,
        "evidence": evidence, "tutors": [pick(row, "ID_USUARIO", "NOMBRES", "APELLIDOS", "ACTIVO") for row in tutors],
        "assignments": rows(conn, assignment_q, x.c.ID_ASIGNACION),
        "followups": rows(conn, qf, f.c.ID_SEGUIMIENTO, reverse=True) if ctx.role != "POSTULANTE" else [],
        "alerts": rows(conn, select(alert).where(alert.c.ID_INSCRIPCION.in_(scoped)), alert.c.ID_ALERTA, reverse=True) if ctx.role != "POSTULANTE" else [],
        "notices": rows(conn, not_q, n.c.ID_NOTIFICACION, reverse=True) if staff or ctx.role == "POSTULANTE" else [],
        "history": history,
        "configuration": rows(conn, select(configuration), configuration.c.ID_PARAMETRO) if ctx.role == "ADMIN" else [],
        "audit": rows(conn, q_audit, audit.c.ID_AUDITORIA, reverse=True) if ctx.role == "ADMIN" else [],
        "report_history": rows(conn, q_audit.where(audit.c.ACCION == "EXPORT", audit.c.ID_USUARIO == ctx.actor_id),
                               audit.c.ID_AUDITORIA, limit=25, reverse=True) if staff else [],
        "users": rows(conn, user_query, u.c.ID_USUARIO) if ctx.role == "ADMIN" else [],
        "classroom_sections": classroom_sections,
        "followup_details_enabled": "PORTAL_SEGUIMIENTO_DETALLE" in t,
        "indicators": dict(conn.execute(select(e.c.ESTADO_PROCESO, func.count()).where(
            ctx.enrollment_scope(e)).group_by(e.c.ESTADO_PROCESO)).all()),
    }


class Clean(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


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
    ctx.trace(identifier, "CAMBIO_ESTADO", "Inscripción registrada", ESTADO_RESULTANTE="EN_CURSO")
    ctx.log("INSCRIPCIONES_CURSO", identifier, "INSERT")
    ctx.queue(ctx.actor_id, identifier, "INSCRIPCION", "Inscripción registrada")
    return {"id": identifier}


async def receive_pdf(request, filename):
    if (request.headers.get("content-type", "").partition(";")[0] != "application/pdf"
            or not 5 <= len(filename) <= 160 or not filename.lower().endswith(".pdf")
            or any(ord(c) < 32 or c in "/\\\\" for c in filename)):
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
    ctx.queue(ctx.actor_id, None, "DOC_CARGADA", "Documento recibido")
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
    ctx.trace(enrollment_id, "ENTREGA", "Evidencia recibida", ESTADO_RESULTANTE="PENDIENTE")
    ctx.log("EVIDENCIAS_ENTREGA", identifier, "INSERT")
    ctx.queue(ctx.actor_id, enrollment_id, "EVIDENCIA_CARGADA", "Evidencia recibida")
    return {"id": identifier}


@router.get("/files/{group}/{identifier}")
def download(group: Literal["documents", "evidence"], identifier: int, ctx: NativeContext = ctx_dep):
    if group == "documents":
        ctx.require("POSTULANTE", *MANAGE)
        row = ctx.row("DOCUMENTOS_PERSONALES", "ID_DOCUMENTO", identifier)
        if not row or (ctx.role == "POSTULANTE" and row["ID_POSTULANTE"] != ctx.actor_id):
            lost()
        owner, pointer = row["ID_POSTULANTE"], row["URL_ALMACENAMIENTO"]
        ctx.require_applicant(owner)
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
    # Native DDL requires a credential placeholder. The portal has a separate login and never reads this hash.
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


from .admissions_manage import router as manage_router
from .admissions_reports import followup_query, router as reports_router
from .admissions_tracking import router as tracking_router
router.include_router(manage_router)
router.include_router(classroom_router)
router.include_router(reports_router)
router.include_router(tracking_router)
router.include_router(signup_router)
