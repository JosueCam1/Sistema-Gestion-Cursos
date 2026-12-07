"""Read native admissions for a verified portal member, never a stale projection."""
from datetime import datetime, timedelta, timezone
import logging

from sqlalchemy import and_, select, true
from sqlalchemy.exc import SQLAlchemyError

from .mil22_models import MilLink
from .models import User

logger = logging.getLogger(__name__)


def is_native_account(db, store, portal_id):
    return bool(store is not None and db.scalar(select(MilLink.source_id).where(
        MilLink.entity == "user", MilLink.portal_id == portal_id)) is not None)


def native_reply(db, store, portal_id, option):
    """None means this person uses the original portal. A native error never falls back."""
    if store is None:
        return None
    source_id = db.scalar(select(MilLink.source_id).where(MilLink.entity == "user", MilLink.portal_id == portal_id))
    if source_id is None:
        return None
    portal = db.get(User, portal_id)
    t = store.tables
    user, role = t["USUARIOS"], t["ROLES"]
    try:
        with store.engine.connect() as conn:
            email = conn.scalar(select(user.c.EMAIL).join(role, role.c.ID_ROL == user.c.ID_ROL).where(
                user.c.ID_USUARIO == source_id, user.c.ACTIVO == true(), role.c.NOMBRE == "POSTULANTE"))
            if not portal or not email or email.strip().casefold() != portal.email.strip().casefold():
                return "No puedo verificar tu acceso a admisiones. Contacta a coordinación desde el portal."
            e, c = t["INSCRIPCIONES_CURSO"], t["CURSOS_PREPARATORIOS"]
            if option == "estado":
                q = (select(c.c.NOMBRE, e.c.ESTADO_PROCESO)
                    .select_from(e.join(c, c.c.ID_CURSO == e.c.ID_CURSO))
                    .where(e.c.ID_POSTULANTE == source_id).order_by(c.c.NOMBRE).limit(8))
                return ("\n".join(f"{title}: {status.replace('_', ' ').lower()}." for title, status in conn.execute(q))
                        or "Todavía no tienes una inscripción. Consulta las convocatorias en Admisiones.")
            if option == "tutor":
                link = t["ASIGNACIONES_TUTOR"]
                q = (select(c.c.NOMBRE, user.c.NOMBRES, user.c.APELLIDOS)
                    .select_from(e.join(c, c.c.ID_CURSO == e.c.ID_CURSO)
                        .join(link, link.c.ID_INSCRIPCION == e.c.ID_INSCRIPCION)
                        .join(user, user.c.ID_USUARIO == link.c.ID_TUTOR)
                        .join(role, role.c.ID_ROL == user.c.ID_ROL))
                    .where(e.c.ID_POSTULANTE == source_id, e.c.ESTADO_PROCESO != "RETIRADO",
                           link.c.ACTIVO == true(), user.c.ACTIVO == true(), role.c.NOMBRE == "TUTOR")
                    .order_by(c.c.NOMBRE, user.c.NOMBRES).limit(8))
                return ("\n".join(f"{title}: {first} {last}." for title, first, last in conn.execute(q))
                        or "Todavía no tienes tutor asignado en admisiones.")
            if option in ("pendientes", "plazos"):
                a, v, p = t["ACTIVIDADES_CURSO"], t["EVIDENCIAS_ENTREGA"], t["CONVOCATORIAS"]
                local_day = datetime.now(timezone(timedelta(hours=-5))).date()
                q = (select(c.c.NOMBRE, a.c.TITULO, a.c.FECHA_LIMITE)
                    .select_from(e.join(c, c.c.ID_CURSO == e.c.ID_CURSO)
                        .join(a, a.c.ID_CURSO == c.c.ID_CURSO).join(p, p.c.ID_CONVOCATORIA == c.c.ID_CONVOCATORIA))
                    .where(e.c.ID_POSTULANTE == source_id, e.c.ESTADO_PROCESO == "EN_CURSO", c.c.ACTIVO == true(),
                           c.c.FECHA_LIMITE >= local_day, a.c.FECHA_LIMITE >= local_day,
                           p.c.ESTADO != "BORRADOR", ~select(v.c.ID_EVIDENCIA).where(and_(
                               v.c.ID_ACTIVIDAD == a.c.ID_ACTIVIDAD, v.c.ID_INSCRIPCION == e.c.ID_INSCRIPCION,
                               v.c.ESTADO_REVISION.in_(("PENDIENTE", "APROBADA")))).exists())
                    .order_by(a.c.FECHA_LIMITE, a.c.ID_ACTIVIDAD).limit(8))
                return ("\n".join(f"{course}: {title} · {deadline:%d/%m/%Y} (Ecuador)" for course, title, deadline in conn.execute(q))
                        or "No tienes evidencias pendientes con un plazo próximo.")
            if option == "avisos":
                n = t["NOTIFICACIONES_ENVIADAS"]
                q = select(n.c.ASUNTO).where(n.c.ID_USUARIO == source_id).order_by(n.c.ID_NOTIFICACION.desc()).limit(5)
                titles = conn.scalars(q).all()
                return "\n".join(titles) + "\nConsulta el detalle en Admisiones." if titles else "No tienes avisos recientes."
            return "En Admisiones puedes consultar convocatorias y requisitos. Escribe 1 para pendientes, 2 para plazos, 3 para tutor, 4 para avisos o 5 para el estado de tu inscripción."
    except SQLAlchemyError:
        logger.warning("No se pudo consultar admisiones nativas desde NORA.")
        return "No pude consultar admisiones en este momento. Inténtalo luego."
