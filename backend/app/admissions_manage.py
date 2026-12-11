"""Staff mutations against the canonical admissions schema."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Annotated, Literal

from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import false, select, true, update

from .admissions_core import native_actor
from .security import require_origin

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
    notes: ShortNote | None = None
    next_action: Annotated[str, Field(max_length=255)] | None = None
    response: ShortNote | None = None
    action: Annotated[str, Field(max_length=500)] | None = None
    commitments: ShortNote | None = None
    recommendations: ShortNote | None = None
    evidence_id: Annotated[int, Field(gt=0)] | None = None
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


def recompute_progress(ctx, enrollment):
    """Recompute from the latest scored approval for each native course activity.

    All activities currently assigned to the course are eligible, regardless of
    due date. Missing approvals count as zero in the overall weighted grade;
    progress measures completion by count, not by grade or activity weight.
    """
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
    ratio = Decimal(len(latest_scores)) * Decimal("100") / Decimal(len(weights))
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
    ctx.require_applicant(row["ID_POSTULANTE"])
    if row["ESTADO_VALIDACION"] == data.status:
        return {"id": id, "status": data.status}
    if row["ESTADO_VALIDACION"] != "PENDIENTE":
        raise HTTPException(409, "El documento ya fue revisado.")
    ctx.update("DOCUMENTOS_PERSONALES", "ID_DOCUMENTO", id,
               {"ESTADO_VALIDACION": data.status, "OBSERVACIONES": data.notes})
    ctx.queue(row["ID_POSTULANTE"], None, "DOC_VALIDADO", "Se revisó un documento de admisiones")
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
    event = "Calificación de evidencia registrada" if add_missing_grade else "Revisión de evidencia"
    ctx.trace(row["ID_INSCRIPCION"], "ENTREGA", event, ESTADO_RESULTANTE=data.status)
    ctx.queue(enrollment["ID_POSTULANTE"], row["ID_INSCRIPCION"],
              "EVIDENCIA_CALIFICADA" if add_missing_grade else f"EVIDENCIA_{data.status}",
              "Se actualizó una evidencia de admisiones")
    ctx.log("EVIDENCIAS_ENTREGA", id, "UPDATE", {"estado": data.status})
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
    # One responsible tutor; older rows are retained for history.
    other = active
    if already is not None:
        other = other & (table.c.ID_ASIGNACION != already)
    superseded = ctx.conn.execute(update(table).where(other).values(ACTIVO=False)).rowcount
    if already is not None and superseded == 0:
        return {"id": already, "tutor_id": data.tutor_id}
    assignment = already if already is not None else ctx.insert("ASIGNACIONES_TUTOR", {
        "ID_INSCRIPCION": id, "ID_TUTOR": data.tutor_id, "ACTIVO": True,
    })
    ctx.trace(id, "CAMBIO_ESTADO", "Asignación de tutor actualizada")
    ctx.log("ASIGNACIONES_TUTOR", assignment, "UPDATE" if already is not None else "INSERT")
    return {"id": assignment, "tutor_id": data.tutor_id}


@router.post("/enrollments/{id}/followups", status_code=201)
def follow_up(id: int, data: Followup, ctx=Depends(native_actor, scope="function")):
    ctx.require("TUTOR")
    enrollment_live(ctx.enrollment(id))
    if data.action and "PORTAL_SEGUIMIENTO_DETALLE" not in ctx.tables:
        raise HTTPException(409, "Instala la extensión de detalle de seguimientos.")
    if data.evidence_id is not None:
        evidence = found(ctx.row("EVIDENCIAS_ENTREGA", "ID_EVIDENCIA", data.evidence_id))
        if evidence["ID_INSCRIPCION"] != id:
            raise HTTPException(404, "La evidencia no pertenece a esta inscripción.")
    now = datetime.now(biz_zone)
    followup = ctx.insert("SEGUIMIENTOS_TUTOR", {
        "ID_INSCRIPCION": id, "ID_TUTOR": ctx.actor_id, "FECHA_CONTACTO": now.date(),
        "HORA_CONTACTO": now.time().replace(microsecond=0), "TIPO_CONTACTO": data.channel,
        "RESULTADO_CONTACTO": data.result, "OBSERVACIONES": data.notes,
        "PROXIMA_ACCION": data.next_action, "RESPUESTA_POSTULANTE": data.response,
        "SIN_RESPUESTA": not bool(data.response), "ESTADO_CASO": data.status,
        "COMPROMISOS": data.commitments, "RECOMENDACIONES": data.recommendations,
        "ID_EVIDENCIA_ASOCIADA": data.evidence_id,
    })
    if data.action:
        ctx.insert("PORTAL_SEGUIMIENTO_DETALLE", {"ID_SEGUIMIENTO": followup, "ACCION": data.action})
    ctx.trace(id, "CONTACTO_TUTOR", data.action or "Contacto de tutor registrado", MEDIO_UTILIZADO=data.channel,
              RESULTADO=data.result, RESPUESTA_POSTULANTE=data.response, PROXIMA_ACCION=data.next_action,
              ESTADO_RESULTANTE=data.status)
    ctx.log("SEGUIMIENTOS_TUTOR", followup, "INSERT")
    return {"id": followup}


@router.put("/enrollments/{id}/status")
def enrollment_status(id: int, data: EnrollmentStatus, ctx=Depends(native_actor, scope="function")):
    ctx.require(*staff)
    row = ctx.enrollment(id)
    previous = row["ESTADO_PROCESO"]
    if previous == data.status:
        return {"id": id, "status": data.status}
    if previous != "EN_CURSO":
        raise HTTPException(409, "Solo se puede cambiar el estado de una inscripción en curso.")
    if data.status == "APROBADO":
        course = found(ctx.row("CURSOS_PREPARATORIOS", "ID_CURSO", row["ID_CURSO"]))
        call = found(ctx.row("CONVOCATORIAS", "ID_CONVOCATORIA", course["ID_CONVOCATORIA"]))
        scores = recompute_progress(ctx, row)
        if not scores:
            raise HTTPException(409, "El curso no tiene actividades para evaluar la aprobación.")
        if (scores["CALIFICACION_ACTUAL"] < Decimal(str(call["NOTA_MINIMA_APROBACION"]))
                or scores["PORCENTAJE_AVANCE"] < Decimal(str(call["PORCENTAJE_MINIMO_AVANCE"]))):
            raise HTTPException(409, "La inscripción no cumple la nota mínima y el avance de la convocatoria.")
    ctx.update("INSCRIPCIONES_CURSO", "ID_INSCRIPCION", id, {"ESTADO_PROCESO": data.status})
    ctx.trace(id, "CAMBIO_ESTADO", "Estado de inscripción actualizado", ESTADO_RESULTANTE=data.status)
    ctx.queue(row["ID_POSTULANTE"], id, "CAMBIO_ESTADO", "Actualización de tu inscripción")
    ctx.log("INSCRIPCIONES_CURSO", id, "UPDATE", {"estado": data.status})
    return {"id": id, "status": data.status}


@router.post("/enrollments/{id}/alerts")
def create_alert(id: int, data: RiskAlert, ctx=Depends(native_actor, scope="function")):
    ctx.require(*staff)
    enrollment = ctx.enrollment(id)
    enrollment_live(enrollment)
    course = found(ctx.row("CURSOS_PREPARATORIOS", "ID_CURSO", enrollment["ID_CURSO"]))
    days_remaining = max(0, (course["FECHA_LIMITE"] - datetime.now(biz_zone).date()).days)
    table = ctx.tables["ALERTAS_RIESGO"]
    duplicate = ctx.conn.execute(select(table.c.ID_ALERTA).where(
        table.c.ID_INSCRIPCION == id, table.c.RESUELTA == false(), table.c.NIVEL_RIESGO == data.risk,
        table.c.MOTIVO == data.reason,
    ).order_by(table.c.ID_ALERTA)).scalars().first()
    if duplicate is not None:
        return {"id": duplicate}
    alert = ctx.insert("ALERTAS_RIESGO", {"ID_INSCRIPCION": id, "NIVEL_RIESGO": data.risk,
                       "MOTIVO": data.reason, "DIAS_RESTANTES": days_remaining})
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


def catalog_mutation(ctx, entity, raw, identifier=None):
    if entity == "configuration":
        ctx.require("ADMIN")
    else:
        ctx.require(*staff)
    table, key, schema, parent = CATALOG[entity]
    # Never silently accept DB-managed columns or unexpected client keys.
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
    programs = ctx.program_ids
    if programs is not None:
        if entity == "programs":
            program = identifier
        elif entity == "calls":
            program = checked["ID_PROGRAMA"]
        elif entity in {"requirements", "courses"}:
            call = found(ctx.row("CONVOCATORIAS", "ID_CONVOCATORIA", checked["ID_CONVOCATORIA"]))
            program = call["ID_PROGRAMA"]
        else:
            course = found(ctx.row("CURSOS_PREPARATORIOS", "ID_CURSO", checked["ID_CURSO"]))
            call = found(ctx.row("CONVOCATORIAS", "ID_CONVOCATORIA", course["ID_CONVOCATORIA"]))
            program = call["ID_PROGRAMA"]
        if program not in programs:
            raise HTTPException(403, "El programa está fuera de tu alcance.")
    if parent:
        parent_table, parent_key = parent
        # Moving an existing evaluation/course can invalidate other relational constraints.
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
        changes = checked
    else:
        changes = {field: checked[field] for field in raw if checked[field] != prior[field]}
        if changes:
            if entity == "configuration":
                changes["ACTUALIZADO_EN"] = datetime.now(timezone.utc).replace(tzinfo=None)
            ctx.update(table, key, identifier, changes)
            ctx.log(table, identifier, "UPDATE", {"campos": sorted(raw)})
    if entity == "activities" and changes:
        enrollments = ctx.tables["INSCRIPCIONES_CURSO"]
        affected = ctx.conn.execute(select(enrollments).where(
            enrollments.c.ID_CURSO == checked["ID_CURSO"], enrollments.c.ESTADO_PROCESO == "EN_CURSO"
        )).mappings().all()
        for enrollment in affected:
            recompute_progress(ctx, enrollment)
    return {"id": identifier}


@router.post("/manage/catalog/{entity}", status_code=201)
def create_catalog(entity: CatalogEntity, data: Annotated[dict, Body()], ctx=Depends(native_actor, scope="function")):
    return catalog_mutation(ctx, entity, data)


@router.put("/manage/catalog/{entity}/{id}")
def edit_catalog(entity: CatalogEntity, id: int, data: Annotated[dict, Body()], ctx=Depends(native_actor, scope="function")):
    return catalog_mutation(ctx, entity, data, id)
