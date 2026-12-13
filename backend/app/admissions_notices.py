"""Process the native notices; dry/simulation by default, no messages sent by tests."""
import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import json
from os import environ
from smtplib import SMTPException

from sqlalchemy import func, select, true
from sqlalchemy.exc import IntegrityError

from .academic_email import SMTPConfig, mailbox
from .admissions_core import AdmissionsStore

MILESTONES = (15, 10, 5, 3, 1)


def now_utc():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def enqueue_deadlines(conn, t, today):
    """Encola recordatorios a 15, 10, 5, 3 y 1 días del vencimiento de cada actividad pendiente.
    Evita duplicados por (ID_INSCRIPCION, ID_USUARIO, TIPO_EVENTO) incluso si se repite el procesamiento.
    """
    e, c, a, ev, p, n = (
        t[k] for k in (
            "INSCRIPCIONES_CURSO", "CURSOS_PREPARATORIOS", "ACTIVIDADES_CURSO",
            "EVIDENCIAS_ENTREGA", "USUARIOS", "NOTIFICACIONES_ENVIADAS"
        )
    )
    dates = [today + timedelta(days=days) for days in MILESTONES]

    already_submitted = select(ev.c.ID_EVIDENCIA).where(
        ev.c.ID_INSCRIPCION == e.c.ID_INSCRIPCION,
        ev.c.ID_ACTIVIDAD == a.c.ID_ACTIVIDAD,
        ev.c.ESTADO_REVISION.in_(("PENDIENTE", "APROBADA")),
    ).exists()

    entries = conn.execute(
        select(
            e.c.ID_INSCRIPCION,
            e.c.ID_POSTULANTE,
            a.c.ID_ACTIVIDAD,
            a.c.TITULO,
            a.c.FECHA_LIMITE,
            c.c.NOMBRE.label("CURSO_NOMBRE"),
        )
        .select_from(
            e.join(c, c.c.ID_CURSO == e.c.ID_CURSO)
             .join(a, a.c.ID_CURSO == c.c.ID_CURSO)
             .join(p, p.c.ID_USUARIO == e.c.ID_POSTULANTE)
        )
        .where(
            e.c.ESTADO_PROCESO == "EN_CURSO",
            c.c.ACTIVO == true(),
            p.c.ACTIVO == true(),
            a.c.FECHA_LIMITE.in_(dates),
            ~already_submitted,
        )
    ).all()

    count = 0
    for eid, owner, act_id, title, deadline, course_name in entries:
        days = (deadline - today).days
        event = f"VENCIMIENTO_ACT_{act_id}_{days}D_{deadline:%Y%m%d}"
        duplicate = conn.scalar(
            select(n.c.ID_NOTIFICACION).where(
                n.c.ID_INSCRIPCION == eid,
                n.c.ID_USUARIO == owner,
                n.c.TIPO_EVENTO == event,
            ).limit(1)
        )
        if duplicate is not None:
            continue
        subject = f"Recordatorio ({days} día{'s' if days != 1 else ''}): {title}"[:200]
        body = (
            f"La actividad '{title}' del curso '{course_name}' vence el {deadline:%d/%m/%Y} "
            f"(faltan {days} día{'s' if days != 1 else ''}). Ingresa al portal para cargar tu evidencia."
        )
        conn.execute(
            n.insert().values(
                ID_USUARIO=owner,
                ID_INSCRIPCION=eid,
                TIPO_EVENTO=event,
                ASUNTO=subject,
                CUERPO=body,
                ESTADO_ENVIO="PENDIENTE",
            )
        )
        count += 1
    return count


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
                owner = conn.execute(select(u.c.EMAIL, u.c.ACTIVO, n.c.TIPO_EVENTO, n.c.ASUNTO, n.c.CUERPO,
                    n.c.ID_INSCRIPCION, e.c.ID_POSTULANTE, e.c.ESTADO_PROCESO,
                    c.c.FECHA_LIMITE, c.c.ACTIVO.label("CURSO_ACTIVO"), n.c.ID_USUARIO)
                    .select_from(n.join(u, u.c.ID_USUARIO == n.c.ID_USUARIO)
                                 .outerjoin(e, e.c.ID_INSCRIPCION == n.c.ID_INSCRIPCION)
                                 .outerjoin(c, c.c.ID_CURSO == e.c.ID_CURSO))
                    .where(n.c.ID_NOTIFICACION == identifier)).one_or_none()
            address = mailbox(owner.EMAIL) if owner and owner.EMAIL else None
            today = datetime.now(timezone(timedelta(hours=-5))).date()
            invalid_deadline = False
            if owner and owner.TIPO_EVENTO.startswith("VENCIMIENTO_"):
                due_str = owner.TIPO_EVENTO.rsplit("_", 1)[-1]
                try:
                    due_date = datetime.strptime(due_str, "%Y%m%d").date()
                except ValueError:
                    due_date = None
                invalid_deadline = (
                    owner.ESTADO_PROCESO != "EN_CURSO"
                    or not owner.CURSO_ACTIVO
                    or due_date is None
                    or due_date < today
                )
            if (not owner or not owner.ACTIVO or not address or
                (not allow_all and address.casefold() not in allowlist) or
                (owner.ID_INSCRIPCION is not None and owner.ID_POSTULANTE != owner.ID_USUARIO) or
                invalid_deadline):
                final = "ERROR"
            else:
                subject = (owner.ASUNTO if owner.CUERPO else None) or "Aviso de admisiones"
                body = owner.CUERPO or "Tienes una actualización. Inicia sesión en el portal oficial para consultarla."
                try:
                    accepted = send(address, subject, body)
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

