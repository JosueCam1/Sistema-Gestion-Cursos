"""Read the mil22-m SQL Server schema and reconcile the portal in one transaction."""
import argparse
import json
import re
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from os import environ
from secrets import token_urlsafe

from email_validator import EmailNotValidError, validate_email
from sqlalchemy import create_engine, delete, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .academic import sync_reminder
from .academic_models import AcademicItem
from .db import database_engine
from .mil22_models import MilActivity, MilCourse, MilEnrollment, MilEvidence, MilLink, MilSource, MilTutor
from .models import LoginSession, Program, User, UserRole
from .programs import ProgramInput
from .security import password_hasher
from .whatsapp_models import PilotEnrollment, PilotSection

ROLE_MAP = {"ADMIN": "administrador", "COORDINADOR": "coordinador", "TUTOR": "profesor", "POSTULANTE": "estudiante"}
LOCAL_ZONE = timezone(timedelta(hours=-5))
QUERIES = {
    "users": """SELECT u.ID_USUARIO AS id, r.NOMBRE AS role, u.EMAIL AS email,
               u.NOMBRES AS first_name, u.APELLIDOS AS last_name, u.ACTIVO AS active
               FROM USUARIOS u JOIN ROLES r ON r.ID_ROL=u.ID_ROL""",
    "programs": "SELECT ID_PROGRAMA AS id,CODIGO AS code,NOMBRE AS name,ACTIVO AS active FROM PROGRAMAS_MAESTRIA",
    "courses": """SELECT c.ID_CURSO AS id,c.CODIGO AS code,c.NOMBRE AS name,c.FECHA_LIMITE AS deadline,
                 c.ACTIVO AS active,v.ID_CONVOCATORIA AS call_id,v.NOMBRE AS call_name,v.ESTADO AS call_status,
                 v.ID_PROGRAMA AS program_id FROM CURSOS_PREPARATORIOS c
                 JOIN CONVOCATORIAS v ON v.ID_CONVOCATORIA=c.ID_CONVOCATORIA""",
    "requirements": """SELECT ID_CONVOCATORIA AS call_id,DESCRIPCION AS description,OBLIGATORIO AS required
                       FROM REQUISITOS_PROGRAMA ORDER BY ID_REQUISITO""",
    "enrollments": """SELECT e.ID_INSCRIPCION AS id,e.ID_CURSO AS course_id,e.ID_POSTULANTE AS student_id,
                     e.ESTADO_PROCESO AS status,e.NIVEL_RIESGO AS risk,e.PORCENTAJE_AVANCE AS progress,
                     e.CALIFICACION_ACTUAL AS grade,
                     (SELECT COUNT(*) FROM ALERTAS_RIESGO a
                      WHERE a.ID_INSCRIPCION=e.ID_INSCRIPCION AND a.RESUELTA=0) AS open_alerts,
                     (SELECT MAX(s.FECHA_CONTACTO) FROM SEGUIMIENTOS_TUTOR s
                      WHERE s.ID_INSCRIPCION=e.ID_INSCRIPCION) AS latest_contact
                     FROM INSCRIPCIONES_CURSO e""",
    "tutors": """SELECT ID_INSCRIPCION AS enrollment_id,ID_TUTOR AS tutor_id
               FROM ASIGNACIONES_TUTOR WHERE ACTIVO=1""",
    "evidence": """SELECT ID_EVIDENCIA AS id,ID_INSCRIPCION AS enrollment_id,ID_ACTIVIDAD AS activity_id,
                   ESTADO_REVISION AS status,CALIFICACION AS grade
                   FROM EVIDENCIAS_ENTREGA ORDER BY FECHA_CARGA, ID_EVIDENCIA""",
    "activities": """SELECT ID_ACTIVIDAD AS id,ID_CURSO AS course_id,TITULO AS title,
                   DESCRIPCION AS body,TIPO AS kind,FECHA_LIMITE AS deadline,
                   PONDERACION AS weight, REQUIERE_PDF AS requires_pdf FROM ACTIVIDADES_CURSO""",
}


def read_snapshot(connection):
    return {name: [dict(row) for row in connection.execute(text(query)).mappings()]
            for name, query in QUERIES.items()}


def source_date(value):
    return value if isinstance(value, date) else date.fromisoformat(value)


def fit(value, limit, label):
    value = str(value or "").strip()
    if not value or len(value) > limit:
        raise ValueError(f"El campo {label} supera los límites del portal o está vacío.")
    return value


def sync(db, snapshot, label, actor_id):
    """Requires an exclusive maintenance window for the destination; caller owns commit."""
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", label):
        raise ValueError("Usa una etiqueta estable para la base fuente.")
    anchor = db.get(MilSource, 1)
    if anchor and anchor.label != label:
        raise ValueError("Este portal ya está vinculado a otra fuente.")
    if not anchor:
        db.add(MilSource(key=1, label=label))
    actor = db.get(User, actor_id)
    if (not actor or not actor.active or not db.get(UserRole, (actor_id, "administrador"))
            or db.scalar(select(MilLink.source_id).where(MilLink.entity == "user", MilLink.portal_id == actor_id)) is not None):
        raise ValueError("Indica un administrador local activo que no provenga de la importación.")

    def mapped(entity, source_id, model, factory):
        link = db.get(MilLink, (entity, source_id))
        if link:
            row = db.get(model, link.portal_id)
            if row is None:
                raise ValueError(f"Falta un registro local ya vinculado ({entity} #{source_id}).")
            return row
        row = factory()
        db.add(row)
        db.flush()
        db.add(MilLink(entity=entity, source_id=source_id, portal_id=row.id))
        db.flush()
        return row

    counts = Counter()
    users, roles, programs, courses, visible, by_enrollment = {}, {}, {}, {}, {}, {}
    pending_removed = {link.source_id: link.portal_id for link in db.scalars(
        select(MilLink).where(MilLink.entity == "user"))}
    for src in snapshot["users"]:
        source_id, role = src["id"], ROLE_MAP.get(src["role"])
        if role is None:
            counts["roles_no_importados"] += 1
            continue
        try:
            email = validate_email(src["email"].strip(), check_deliverability=False).normalized.lower()
        except EmailNotValidError as exc:
            raise ValueError(f"El usuario fuente #{source_id} no tiene un correo admitido.") from exc
        name = fit(" ".join((src["first_name"], src["last_name"])), 160, f"nombre del usuario #{source_id}")
        def new_user():
            if db.scalar(select(User.id).where(User.email == email)) is not None:
                raise ValueError(f"El usuario fuente #{source_id} coincide con un correo local. Resuelve el vínculo antes de importar.")
            # Never read credentials from the source. Provision access through admin reset.
            return User(name=name, email=email, password_hash=password_hasher.hash(token_urlsafe(32)), active=bool(src["active"]))
        row = mapped("user", source_id, User, new_user)
        other = db.scalar(select(User.id).where(User.email == email, User.id != row.id))
        if other is not None:
            raise ValueError(f"El nuevo correo del usuario fuente #{source_id} ya está en uso.")
        current_roles = set(db.scalars(select(UserRole.role).where(UserRole.user_id == row.id)))
        if current_roles and current_roles != {role}:
            row.active = False
            db.execute(delete(LoginSession).where(LoginSession.user_id == row.id))
            counts["cambios_de_rol_bloqueados"] += 1
            continue
        reactivation = row.email != email or not src["active"]
        row.name, row.email, row.active = name, email, bool(src["active"])
        if reactivation:
            db.execute(delete(LoginSession).where(LoginSession.user_id == row.id))
        if not current_roles:
            db.add(UserRole(user_id=row.id, role=role))
        users[source_id], roles[source_id] = row, role
        pending_removed.pop(source_id, None)
        counts["usuarios"] += 1
    for portal_id in pending_removed.values():
        removed = db.get(User, portal_id)
        if removed:
            removed.active = False
            db.execute(delete(LoginSession).where(LoginSession.user_id == portal_id))

    for src in snapshot["programs"]:
        try:
            data = ProgramInput(code=src["code"], name=src["name"])
        except ValueError as exc:
            raise ValueError(f"El programa fuente #{src['id']} no cumple el formato del portal.") from exc
        def new_program():
            if db.scalar(select(Program.id).where(Program.code == data.code)) is not None:
                raise ValueError(f"El código del programa fuente #{src['id']} ya está en uso en el portal.")
            return Program(code=data.code, name=data.name, description="")
        row = mapped("program", src["id"], Program, new_program)
        row.code, row.name, row.active = data.code, data.name, bool(src["active"])
        programs[src["id"]] = row
        counts["programas"] += 1

    requirements = defaultdict(list)
    for row in snapshot["requirements"]:
        requirements[row["call_id"]].append({"description": row["description"], "required": bool(row["required"])})

    for src in snapshot["courses"]:
        # Original schema has no parallels. This stable label is an internal portal key, not an invented source parallel.
        name = fit(src["name"], 100, f"nombre del curso #{src['id']}")
        key = f"M-{src['id']}"
        call = fit(src["call_name"], 120, f"convocatoria del curso #{src['id']}")
        term = call if len(call) <= 40 else f"Convocatoria {src['call_id']}"
        row = mapped("course", src["id"], PilotSection,
                     lambda: PilotSection(subject=name, section=key, term=term, tutor="Por asignar"))
        row.subject, row.section, row.term = name, key, term
        program = programs[src["program_id"]]
        db.merge(MilCourse(section_id=row.id, program_id=program.id, source_call_id=src["call_id"],
                           code=src["code"], call_name=call, deadline=source_date(src["deadline"]),
                           requirements=json.dumps(requirements[src["call_id"]], ensure_ascii=False)))
        courses[src["id"]] = row
        visible[row.id] = bool(src["active"] and src["call_status"] == "ACTIVA" and program.active)
        counts["cursos"] += 1

    # Rebuild only the links previously managed by the bridge, never erase unrelated portal records.
    current = list(db.scalars(select(MilEnrollment)))
    for old in current:
        member = db.get(PilotEnrollment, (old.section_id, old.user_id))
        if member:
            db.delete(member)
        db.delete(old)
    for old in db.scalars(select(MilTutor)):
        db.delete(old)
    db.flush()
    for src in snapshot["enrollments"]:
        user = users.get(src["student_id"])
        course = courses.get(src["course_id"])
        if not user or not course or roles.get(src["student_id"]) != "estudiante":
            counts["inscripciones_omitidas"] += 1
            continue
        db.add(MilEnrollment(section_id=course.id, user_id=user.id, source_id=src["id"],
                             status=src["status"], risk=src["risk"], progress=src["progress"], grade=src["grade"],
                             open_alerts=src["open_alerts"],
                             latest_contact=source_date(src["latest_contact"]) if src["latest_contact"] else None))
        by_enrollment[src["id"]] = course.id, user.id
        enabled = visible[course.id] and user.active and src["status"] != "RETIRADO"
        member = db.get(PilotEnrollment, (course.id, user.id))
        if enabled and not member:
            db.add(PilotEnrollment(section_id=course.id, user_id=user.id))
        elif not enabled and member:
            db.delete(member)
        counts["inscripciones" if enabled else "inscripciones_sin_acceso"] += 1
    dupe = set()
    for src in snapshot["tutors"]:
        tutor = users.get(src["tutor_id"])
        enrollment = by_enrollment.get(src["enrollment_id"])
        if not (tutor and tutor.active and roles.get(src["tutor_id"]) == "profesor" and enrollment):
            continue
        key = (*enrollment, tutor.id)
        if key not in dupe:
            db.add(MilTutor(section_id=key[0], student_id=key[1], tutor_id=key[2]))
            counts["tutorias"] += 1
            dupe.add(key)

    incoming, activities = set(), {}
    for src in snapshot["activities"]:
        course = courses[src["course_id"]]
        timestamp = int(datetime.combine(source_date(src["deadline"]), time(23, 59, 59), LOCAL_ZONE).timestamp())
        title = fit(src["title"], 160, f"título de la actividad #{src['id']}")
        body = str(src["body"] or "")
        kind = "actividad" if src["kind"] == "ACTIVIDAD" else "evaluacion"
        row = mapped("activity", src["id"], AcademicItem, lambda: AcademicItem(
            section_id=course.id, author_id=actor_id, title=title, body=body, kind=kind,
            starts_at=timestamp, published=False))
        if row.section_id != course.id:
            raise ValueError(f"La actividad fuente #{src['id']} cambió de curso; revisa entregas antes de moverla.")
        row.title, row.body, row.kind, row.starts_at = title, body, kind, timestamp
        row.published = visible[course.id] and not row.deleted
        db.merge(MilActivity(item_id=row.id, source_type=src["kind"], weight=src["weight"],
                            requires_pdf=bool(src["requires_pdf"])))
        sync_reminder(db, row)
        incoming.add(src["id"])
        activities[src["id"]] = row
        counts["actividades"] += 1
    for link in db.scalars(select(MilLink).where(MilLink.entity == "activity")):
        if link.source_id not in incoming:
            item = db.get(AcademicItem, link.portal_id)
            if item:
                item.published = False
                sync_reminder(db, item)
    db.execute(delete(MilEvidence))
    latest = {}
    for src in snapshot["evidence"]:
        item, enrolled = activities.get(src["activity_id"]), by_enrollment.get(src["enrollment_id"])
        if item and enrolled and item.section_id == enrolled[0]:
            latest[item.id, enrolled[1]] = src
        else:
            counts["evidencias_no_vinculadas"] += 1
    for (item_id, user_id), src in latest.items():
        db.add(MilEvidence(item_id=item_id, user_id=user_id, source_id=src["id"],
                           status=src["status"], grade=src["grade"]))
        counts["evidencias"] += 1
    db.flush()
    return dict(sorted(counts.items()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-label", required=True)
    parser.add_argument("--author-id", required=True, type=int)
    parser.add_argument("--apply", action="store_true", help="Persiste en la base del portal. Sin esta opción, revierte.")
    args = parser.parse_args()
    # Separate databases avoid collisions with ROLES/roles on SQL Server. The source account needs SELECT only.
    source = create_engine(environ["MIL22_SOURCE_DATABASE_URL"], hide_parameters=True)
    destination = database_engine()
    try:
        if source.url.get_backend_name() != "mssql" or destination.url.get_backend_name() != "mssql":
            parser.error("El comando requiere dos bases SQL Server; SQLite se usa solo en las pruebas automatizadas.")
        if (source.url.host, source.url.port, source.url.database) == (
                destination.url.host, destination.url.port, destination.url.database):
            parser.error("Usa bases separadas para el esquema fuente y el portal.")
        with source.connect().execution_options(isolation_level="SERIALIZABLE") as connection, connection.begin():
            snapshot = read_snapshot(connection)
        with Session(destination) as db:
            result = sync(db, snapshot, args.source_label, args.author_id)
            if args.apply:
                db.commit()
            else:
                db.rollback()
        print(json.dumps({"aplicado": args.apply, **result}, ensure_ascii=False))
    except ValueError as exc:
        parser.exit(2, f"Importación no aplicada: {exc}\n")
    except SQLAlchemyError:
        parser.exit(2, "Importación no aplicada: revisa conexión, permisos, migración o restricciones de integridad.\n")
    finally:
        source.dispose()
        destination.dispose()


if __name__ == "__main__":
    main()
