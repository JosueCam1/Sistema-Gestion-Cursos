"""Process the native notices; dry/simulation by default, no messages sent by tests."""
import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import json
import re
from os import environ
from smtplib import SMTPException

from sqlalchemy import func, select, true
from sqlalchemy.exc import IntegrityError

from .academic_email import SMTPConfig, mailbox
from .admissions_core import AdmissionsStore

MILESTONES = (15, 10, 5, 3, 1)
ACTIVITY_EVENT = re.compile(r"ACT_(\d+)_(15|10|5|3|1)D_(\d{8})")


def now_utc():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def activity_pending(t, activity, enrollment):
    evidence = t["EVIDENCIAS_ENTREGA"]
    return ~select(evidence.c.ID_EVIDENCIA).where(
        evidence.c.ID_ACTIVIDAD == activity.c.ID_ACTIVIDAD,
        evidence.c.ID_INSCRIPCION == enrollment.c.ID_INSCRIPCION,
        evidence.c.ESTADO_REVISION.in_(("PENDIENTE", "APROBADA")),
    ).exists()


def enqueue_deadlines(conn, t, today):
    """Enqueue course and activity reminders from the current deadlines."""
    e, c, p, n = (t[k] for k in ("INSCRIPCIONES_CURSO", "CURSOS_PREPARATORIOS", "USUARIOS", "NOTIFICACIONES_ENVIADAS"))
    dates = [today + timedelta(days=days) for days in MILESTONES]
    entries = conn.execute(select(e.c.ID_INSCRIPCION, e.c.ID_POSTULANTE, c.c.FECHA_LIMITE)
        .select_from(e.join(c, c.c.ID_CURSO == e.c.ID_CURSO).join(p, p.c.ID_USUARIO == e.c.ID_POSTULANTE))
        .where(e.c.ESTADO_PROCESO == "EN_CURSO", c.c.ACTIVO == true(), p.c.ACTIVO == true(),
               c.c.FECHA_LIMITE.in_(dates))).all()
    activity = t["ACTIVIDADES_CURSO"]
    activity_entries = conn.execute(select(
        e.c.ID_INSCRIPCION, e.c.ID_POSTULANTE, activity.c.FECHA_LIMITE, activity.c.ID_ACTIVIDAD
    ).select_from(e.join(c, c.c.ID_CURSO == e.c.ID_CURSO)
                  .join(p, p.c.ID_USUARIO == e.c.ID_POSTULANTE)
                  .join(activity, activity.c.ID_CURSO == c.c.ID_CURSO)).where(
        e.c.ESTADO_PROCESO == "EN_CURSO", c.c.ACTIVO == true(), p.c.ACTIVO == true(),
        activity.c.FECHA_LIMITE.in_(dates), activity_pending(t, activity, e),
    )).all()
    reminders = []
    for eid, owner, deadline in entries:
        days = (deadline - today).days
        reminders.append((eid, owner, f"VENCIMIENTO_{days}D_{deadline:%Y%m%d}"))
    for eid, owner, deadline, aid in activity_entries:
        days = (deadline - today).days
        reminders.append((eid, owner, f"ACT_{aid}_{days}D_{deadline:%Y%m%d}"))
    count = 0
    for eid, owner, event in reminders:
        if conn.scalar(select(n.c.ID_NOTIFICACION).where(n.c.ID_INSCRIPCION == eid,
            n.c.ID_USUARIO == owner, n.c.TIPO_EVENTO == event).limit(1)) is not None:
            continue
        conn.execute(n.insert().values(ID_USUARIO=owner, ID_INSCRIPCION=eid, TIPO_EVENTO=event,
                                      ASUNTO="Recordatorio de admisiones", ESTADO_ENVIO="PENDIENTE"))
        count += 1
    return count


def current_activity_reminder(conn, t, owner):
    match = ACTIVITY_EVENT.fullmatch(owner.TIPO_EVENTO)
    if not match or owner.ESTADO_PROCESO != "EN_CURSO" or not owner.CURSO_ACTIVO:
        return False
    activity, enrollment = t["ACTIVIDADES_CURSO"], t["INSCRIPCIONES_CURSO"]
    deadline = conn.scalar(select(activity.c.FECHA_LIMITE).join(
        enrollment, enrollment.c.ID_CURSO == activity.c.ID_CURSO
    ).where(activity.c.ID_ACTIVIDAD == int(match[1]), enrollment.c.ID_INSCRIPCION == owner.ID_INSCRIPCION,
            activity_pending(t, activity, enrollment)))
    today = datetime.now(timezone(timedelta(hours=-5))).date()
    return bool(deadline and deadline >= today and deadline.strftime("%Y%m%d") == match[3])


def process(store, allowlist, send=None, limit=100, *, allow_all=False):
    """Claim once, commit before the provider call, and never retry uncertain sends."""
    if send is not None and bool(allowlist) == allow_all:
        raise ValueError("Se requiere una lista de prueba o permiso explícito para destinatarios institucionales.")
    mode = "SMTP" if send else "SIMULACION"
    t = store.tables
    n, q, u, e, c = (t[k] for k in ("NOTIFICACIONES_ENVIADAS", "PORTAL_ENVIO", "USUARIOS",
                                    "INSCRIPCIONES_CURSO", "CURSOS_PREPARATORIOS"))
    eligible = (select(n.c.ID_NOTIFICACION).select_from(n.join(u, u.c.ID_USUARIO == n.c.ID_USUARIO)
                                  .outerjoin(e, e.c.ID_INSCRIPCION == n.c.ID_INSCRIPCION)
                                  .outerjoin(c, c.c.ID_CURSO == e.c.ID_CURSO))
        .where(n.c.ESTADO_ENVIO == "PENDIENTE", u.c.ACTIVO == true(),
               n.c.ID_INSCRIPCION.is_(None) | (e.c.ID_POSTULANTE == n.c.ID_USUARIO),
               ~select(q.c.ID_NOTIFICACION).where(q.c.ID_NOTIFICACION == n.c.ID_NOTIFICACION, q.c.MODO == mode).exists()))
    if send and not allow_all:
        eligible = eligible.where(func.lower(func.ltrim(func.rtrim(u.c.EMAIL))).in_(allowlist))
    with store.engine.connect() as conn:
        ids = conn.scalars(eligible.order_by(n.c.ID_NOTIFICACION).limit(limit)).all()
    result = Counter()
    for identifier in ids:
        try:
            with store.engine.begin() as conn:
                if conn.scalar(eligible.where(n.c.ID_NOTIFICACION == identifier)) is None:
                    continue
                conn.execute(q.insert().values(ID_NOTIFICACION=identifier, MODO=mode, ESTADO="PROCESANDO"))
        except IntegrityError:
            continue
        final = "SIMULADO"
        if send:
            with store.engine.connect() as conn:
                owner = conn.execute(select(u.c.EMAIL, u.c.ACTIVO, n.c.TIPO_EVENTO,
                    n.c.ID_INSCRIPCION, e.c.ID_POSTULANTE, e.c.ESTADO_PROCESO,
                    c.c.FECHA_LIMITE, c.c.ACTIVO.label("CURSO_ACTIVO"), n.c.ID_USUARIO)
                    .select_from(n.join(u, u.c.ID_USUARIO == n.c.ID_USUARIO)
                                 .outerjoin(e, e.c.ID_INSCRIPCION == n.c.ID_INSCRIPCION)
                                 .outerjoin(c, c.c.ID_CURSO == e.c.ID_CURSO))
                    .where(n.c.ID_NOTIFICACION == identifier)).one_or_none()
                stale_activity = (owner and owner.TIPO_EVENTO.startswith("ACT_")
                                  and not current_activity_reminder(conn, t, owner))
            address = mailbox(owner.EMAIL) if owner and owner.EMAIL else None
            if (not owner or not owner.ACTIVO or not address or
                (not allow_all and address.casefold() not in allowlist) or stale_activity or
                (owner.ID_INSCRIPCION is not None and owner.ID_POSTULANTE != owner.ID_USUARIO) or
                (owner.TIPO_EVENTO.startswith("VENCIMIENTO_") and (owner.ESTADO_PROCESO != "EN_CURSO"
                    or not owner.CURSO_ACTIVO or not owner.FECHA_LIMITE
                    or not owner.TIPO_EVENTO.endswith(f"_{owner.FECHA_LIMITE:%Y%m%d}")
                    or owner.FECHA_LIMITE < datetime.now(timezone(timedelta(hours=-5))).date()))):
                final = "ERROR"
            else:
                try:
                    accepted = send(address, "Aviso de admisiones",
                                    "Tienes una actualización. Inicia sesión en el portal oficial para consultarla.")
                except (OSError, SMTPException, ValueError):
                    final = "INCIERTO"
                else:
                    final = "ENVIADO" if accepted is not False else "ERROR"
        with store.engine.begin() as conn:
            conn.execute(q.update().where(q.c.ID_NOTIFICACION == identifier, q.c.MODO == mode)
                         .values(ESTADO=final, FINALIZADO_EN=now_utc()))
            if final in {"ENVIADO", "ERROR", "INCIERTO"}:
                conn.execute(n.update().where(n.c.ID_NOTIFICACION == identifier, n.c.ESTADO_ENVIO == "PENDIENTE")
                    .values(ESTADO_ENVIO="ENVIADO" if final == "ENVIADO" else "ERROR",
                            ENVIADO_EN=now_utc() if final == "ENVIADO" else None))
        result[final] += 1
    return dict(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--send", action="store_true", help="Usar SMTP para destinatarios previamente autorizados.")
    parser.add_argument("--queue-deadlines", action="store_true", help="Encolar recordatorios de fecha de cierre.")
    opts = parser.parse_args()
    settings = None
    if opts.send:
        if environ.get("ACADEMIC_EMAIL_ENABLED") != "true" or environ.get("ACADEMIC_EMAIL_MODE") != "smtp":
            parser.error("Para enviar se requiere el canal de correo habilitado en modo SMTP.")
        try:
            settings = SMTPConfig.from_environment()
        except ValueError as error:
            parser.error(str(error))
    store = AdmissionsStore.from_environment()
    if store is None:
        parser.error("Configura MIL22_NATIVE_DATABASE_URL.")
    try:
        if opts.queue_deadlines:
            today = datetime.now(timezone(timedelta(hours=-5))).date()
            with store.engine.begin() as conn:
                print(json.dumps({"queued": enqueue_deadlines(conn, store.tables, today)}))
        print(json.dumps(process(store, settings.allowlist if settings else frozenset(),
                                 settings.send if settings else None,
                                 allow_all=settings.allow_all if settings else False)))
    finally:
        store.close()


if __name__ == "__main__":
    main()
