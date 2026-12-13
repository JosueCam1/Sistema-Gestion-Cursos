"""Staff mutations against the canonical admissions schema."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Annotated, Literal

from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import false, func, select, true, update
from sqlalchemy.orm import Session

from .academic_access import AcademicAccess
from .admissions_core import native_actor
from .mil22_models import MilLink
from .security import db_session, require_origin

router = APIRouter(dependencies=[Depends(require_origin)])
staff = ("ADMIN", "COORDINADOR")
biz_zone = timezone(timedelta(hours=-5))


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


ShortNote = Annotated[str, Field(max_length=2000)]


class DocumentReview(Input):
    status: Literal["APROBADO", "RECHAZADO"]
    notes: ShortNote | None = None


class EvidenceReview(Input):
    status: Literal["APROBADA", "RECHAZADA"]
    grade: Annotated[Decimal, Field(ge=0, le=100, max_digits=5, decimal_places=2)] | None = None
    notes: ShortNote | None = None


class TutorAssignment(Input):
    tutor_id: Annotated[int, Field(gt=0)]


class Followup(Input):
    channel: Literal["LLAMADA", "CORREO", "WHATSAPP", "VIDEOCONFERENCIA", "PRESENCIAL"]
    result: Annotated[str, Field(min_length=1, max_length=160)]
    commitments: ShortNote | None = None
    recommendations: ShortNote | None = None
    notes: ShortNote | None = None
    evidence_id: Annotated[int, Field(gt=0)] | None = None
    next_action: Annotated[str, Field(max_length=255)] | None = None
    response: ShortNote | None = None
    status: Literal["ABIERTO", "EN_SEGUIMIENTO", "RESUELTO", "CRITICO"] = "ABIERTO"


class EnrollmentStatus(Input):
    status: Literal["EN_CURSO", "APROBADO", "REPROBADO", "RETIRADO"]


class RiskAlert(Input):
    risk: Literal["BAJO", "MEDIO", "ALTO"]
    reason: Annotated[str, Field(min_length=1, max_length=255)]
    days_remaining: Annotated[int, Field(ge=0, le=36500)] | None = None


def found(row):
    if row is None:
        raise HTTPException(404, "Registro no disponible.")
    return row


def enrollment_live(row):
    if row["ESTADO_PROCESO"] != "EN_CURSO":
        raise HTTPException(409, "La inscripción ya no está en curso.")


def _param_int(ctx, key: str, default: int) -> int:
    row = ctx.row("PARAMETROS_SISTEMA", "CLAVE", key)
    if row and str(row["VALOR"]).strip().isdigit():
        return int(str(row["VALOR"]).strip())
    return default


def calculate_days_remaining(ctx, enrollment) -> tuple[int, int | None]:
    """Devuelve (dias_restantes_curso, dias_restantes_proxima_actividad_pendiente)."""
    today = datetime.now(biz_zone).date()
    course = ctx.row("CURSOS_PREPARATORIOS", "ID_CURSO", enrollment["ID_CURSO"])
    course_days = (course["FECHA_LIMITE"] - today).days if course else 0

    activities = ctx.tables["ACTIVIDADES_CURSO"]
    evidence = ctx.tables["EVIDENCIAS_ENTREGA"]
    approved_subq = select(evidence.c.ID_ACTIVIDAD).where(
        evidence.c.ID_INSCRIPCION == enrollment["ID_INSCRIPCION"],
        evidence.c.ESTADO_REVISION == "APROBADA",
    )
    next_due = ctx.conn.execute(
        select(func.min(activities.c.FECHA_LIMITE)).where(
            activities.c.ID_CURSO == enrollment["ID_CURSO"],
            activities.c.FECHA_LIMITE >= today,
            ~activities.c.ID_ACTIVIDAD.in_(approved_subq),
        )
    ).scalar_one_or_none()
    next_act_days = (next_due - today).days if next_due is not None else None
    return course_days, next_act_days


def evaluate_enrollment_risk(ctx, enrollment_id: int) -> dict:
    """Evalúa y parametriza el riesgo según:
    1) Inactividad (RIESGO_INACTIVIDAD_ALTO_DIAS / MEDIO_DIAS)
    2) Falta de respuesta (RIESGO_SIN_RESPUESTA_ALTO)
    3) Avance bajo (RIESGO_AVANCE_ALTO_PCT / RIESGO_AVANCE_MEDIO_PCT)
    4) Entregas vencidas sin aprobar
    5) Proximidad de plazos (RIESGO_PROXIMIDAD_ALTO_DIAS / MEDIO_DIAS)
    """
    enrollment = ctx.row("INSCRIPCIONES_CURSO", "ID_INSCRIPCION", enrollment_id)
    if not enrollment or enrollment["ESTADO_PROCESO"] != "EN_CURSO":
        return {"risk": enrollment["NIVEL_RIESGO"] if enrollment else "BAJO", "reasons": [], "days_remaining": 0}

    today = datetime.now(biz_zone).date()
    inact_high = _param_int(ctx, "RIESGO_INACTIVIDAD_ALTO_DIAS", 10)
    inact_med = _param_int(ctx, "RIESGO_INACTIVIDAD_MEDIO_DIAS", 5)
    no_resp_high = _param_int(ctx, "RIESGO_SIN_RESPUESTA_ALTO", 2)
    prox_high = _param_int(ctx, "RIESGO_PROXIMIDAD_ALTO_DIAS", 3)
    prox_med = _param_int(ctx, "RIESGO_PROXIMIDAD_MEDIO_DIAS", 7)
    min_prog_high = _param_int(ctx, "RIESGO_AVANCE_ALTO_PCT", 50)
    min_prog_med = _param_int(ctx, "RIESGO_AVANCE_MEDIO_PCT", 75)

    course_days, next_act_days = calculate_days_remaining(ctx, enrollment)
    effective_days = next_act_days if next_act_days is not None else course_days
    progress = Decimal(str(enrollment["PORCENTAJE_AVANCE"] or 0))

    activities = ctx.tables["ACTIVIDADES_CURSO"]
    evidence = ctx.tables["EVIDENCIAS_ENTREGA"]
    followups = ctx.tables["SEGUIMIENTOS_TUTOR"]

    approved_ids = select(evidence.c.ID_ACTIVIDAD).where(
        evidence.c.ID_INSCRIPCION == enrollment_id,
        evidence.c.ESTADO_REVISION == "APROBADA",
    )
    overdue_count = ctx.conn.execute(
        select(func.count()).select_from(activities).where(
            activities.c.ID_CURSO == enrollment["ID_CURSO"],
            activities.c.FECHA_LIMITE < today,
            ~activities.c.ID_ACTIVIDAD.in_(approved_ids),
        )
    ).scalar_one()

    last_upload = ctx.conn.execute(
        select(func.max(evidence.c.FECHA_CARGA)).where(evidence.c.ID_INSCRIPCION == enrollment_id)
    ).scalar_one_or_none()
    ref_dt = last_upload or enrollment["FECHA_INSCRIPCION"]
    ref_date = ref_dt.date() if isinstance(ref_dt, datetime) else ref_dt
    inactive_days = max(0, (today - ref_date).days)

    no_response_count = ctx.conn.execute(
        select(func.count()).select_from(followups).where(
            followups.c.ID_INSCRIPCION == enrollment_id,
            followups.c.SIN_RESPUESTA == true(),
            followups.c.ESTADO_CASO != "RESUELTO",
        )
    ).scalar_one()

    high_reasons: list[str] = []
    med_reasons: list[str] = []

    if overdue_count > 0:
        high_reasons.append(f"Tiene {overdue_count} actividad(es) vencida(s) sin aprobar.")
    if no_response_count >= no_resp_high:
        high_reasons.append(f"Acumula {no_response_count} seguimientos sin respuesta.")
    elif no_response_count >= 1:
        med_reasons.append("Registra seguimiento sin respuesta del postulante.")

    if inactive_days >= inact_high:
        high_reasons.append(f"Inactividad de {inactive_days} días sin entregas.")
    elif inactive_days >= inact_med:
        med_reasons.append(f"Inactividad de {inactive_days} días sin entregas.")

    if effective_days <= prox_high and progress < Decimal(str(min_prog_high)):
        high_reasons.append(f"Plazo próximo ({max(0, effective_days)} días) con avance bajo ({progress}%).")
    elif effective_days <= prox_med and progress < Decimal(str(min_prog_med)):
        med_reasons.append(f"Plazo próximo ({max(0, effective_days)} días) con avance de {progress}%.")

    if progress < Decimal(str(min_prog_high)) and course_days <= prox_med:
        high_reasons.append(f"Avance insuficiente ({progress}%) frente al cierre del curso.")
    elif progress < Decimal(str(min_prog_med)) and course_days <= (prox_med * 2):
        med_reasons.append(f"Avance moderado/bajo ({progress}%).")

    if high_reasons:
        level = "ALTO"
        reasons = high_reasons + med_reasons
    elif med_reasons:
        level = "MEDIO"
        reasons = med_reasons
    else:
        level = "BAJO"
        reasons = []

    if enrollment["NIVEL_RIESGO"] != level:
        ctx.update("INSCRIPCIONES_CURSO", "ID_INSCRIPCION", enrollment_id, {"NIVEL_RIESGO": level})

    alerts_tbl = ctx.tables["ALERTAS_RIESGO"]
    for reason in reasons[:3]:
        exists = ctx.conn.execute(
            select(alerts_tbl.c.ID_ALERTA).where(
                alerts_tbl.c.ID_INSCRIPCION == enrollment_id,
                alerts_tbl.c.RESUELTA == false(),
                alerts_tbl.c.NIVEL_RIESGO == level,
                alerts_tbl.c.MOTIVO == reason[:255],
            ).limit(1)
        ).scalar_one_or_none()
        if exists is None:
            ctx.insert("ALERTAS_RIESGO", {
                "ID_INSCRIPCION": enrollment_id,
                "NIVEL_RIESGO": level,
                "MOTIVO": reason[:255],
                "DIAS_RESTANTES": max(0, effective_days),
            })

    return {"risk": level, "reasons": reasons, "days_remaining": max(0, effective_days)}


def recompute_progress(ctx, enrollment):
    """Recalcula calificación ponderada y porcentaje de avance ponderado."""
    enrollment_live(enrollment)
    activities = ctx.tables["ACTIVIDADES_CURSO"]
    evidence = ctx.tables["EVIDENCIAS_ENTREGA"]
    weights = {identifier: Decimal(str(weight)) for identifier, weight in ctx.conn.execute(
        select(activities.c.ID_ACTIVIDAD, activities.c.PONDERACION).where(
            activities.c.ID_CURSO == enrollment["ID_CURSO"]
        )
    )}
    if not weights:
        return None
    approvals = ctx.conn.execute(select(evidence.c.ID_ACTIVIDAD, evidence.c.CALIFICACION).where(
        evidence.c.ID_INSCRIPCION == enrollment["ID_INSCRIPCION"],
        evidence.c.ID_ACTIVIDAD.in_(select(activities.c.ID_ACTIVIDAD).where(
            activities.c.ID_CURSO == enrollment["ID_CURSO"]
        )),
        evidence.c.ESTADO_REVISION == "APROBADA",
        evidence.c.CALIFICACION.is_not(None),
    ).order_by(evidence.c.FECHA_CARGA.desc(), evidence.c.ID_EVIDENCIA.desc()))
    latest_scores = {}
    for identifier, grade in approvals:
        latest_scores.setdefault(identifier, Decimal(str(grade)))
    if any(not 0 <= score <= 100 for score in latest_scores.values()):
        raise HTTPException(409, "Una nota aprobada no está entre 0 y 100.")
    total_weight = sum(weights.values(), Decimal("0"))
    if total_weight <= 0:
        raise HTTPException(409, "Las ponderaciones del curso no permiten calcular la nota.")
    weighted = sum((latest_scores.get(identifier, Decimal("0")) * weight
                    for identifier, weight in weights.items()), Decimal("0")) / total_weight
    approved_weight = sum((weight for identifier, weight in weights.items() if identifier in latest_scores), Decimal("0"))
    ratio = (approved_weight * Decimal("100")) / total_weight
    rounding = Decimal("0.01")
    result = {
        "CALIFICACION_ACTUAL": weighted.quantize(rounding, rounding=ROUND_HALF_UP),
        "PORCENTAJE_AVANCE": ratio.quantize(rounding, rounding=ROUND_HALF_UP),
    }
    if any(Decimal(str(enrollment[key])) != value for key, value in result.items()):
        ctx.update("INSCRIPCIONES_CURSO", "ID_INSCRIPCION", enrollment["ID_INSCRIPCION"], result)
    return result


@router.put("/review/documents/{id}")
def review_document(id: int, data: DocumentReview, ctx=Depends(native_actor, scope="function")):
    ctx.require(*staff)
    row = found(ctx.row("DOCUMENTOS_PERSONALES", "ID_DOCUMENTO", id))
    if row["ESTADO_VALIDACION"] == data.status:
        return {"id": id, "status": data.status}
    if row["ESTADO_VALIDACION"] != "PENDIENTE":
        raise HTTPException(409, "El documento ya fue revisado.")
    ctx.update("DOCUMENTOS_PERSONALES", "ID_DOCUMENTO", id,
               {"ESTADO_VALIDACION": data.status, "OBSERVACIONES": data.notes})
    body = f"Tu documento {row['TIPO_DOCUMENTO']} ({row['NOMBRE_ARCHIVO']}) fue marcado como {data.status}."
    if data.notes:
        body += f" Observaciones: {data.notes}"
    ctx.queue(row["ID_POSTULANTE"], None, "DOC_VALIDADO", f"Documento {data.status.lower()}", body=body)
    ctx.log("DOCUMENTOS_PERSONALES", id, "UPDATE", {"estado": data.status})
    return {"id": id, "status": data.status}


@router.put("/review/evidence/{id}")
def review_evidence(id: int, data: EvidenceReview, ctx=Depends(native_actor, scope="function")):
    ctx.require(*staff, "TUTOR")
    row = found(ctx.row("EVIDENCIAS_ENTREGA", "ID_EVIDENCIA", id))
    enrollment = ctx.enrollment(row["ID_INSCRIPCION"])
    activity = found(ctx.row("ACTIVIDADES_CURSO", "ID_ACTIVIDAD", row["ID_ACTIVIDAD"]))
    if activity["ID_CURSO"] != enrollment["ID_CURSO"]:
        raise HTTPException(409, "La evidencia no corresponde al curso de la inscripción.")
    enrollment_live(enrollment)
    if data.status == "RECHAZADA" and data.grade is not None:
        raise HTTPException(422, "No se asigna una nota a una evidencia rechazada.")
    if row["ESTADO_REVISION"] == data.status and row["CALIFICACION"] == data.grade:
        return {"id": id, "status": data.status}
    add_missing_grade = (row["ESTADO_REVISION"] == data.status == "APROBADA"
                         and row["CALIFICACION"] is None and data.grade is not None)
    if row["ESTADO_REVISION"] != "PENDIENTE" and not add_missing_grade:
        raise HTTPException(409, "La evidencia ya fue revisada.")
    ctx.update("EVIDENCIAS_ENTREGA", "ID_EVIDENCIA", id, {
        "ESTADO_REVISION": data.status, "CALIFICACION": data.grade, "OBSERVACIONES": data.notes,
        "REVISADO_POR": ctx.actor_id, "REVISADO_EN": datetime.now(timezone.utc).replace(tzinfo=None),
    })
    recompute_progress(ctx, enrollment)
    evaluate_enrollment_risk(ctx, enrollment["ID_INSCRIPCION"])
    event = "Calificación de evidencia registrada" if add_missing_grade else f"Revisión de evidencia ({activity['TITULO']})"
    ctx.trace(
        row["ID_INSCRIPCION"], "ENTREGA", event,
        RESULTADO=f"{data.status}" + (f" · Nota: {data.grade}" if data.grade is not None else ""),
        ESTADO_RESULTANTE=data.status,
    )
    notice_body = f"La evidencia de la actividad '{activity['TITULO']}' fue {data.status}."
    if data.grade is not None:
        notice_body += f" Calificación: {data.grade}/100."
    if data.notes:
        notice_body += f" Observaciones: {data.notes}"
    ctx.queue(
        enrollment["ID_POSTULANTE"], row["ID_INSCRIPCION"],
        "EVIDENCIA_CALIFICADA" if add_missing_grade else f"EVIDENCIA_{data.status}",
        f"Evidencia {data.status.lower()}: {activity['TITULO']}",
        body=notice_body,
    )
    ctx.log("EVIDENCIAS_ENTREGA", id, "UPDATE", {"estado": data.status, "nota": str(data.grade)})
    return {"id": id, "status": data.status}


@router.post("/enrollments/{id}/tutors")
def assign_tutor(id: int, data: TutorAssignment, ctx=Depends(native_actor, scope="function")):
    ctx.require(*staff)
    enrollment_live(ctx.enrollment(id))
    user = found(ctx.row("USUARIOS", "ID_USUARIO", data.tutor_id))
    role = found(ctx.row("ROLES", "ID_ROL", user["ID_ROL"]))
    if not user["ACTIVO"] or role["NOMBRE"] != "TUTOR":
        raise HTTPException(422, "Selecciona un tutor activo.")
    table = ctx.tables["ASIGNACIONES_TUTOR"]
    active = (table.c.ID_INSCRIPCION == id) & (table.c.ACTIVO == true())
    already = ctx.conn.execute(select(table.c.ID_ASIGNACION).where(
        active, table.c.ID_TUTOR == data.tutor_id
    ).order_by(table.c.ID_ASIGNACION)).scalars().first()
    other = active
    if already is not None:
        other = other & (table.c.ID_ASIGNACION != already)
    superseded = ctx.conn.execute(update(table).where(other).values(ACTIVO=False)).rowcount
    if already is not None and superseded == 0:
        return {"id": already, "tutor_id": data.tutor_id}
    assignment = already if already is not None else ctx.insert("ASIGNACIONES_TUTOR", {
        "ID_INSCRIPCION": id, "ID_TUTOR": data.tutor_id, "ACTIVO": True,
    })
    ctx.trace(id, "CAMBIO_ESTADO", f"Tutor asignado: {user['NOMBRES']} {user['APELLIDOS']}")
    ctx.log("ASIGNACIONES_TUTOR", assignment, "UPDATE" if already is not None else "INSERT")
    return {"id": assignment, "tutor_id": data.tutor_id}


@router.post("/enrollments/{id}/followups", status_code=201)
def follow_up(id: int, data: Followup, ctx=Depends(native_actor, scope="function")):
    ctx.require("TUTOR")
    enrollment_live(ctx.enrollment(id))
    if data.evidence_id is not None:
        ev_row = found(ctx.row("EVIDENCIAS_ENTREGA", "ID_EVIDENCIA", data.evidence_id))
        if ev_row["ID_INSCRIPCION"] != id:
            raise HTTPException(409, "La evidencia asociada no pertenece a esta inscripción.")
    now = datetime.now(biz_zone)
    followup = ctx.insert("SEGUIMIENTOS_TUTOR", {
        "ID_INSCRIPCION": id,
        "ID_TUTOR": ctx.actor_id,
        "ID_EVIDENCIA_ASOCIADA": data.evidence_id,
        "FECHA_CONTACTO": now.date(),
        "HORA_CONTACTO": now.time().replace(microsecond=0),
        "TIPO_CONTACTO": data.channel,
        "RESULTADO_CONTACTO": data.result,
        "COMPROMISOS": data.commitments,
        "OBSERVACIONES": data.notes,
        "RECOMENDACIONES": data.recommendations,
        "PROXIMA_ACCION": data.next_action,
        "RESPUESTA_POSTULANTE": data.response,
        "SIN_RESPUESTA": not bool(data.response),
        "ESTADO_CASO": data.status,
    })
    action_summary = data.commitments or data.notes or "Contacto de tutor registrado"
    ctx.trace(
        id, "CONTACTO_TUTOR", action_summary,
        MEDIO_UTILIZADO=data.channel,
        RESULTADO=data.result,
        RESPUESTA_POSTULANTE=data.response,
        PROXIMA_ACCION=data.next_action,
        ESTADO_RESULTANTE=data.status,
    )
    evaluate_enrollment_risk(ctx, id)
    ctx.log("SEGUIMIENTOS_TUTOR", followup, "INSERT")
    return {"id": followup}


def _sync_classroom_grant(db: Session, native_user_id: int, enable: bool):
    """Habilita o revoca el paso de Admisiones al aula virtual cuando corresponde."""
    portal_id = db.scalar(select(MilLink.portal_id).where(
        MilLink.entity == "user", MilLink.source_id == native_user_id
    ))
    if portal_id is None:
        return False
    grant = db.get(AcademicAccess, portal_id)
    if enable and grant is None:
        db.add(AcademicAccess(user_id=portal_id, role="estudiante"))
        db.commit()
        return True
    if not enable and grant is not None and grant.role == "estudiante":
        db.delete(grant)
        db.commit()
        return True
    return False


@router.put("/enrollments/{id}/status")
def enrollment_status(id: int, data: EnrollmentStatus, ctx=Depends(native_actor, scope="function"), db: Session = Depends(db_session)):
    ctx.require(*staff)
    row = ctx.enrollment(id)
    previous = row["ESTADO_PROCESO"]
    if previous == data.status:
        return {"id": id, "status": data.status}
    if previous != "EN_CURSO":
        raise HTTPException(409, "Solo se puede cambiar el estado de una inscripción en curso.")
    course = found(ctx.row("CURSOS_PREPARATORIOS", "ID_CURSO", row["ID_CURSO"]))
    if data.status == "APROBADO":
        call = found(ctx.row("CONVOCATORIAS", "ID_CONVOCATORIA", course["ID_CONVOCATORIA"]))
        scores = recompute_progress(ctx, row)
        if not scores:
            raise HTTPException(409, "El curso no tiene actividades para evaluar la aprobación.")
        if (scores["CALIFICACION_ACTUAL"] < Decimal(str(call["NOTA_MINIMA_APROBACION"]))
                or scores["PORCENTAJE_AVANCE"] < Decimal(str(call["PORCENTAJE_MINIMO_AVANCE"]))):
            raise HTTPException(409, "La inscripción no cumple la nota mínima y el avance de la convocatoria.")

    ctx.update("INSCRIPCIONES_CURSO", "ID_INSCRIPCION", id, {"ESTADO_PROCESO": data.status})
    classroom_granted = False
    if data.status == "APROBADO":
        classroom_granted = _sync_classroom_grant(db, row["ID_POSTULANTE"], True)

    ctx.trace(id, "CAMBIO_ESTADO", f"Estado de inscripción actualizado a {data.status}", ESTADO_RESULTANTE=data.status)
    body = f"Tu inscripción en el curso '{course['NOMBRE']}' cambió de estado a {data.status}."
    if classroom_granted:
        body += " Se ha habilitado tu acceso al aula virtual."
    ctx.queue(row["ID_POSTULANTE"], id, "CAMBIO_ESTADO", f"Inscripción {data.status.lower()}", body=body)
    ctx.log("INSCRIPCIONES_CURSO", id, "UPDATE", {"estado": data.status, "aula_habilitada": classroom_granted})
    return {"id": id, "status": data.status, "classroom_enabled": classroom_granted}


@router.post("/enrollments/{id}/evaluate-risk")
def run_risk_evaluation(id: int, ctx=Depends(native_actor, scope="function")):
    ctx.require(*staff, "TUTOR")
    enrollment_live(ctx.enrollment(id))
    result = evaluate_enrollment_risk(ctx, id)
    ctx.log("INSCRIPCIONES_CURSO", id, "UPDATE", {"riesgo_calculado": result["risk"]})
    return result


@router.post("/enrollments/{id}/alerts")
def create_alert(id: int, data: RiskAlert, ctx=Depends(native_actor, scope="function")):
    ctx.require(*staff)
    enrollment_live(ctx.enrollment(id))
    table = ctx.tables["ALERTAS_RIESGO"]
    duplicate = ctx.conn.execute(select(table.c.ID_ALERTA).where(
        table.c.ID_INSCRIPCION == id, table.c.RESUELTA == false(), table.c.NIVEL_RIESGO == data.risk,
        table.c.MOTIVO == data.reason,
    ).order_by(table.c.ID_ALERTA)).scalars().first()
    if duplicate is not None:
        return {"id": duplicate}
    alert = ctx.insert("ALERTAS_RIESGO", {"ID_INSCRIPCION": id, "NIVEL_RIESGO": data.risk,
                       "MOTIVO": data.reason, "DIAS_RESTANTES": data.days_remaining})
    ctx.update("INSCRIPCIONES_CURSO", "ID_INSCRIPCION", id, {"NIVEL_RIESGO": data.risk})
    ctx.trace(id, "ALERTA", "Alerta de riesgo creada", ESTADO_RESULTANTE=data.risk)
    ctx.log("ALERTAS_RIESGO", alert, "INSERT")
    return {"id": alert}


@router.put("/alerts/{id}/resolve")
def resolve_alert(id: int, ctx=Depends(native_actor, scope="function")):
    ctx.require(*staff)
    row = found(ctx.row("ALERTAS_RIESGO", "ID_ALERTA", id))
    ctx.enrollment(row["ID_INSCRIPCION"])
    if not row["RESUELTA"]:
        ctx.update("ALERTAS_RIESGO", "ID_ALERTA", id, {"RESUELTA": True})
        ctx.trace(row["ID_INSCRIPCION"], "ALERTA", "Alerta de riesgo resuelta")
        ctx.log("ALERTAS_RIESGO", id, "UPDATE", {"resuelta": True})
    return {"id": id, "resolved": True}


Code = Annotated[str, Field(min_length=1, max_length=30)]
Name120 = Annotated[str, Field(min_length=1, max_length=120)]
Text255 = Annotated[str, Field(min_length=1, max_length=255)]
ForeignId = Annotated[int, Field(gt=0)]
Percent = Annotated[Decimal, Field(ge=0, le=100, max_digits=5, decimal_places=2)]
PositivePercent = Annotated[Decimal, Field(gt=0, le=100, max_digits=5, decimal_places=2)]
CatalogEntity = Literal["programs", "calls", "requirements", "courses", "activities", "configuration"]


class Program(Input):
    CODIGO: Code
    NOMBRE: Annotated[str, Field(min_length=1, max_length=180)]
    FACULTAD: Annotated[str, Field(max_length=120)] | None = None
    ACTIVO: bool = True


class Call(Input):
    ID_PROGRAMA: ForeignId
    NOMBRE: Name120
    FECHA_INICIO: date
    FECHA_CIERRE: date
    NOTA_MINIMA_APROBACION: Percent = Decimal("70")
    PORCENTAJE_MINIMO_AVANCE: Percent = Decimal("100")
    ESTADO: Literal["BORRADOR", "ACTIVA", "CERRADA"] = "BORRADOR"


class Requirement(Input):
    ID_CONVOCATORIA: ForeignId
    DESCRIPCION: Text255
    OBLIGATORIO: bool = True


class Course(Input):
    ID_CONVOCATORIA: ForeignId
    CODIGO: Code
    NOMBRE: Annotated[str, Field(min_length=1, max_length=160)]
    DESCRIPCION: ShortNote | None = None
    FECHA_LIMITE: date
    ACTIVO: bool = True


class Activity(Input):
    ID_CURSO: ForeignId
    TIPO: Literal["ACTIVIDAD", "PROYECTO"]
    TITULO: Annotated[str, Field(min_length=1, max_length=160)]
    DESCRIPCION: ShortNote | None = None
    PONDERACION: PositivePercent
    FECHA_LIMITE: date
    REQUIERE_PDF: bool = True


class Parameter(Input):
    CLAVE: Annotated[str, Field(min_length=1, max_length=80)]
    VALOR: Name120
    DESCRIPCION: Text255 | None = None


CATALOG = {
    "programs": ("PROGRAMAS_MAESTRIA", "ID_PROGRAMA", Program, None),
    "calls": ("CONVOCATORIAS", "ID_CONVOCATORIA", Call, ("PROGRAMAS_MAESTRIA", "ID_PROGRAMA")),
    "requirements": ("REQUISITOS_PROGRAMA", "ID_REQUISITO", Requirement, ("CONVOCATORIAS", "ID_CONVOCATORIA")),
    "courses": ("CURSOS_PREPARATORIOS", "ID_CURSO", Course, ("CONVOCATORIAS", "ID_CONVOCATORIA")),
    "activities": ("ACTIVIDADES_CURSO", "ID_ACTIVIDAD", Activity, ("CURSOS_PREPARATORIOS", "ID_CURSO")),
    "configuration": ("PARAMETROS_SISTEMA", "ID_PARAMETRO", Parameter, None),
}


def _check_coordinator_program(ctx, entity: str, checked: dict, identifier: int | None):
    if ctx.role != "COORDINADOR" or ctx.coordinator_program_ids is None:
        return
    program_id = None
    if entity == "programs":
        program_id = identifier
    elif entity == "calls":
        program_id = checked["ID_PROGRAMA"]
    elif entity in {"requirements", "courses"}:
        call = found(ctx.row("CONVOCATORIAS", "ID_CONVOCATORIA", checked["ID_CONVOCATORIA"]))
        program_id = call["ID_PROGRAMA"]
    elif entity == "activities":
        course = found(ctx.row("CURSOS_PREPARATORIOS", "ID_CURSO", checked["ID_CURSO"]))
        call = found(ctx.row("CONVOCATORIAS", "ID_CONVOCATORIA", course["ID_CONVOCATORIA"]))
        program_id = call["ID_PROGRAMA"]
    if program_id is None or program_id not in ctx.coordinator_program_ids:
        raise HTTPException(403, "Coordinación no tiene alcance sobre este programa.")


def catalog_mutation(ctx, entity, raw, identifier=None):
    if entity == "configuration":
        ctx.require("ADMIN")
    else:
        ctx.require(*staff)
    table, key, schema, parent = CATALOG[entity]
    unknown = raw.keys() - schema.model_fields.keys()
    if unknown or not raw:
        raise HTTPException(422, "Envía únicamente campos de catálogo admitidos.")
    prior = found(ctx.row(table, key, identifier)) if identifier is not None else None
    values = {field: prior[field] for field in schema.model_fields if field in prior} if prior is not None else {}
    values.update(raw)
    try:
        checked = schema.model_validate(values).model_dump()
    except ValidationError as exc:
        raise HTTPException(422, [{"loc": list(error["loc"]), "msg": error["msg"]}
                                  for error in exc.errors(include_input=False)]) from exc
    _check_coordinator_program(ctx, entity, checked, identifier)
    if parent:
        parent_table, parent_key = parent
        if prior is not None and checked[parent_key] != prior[parent_key]:
            raise HTTPException(409, "No se puede cambiar el registro padre.")
        parent_row = found(ctx.row(parent_table, parent_key, checked[parent_key]))
        if entity == "activities" and checked["FECHA_LIMITE"] > parent_row["FECHA_LIMITE"]:
            raise HTTPException(422, "La actividad no puede vencer después de su curso.")
    if entity == "calls" and checked["FECHA_CIERRE"] < checked["FECHA_INICIO"]:
        raise HTTPException(422, "La fecha de cierre no puede ser anterior al inicio.")
    if entity == "courses" and prior is not None:
        activities = ctx.tables["ACTIVIDADES_CURSO"]
        later = ctx.conn.execute(select(activities.c.ID_ACTIVIDAD).where(
            activities.c.ID_CURSO == identifier, activities.c.FECHA_LIMITE > checked["FECHA_LIMITE"],
        )).first()
        if later:
            raise HTTPException(409, "Hay actividades cuyo plazo supera la nueva fecha de cierre.")
    if identifier is None:
        identifier = ctx.insert(table, checked)
        ctx.log(table, identifier, "INSERT")
    else:
        changes = {field: checked[field] for field in raw if checked[field] != prior[field]}
        if changes:
            if entity == "configuration":
                changes["ACTUALIZADO_EN"] = datetime.now(timezone.utc).replace(tzinfo=None)
            ctx.update(table, key, identifier, changes)
            ctx.log(table, identifier, "UPDATE", {"campos": sorted(raw)})

    # Si cambian actividades o ponderaciones, recalcular avance y riesgo de todas las inscripciones en curso.
    if entity == "activities":
        enroll_tbl = ctx.tables["INSCRIPCIONES_CURSO"]
        live_rows = ctx.conn.execute(
            select(enroll_tbl).where(
                enroll_tbl.c.ID_CURSO == checked["ID_CURSO"],
                enroll_tbl.c.ESTADO_PROCESO == "EN_CURSO",
            )
        ).mappings().all()
        for enr in live_rows:
            recompute_progress(ctx, enr)
            evaluate_enrollment_risk(ctx, enr["ID_INSCRIPCION"])

    return {"id": identifier}


@router.post("/manage/catalog/{entity}", status_code=201)
def create_catalog(entity: CatalogEntity, data: Annotated[dict, Body()], ctx=Depends(native_actor, scope="function")):
    return catalog_mutation(ctx, entity, data)


@router.put("/manage/catalog/{entity}/{id}")
def edit_catalog(entity: CatalogEntity, id: int, data: Annotated[dict, Body()], ctx=Depends(native_actor, scope="function")):
    return catalog_mutation(ctx, entity, data, id)
