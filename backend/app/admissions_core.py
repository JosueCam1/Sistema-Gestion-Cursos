"""Access and transactional store for the native mil22-m admissions schema."""

from dataclasses import dataclass
import json
from os import environ

from fastapi import Depends, HTTPException, Request
from sqlalchemy import MetaData, Table, create_engine, select, true, update
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError

from .mil22_models import MilLink
from .security import current_user, db_session, user_roles

NATIVE_ROLES = {
    "ADMIN": "administrador",
    "COORDINADOR": "coordinador",
    "TUTOR": "profesor",
    "POSTULANTE": "estudiante",
}
NATIVE_TABLES = (
    "ROLES", "USUARIOS", "POSTULANTES_PERFIL", "DOCUMENTOS_PERSONALES",
    "PARAMETROS_SISTEMA", "PROGRAMAS_MAESTRIA", "CONVOCATORIAS", "REQUISITOS_PROGRAMA",
    "CURSOS_PREPARATORIOS", "ACTIVIDADES_CURSO", "INSCRIPCIONES_CURSO",
    "ASIGNACIONES_TUTOR", "EVIDENCIAS_ENTREGA", "SEGUIMIENTOS_TUTOR",
    "HISTORIAL_TRAZABILIDAD", "NOTIFICACIONES_ENVIADAS", "ALERTAS_RIESGO",
    "BITACORA_AUDITORIA", "PORTAL_ADJUNTOS", "PORTAL_ENVIO",
)


class AdmissionsStore:
    def __init__(self, url):
        self.engine = create_engine(url, pool_pre_ping=True, hide_parameters=True,
                                    isolation_level="SERIALIZABLE")
        try:
            self.metadata = MetaData()
            with self.engine.connect() as conn:
                self.metadata.reflect(conn, only=NATIVE_TABLES, resolve_fks=False)
            self.tables = {name: self.metadata.tables[name] for name in NATIVE_TABLES}
        except Exception:
            self.engine.dispose()
            raise

    @classmethod
    def from_environment(cls):
        url = environ.get("MIL22_NATIVE_DATABASE_URL", "").strip()
        return cls(url) if url else None

    def close(self):
        self.engine.dispose()


@dataclass
class NativeContext:
    conn: Connection
    tables: dict[str, Table]
    actor_id: int
    role: str
    coordinator_program_ids: frozenset[int] | None = None

    def require(self, *roles):
        if self.role not in roles:
            raise HTTPException(403, "Tu rol de admisiones no permite esta acción.")

    def row(self, table, key, value):
        t = self.tables[table]
        return self.conn.execute(select(t).where(t.c[key] == value)).mappings().one_or_none()

    def insert(self, table, values):
        result = self.conn.execute(self.tables[table].insert().values(**values))
        return result.inserted_primary_key[0]

    def update(self, table, key, value, values):
        t = self.tables[table]
        return self.conn.execute(update(t).where(t.c[key] == value).values(**values)).rowcount

    def program_scope(self, program_col=None):
        """Alcance de coordinación: global por defecto o restringido por parámetro COORDINADOR_PROGRAMAS_<ID>."""
        if self.role != "COORDINADOR" or self.coordinator_program_ids is None:
            return true()
        if program_col is None:
            program_col = self.tables["PROGRAMAS_MAESTRIA"].c.ID_PROGRAMA
        if not self.coordinator_program_ids:
            return program_col == -1
        return program_col.in_(self.coordinator_program_ids)

    def enrollment_scope(self, enrollment=None):
        e = enrollment if enrollment is not None else self.tables["INSCRIPCIONES_CURSO"]
        if self.role == "POSTULANTE":
            return e.c.ID_POSTULANTE == self.actor_id
        if self.role == "TUTOR":
            link = self.tables["ASIGNACIONES_TUTOR"]
            return select(link.c.ID_ASIGNACION).where(
                link.c.ID_INSCRIPCION == e.c.ID_INSCRIPCION,
                link.c.ID_TUTOR == self.actor_id,
                link.c.ACTIVO == true(),
            ).exists()
        if self.role == "COORDINADOR" and self.coordinator_program_ids is not None:
            c = self.tables["CURSOS_PREPARATORIOS"]
            v = self.tables["CONVOCATORIAS"]
            return select(c.c.ID_CURSO).select_from(
                c.join(v, v.c.ID_CONVOCATORIA == c.c.ID_CONVOCATORIA)
            ).where(
                c.c.ID_CURSO == e.c.ID_CURSO,
                self.program_scope(v.c.ID_PROGRAMA),
            ).exists()
        return e.c.ID_INSCRIPCION > 0

    def enrollment(self, identifier):
        t = self.tables["INSCRIPCIONES_CURSO"]
        row = self.conn.execute(select(t).where(
            t.c.ID_INSCRIPCION == identifier, self.enrollment_scope(t),
        )).mappings().one_or_none()
        if not row:
            raise HTTPException(404, "Inscripción no disponible.")
        return row

    def log(self, table, identifier, action, details=None):
        self.insert("BITACORA_AUDITORIA", {
            "ID_USUARIO": self.actor_id, "TABLA_AFECTADA": table,
            "REGISTRO_ID": str(identifier), "ACCION": action,
            "DETALLE_JSON": json.dumps(details, ensure_ascii=False, default=str) if details else None,
        })

    def trace(self, enrollment_id, category, description, **native_fields):
        self.insert("HISTORIAL_TRAZABILIDAD", {
            "ID_INSCRIPCION": enrollment_id, "ID_ACTOR": self.actor_id,
            "CATEGORIA_EVENTO": category, "ACCION_REALIZADA": description, **native_fields,
        })

    def queue(self, recipient_id, enrollment_id, event, subject, body=None):
        if enrollment_id is not None:
            row = self.enrollment(enrollment_id)
            if row["ID_POSTULANTE"] != recipient_id:
                raise HTTPException(409, "La notificación no corresponde a la inscripción.")
        self.insert("NOTIFICACIONES_ENVIADAS", {
            "ID_USUARIO": recipient_id, "ID_INSCRIPCION": enrollment_id,
            "TIPO_EVENTO": event, "ASUNTO": subject, "CUERPO": body,
            "ESTADO_ENVIO": "PENDIENTE",
        })


def _resolve_coordinator_programs(conn: Connection, tables: dict[str, Table], actor_id: int) -> frozenset[int] | None:
    """Si existe parámetro COORDINADOR_PROGRAMAS_<ID> o COORDINADOR_ALCANCE=PROGRAMA, filtra por programa; si no, global."""
    params = tables["PARAMETROS_SISTEMA"]
    specific = conn.execute(
        select(params.c.VALOR).where(params.c.CLAVE == f"COORDINADOR_PROGRAMAS_{actor_id}")
    ).scalar_one_or_none()
    if specific is not None:
        ids = {int(x.strip()) for x in specific.split(",") if x.strip().isdigit()}
        return frozenset(ids)
    scope_mode = conn.execute(
        select(params.c.VALOR).where(params.c.CLAVE == "COORDINADOR_ALCANCE")
    ).scalar_one_or_none()
    if scope_mode and scope_mode.strip().upper() == "PROGRAMA":
        return frozenset()
    return None


def store_for(request: Request):
    store = request.app.state.admissions
    if store is None:
        raise HTTPException(404, "Admisiones nativas no están configuradas.")
    return store


def native_actor(request: Request, user=Depends(current_user), db=Depends(db_session)):
    store = store_for(request)
    portal_roles = set(user_roles(db, user.id))
    source_id = db.scalar(select(MilLink.source_id).where(MilLink.entity == "user", MilLink.portal_id == user.id))
    if source_id is None:
        raise HTTPException(403, "Esta cuenta no está vinculada a admisiones.")
    try:
        with store.engine.begin() as conn:
            native, roles = store.tables["USUARIOS"], store.tables["ROLES"]
            row = conn.execute(select(native.c.EMAIL, roles.c.NOMBRE).join(
                roles, native.c.ID_ROL == roles.c.ID_ROL,
            ).where(native.c.ID_USUARIO == source_id, native.c.ACTIVO == true())).one_or_none()
            if not row or (NATIVE_ROLES.get(row.NOMBRE) not in portal_roles
                           or row.EMAIL.casefold().strip() != user.email.casefold().strip()):
                raise HTTPException(403, "La cuenta de admisiones cambió, está suspendida o no corresponde.")
            coord_programs = _resolve_coordinator_programs(conn, store.tables, source_id) if row.NOMBRE == "COORDINADOR" else None
            yield NativeContext(conn, store.tables, source_id, row.NOMBRE, coord_programs)
    except IntegrityError:
        raise HTTPException(409, "El cambio entra en conflicto con un registro de admisiones.") from None
