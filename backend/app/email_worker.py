"""Procesa las colas de correo institucional desde un único trabajador."""
import logging
from os import environ
from time import sleep

from sqlalchemy.orm import Session

from .academic_email import SMTPConfig, enqueue_deadlines, process_pending, transport
from .admissions_core import AdmissionsStore
from . import admissions_notices
from .db import database_engine
from .whatsapp_pilot import pilot_today


def process_cycle(engine, store, send, native_enabled=False, settings=None):
    today = pilot_today()
    with Session(engine) as db:
        academic = {"queued": enqueue_deadlines(db, today), "processed": process_pending(db, send, store)}
    native = None
    if native_enabled:
        with store.engine.begin() as conn:
            queued = admissions_notices.enqueue_deadlines(conn, store.tables, today)
        native = {"queued": queued, "processed": admissions_notices.process(
            store, settings.allowlist if settings else frozenset(), send,
            allow_all=settings.allow_all if settings else False)}
    return academic, native


def main():
    logging.basicConfig(level=logging.INFO)
    if environ.get("ACADEMIC_EMAIL_ENABLED") != "true":
        raise SystemExit("Activa ACADEMIC_EMAIL_ENABLED para iniciar el trabajador de correo.")
    mode, send = transport()
    settings = SMTPConfig.from_environment() if mode == "smtp" else None
    native_enabled = environ.get("ACADEMIC_EMAIL_NATIVE_ENABLED") == "true"
    store = AdmissionsStore.from_environment()
    if native_enabled and store is None:
        raise SystemExit("Configura MIL22_NATIVE_DATABASE_URL para procesar los avisos de admisiones.")
    engine = database_engine()
    try:
        while True:
            try:
                academic, native = process_cycle(engine, store, send, native_enabled, settings)
                for channel, batch in (("Académico", academic), ("Admisiones", native)):
                    if batch and (batch["queued"] or batch["processed"]):
                        logging.info("Correo %s (%s), nuevos %d, estados %s",
                                     channel, mode, batch["queued"], batch["processed"])
            except Exception as error:
                # Provider/DB exceptions may include addresses or credentials.
                logging.error("Falló el procesamiento de correo (%s).", type(error).__name__)
            sleep(30)
    except KeyboardInterrupt:
        pass
    finally:
        engine.dispose()
        if store is not None:
            store.close()


if __name__ == "__main__":
    main()
