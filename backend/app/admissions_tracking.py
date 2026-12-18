"""Operational dashboards and case timelines, using the same scope as Admisiones."""
from collections import Counter, defaultdict
from datetime import datetime, timezone

from fastapi import APIRouter
from sqlalchemy import case, func, select, true

from .admissions import ECUADOR, MANAGE, attachment_view, ctx_dep, day_now, enrollments, rows
from .admissions_reports import followup_query

router = APIRouter()


@router.get("/dashboard")
def dashboard(ctx=ctx_dep):
    ctx.require(*MANAGE)
    t, conn = ctx.tables, ctx.conn
    e, c, call, program, a, ev, f, u, history = (t[key] for key in (
        "INSCRIPCIONES_CURSO", "CURSOS_PREPARATORIOS", "CONVOCATORIAS", "PROGRAMAS_MAESTRIA",
        "ACTIVIDADES_CURSO", "EVIDENCIAS_ENTREGA", "SEGUIMIENTOS_TUTOR", "USUARIOS", "HISTORIAL_TRAZABILIDAD",
    ))
    scope = ctx.enrollment_scope(e)
    scoped = select(e.c.ID_INSCRIPCION).where(scope)
    records = enrollments(ctx, limit=None)
    active = [row for row in records if row["ESTADO_PROCESO"] == "EN_CURSO"]
    people = {row["ID_POSTULANTE"] for row in records}
    active_results = defaultdict(set)
    for row in records:
        if row["ESTADO_PROCESO"] != "RETIRADO":
            active_results[row["ID_POSTULANTE"]].add(row["ESTADO_PROCESO"])
    approved = sum(states == {"APROBADO"} for states in active_results.values())
    order = {"BAJO": 0, "MEDIO": 1, "ALTO": 2}
    risks = {}
    for row in active:
        person = row["ID_POSTULANTE"]
        risk = row["RIESGO_CALCULADO"]
        if order[risk] >= order[risks.get(person, "BAJO")]:
            risks[person] = risk
    risk_counts = Counter(risks.values())
    members = defaultdict(list)
    for row in records:
        members[row["NOMBRE_PROGRAMA"]].append(row)
    program_names = select(program.c.NOMBRE).order_by(program.c.NOMBRE)
    courses = select(func.count()).select_from(c.join(call, call.c.ID_CONVOCATORIA == c.c.ID_CONVOCATORIA)).where(c.c.ACTIVO == true())
    if ctx.program_ids is not None:
        program_names = program_names.where(program.c.ID_PROGRAMA.in_(ctx.program_ids))
        courses = courses.where(call.c.ID_PROGRAMA.in_(ctx.program_ids))
    programs = [{
        "name": name, "students": len({row["ID_POSTULANTE"] for row in members[name]}),
        "atRisk": len({row["ID_POSTULANTE"] for row in members[name]
                       if row.get("RIESGO_CALCULADO") in ("ALTO", "MEDIO")}),
        "progress": average_progress(members[name]),
    } for name in dict.fromkeys(conn.scalars(program_names))]
    name = u.c.NOMBRES + " " + u.c.APELLIDOS
    count_unanswered = func.sum(case((f.c.SIN_RESPUESTA == true(), 1), else_=0))
    by_tutor = conn.execute(select(name.label("name"), func.count().label("total"), count_unanswered.label("unanswered"))
        .select_from(f.join(u, u.c.ID_USUARIO == f.c.ID_TUTOR))
        .where(f.c.ID_INSCRIPCION.in_(scoped)).group_by(u.c.ID_USUARIO, u.c.NOMBRES, u.c.APELLIDOS)
        .order_by(func.count().desc(), name)).mappings().all()

    # Count each activity once per visible enrollment, even when it has several deliveries.
    deliveries = select(ev.c.ID_INSCRIPCION, ev.c.ID_ACTIVIDAD,
        func.min(case((ev.c.ESTADO_REVISION.in_(("APROBADA", "PENDIENTE")), ev.c.FECHA_CARGA))).label("received"),
        func.max(case((ev.c.ESTADO_REVISION == "APROBADA", 1), else_=0)).label("approved")
    ).where(ev.c.ID_INSCRIPCION.in_(scoped)).group_by(ev.c.ID_INSCRIPCION, ev.c.ID_ACTIVIDAD).subquery()
    activity_state = Counter()
    deadlines = defaultdict(set)
    today = day_now()
    for person, status, due, received, is_approved in conn.execute(
        select(e.c.ID_POSTULANTE, e.c.ESTADO_PROCESO, a.c.FECHA_LIMITE, deliveries.c.received, deliveries.c.approved)
        .select_from(e.join(a, a.c.ID_CURSO == e.c.ID_CURSO).outerjoin(deliveries,
                     (deliveries.c.ID_INSCRIPCION == e.c.ID_INSCRIPCION) & (deliveries.c.ID_ACTIVIDAD == a.c.ID_ACTIVIDAD)))
        .where(scope, e.c.ESTADO_PROCESO != "RETIRADO")
    ):
        if is_approved:
            activity_state["completed"] += 1
        elif received:
            activity_state["in_review"] += 1
        elif status == "EN_CURSO":
            activity_state["pending"] += 1
            deadlines[(due - today).days].add(person)
            if due < today:
                activity_state["overdue"] += 1
        if received:
            received_date = received.replace(tzinfo=received.tzinfo or timezone.utc).astimezone(ECUADOR).date()
            activity_state["on_time" if received_date <= due else "late"] += 1
    candidates = sorted((row for row in active if row["RIESGO_CALCULADO"] != "BAJO"),
                        key=lambda row: (-order[row["RIESGO_CALCULADO"]], row["DIAS_RESTANTES"]))
    return {
        "students": len(people), "approved": approved, "atRisk": risk_counts["ALTO"] + risk_counts["MEDIO"],
        "progress": average_progress(records), "courses": conn.scalar(courses),
        "pending": activity_state["pending"], "followups": sum(row["total"] for row in by_tutor),
        "unanswered": sum(row["unanswered"] for row in by_tutor), "programs": programs,
        "attention": candidates[:8], "risks": dict(risk_counts),
        "deadlines": {days: len(deadlines[days]) for days in (15, 10, 5, 3, 1)},
        "activity": {key: activity_state[key] for key in ("completed", "in_review", "pending", "overdue", "on_time", "late")},
        "tutors": [dict(row) for row in by_tutor],
        "history": rows(conn, select(history.c.ID_EVENTO, history.c.ACCION_REALIZADA)
                        .where(history.c.ID_INSCRIPCION.in_(scoped)), history.c.ID_EVENTO, reverse=True, limit=5),
    }


def average_progress(records):
    return round(sum(row["PORCENTAJE_AVANCE"] for row in records) / len(records)) if records else 0


@router.get("/enrollments/{identifier}/case")
def enrollment_case(identifier: int, ctx=ctx_dep):
    ctx.require(*MANAGE, "TUTOR")
    ctx.enrollment(identifier)
    enrollment, = enrollments(ctx, identifier=identifier)
    t, conn = ctx.tables, ctx.conn
    u, a, ev, f, h, n, delivery = (t[key] for key in (
        "USUARIOS", "ACTIVIDADES_CURSO", "EVIDENCIAS_ENTREGA", "SEGUIMIENTOS_TUTOR",
        "HISTORIAL_TRAZABILIDAD", "NOTIFICACIONES_ENVIADAS", "PORTAL_ENVIO",
    ))
    user = ctx.row("USUARIOS", "ID_USUARIO", enrollment["ID_POSTULANTE"])
    evidence = [attachment_view(dict(row), "URL_ARCHIVO", "evidence") for row in conn.execute(
        select(ev).where(ev.c.ID_INSCRIPCION == identifier).order_by(ev.c.ID_EVIDENCIA.desc())).mappings()]
    latest = {}
    for row in evidence:
        latest.setdefault(row["ID_ACTIVIDAD"], row)
    activities = [dict(row, ESTADO_EVIDENCIA=latest.get(row["ID_ACTIVIDAD"], {}).get("ESTADO_REVISION"))
                  for row in conn.execute(select(a).where(a.c.ID_CURSO == enrollment["ID_CURSO"])
                                          .order_by(a.c.FECHA_LIMITE, a.c.ID_ACTIVIDAD)).mappings()]
    followups = [dict(row) for row in conn.execute(followup_query(ctx).where(f.c.ID_INSCRIPCION == identifier)
                                                  .order_by(f.c.ID_SEGUIMIENTO.desc())).mappings()]
    history = select(h, (u.c.NOMBRES + " " + u.c.APELLIDOS).label("ACTOR")).outerjoin(
        u, u.c.ID_USUARIO == h.c.ID_ACTOR).where(h.c.ID_INSCRIPCION == identifier)
    if ctx.role == "TUTOR":
        history = history.where((h.c.CATEGORIA_EVENTO != "CONTACTO_TUTOR") | (h.c.ID_ACTOR == ctx.actor_id))
    timeline = [{
        "id": f"evento-{row.ID_EVENTO}", "date": row.REGISTRADO_EN, "actor": row.ACTOR or "Sistema",
        "kind": row.CATEGORIA_EVENTO, "action": row.ACCION_REALIZADA, "result": row.RESULTADO or row.ESTADO_RESULTANTE,
    } for row in conn.execute(history)]
    notices = select(n.c.ID_NOTIFICACION, n.c.ASUNTO, n.c.ENVIADO_EN, n.c.ESTADO_ENVIO,
        delivery.c.MODO, delivery.c.ESTADO, delivery.c.INTENTO_EN, delivery.c.FINALIZADO_EN
    ).outerjoin(delivery, delivery.c.ID_NOTIFICACION == n.c.ID_NOTIFICACION).where(n.c.ID_INSCRIPCION == identifier)
    timeline.extend({
        "id": f"aviso-{row.ID_NOTIFICACION}-{row.MODO or 'cola'}",
        "date": row.FINALIZADO_EN or row.ENVIADO_EN or row.INTENTO_EN,
        "actor": "Sistema", "kind": "CORREO", "action": row.ASUNTO, "result": row.ESTADO or row.ESTADO_ENVIO,
    } for row in conn.execute(notices))
    timeline.sort(key=lambda row: row["date"] or datetime.min, reverse=True)
    return {"enrollment": enrollment, "applicant": {"name": enrollment["NOMBRE_POSTULANTE"], "email": user["EMAIL"]},
            "activities": activities, "evidence": evidence, "followups": followups, "timeline": timeline}
