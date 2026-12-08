"""Ejecutor de recordatorios del piloto."""
import argparse
import logging
from os import environ
from time import sleep

from sqlalchemy.orm import Session

from .admissions_core import AdmissionsStore
from .db import database_engine
from .whatsapp_cloud import CloudSettings, dispatch
from .whatsapp_pilot import enqueue_reminders, simulate_dispatch

logger = logging.getLogger(__name__)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--watch", action="store_true", help="Ejecutar cada 30 segundos")
    args = parser.parse_args()
    if environ.get("WHATSAPP_PILOT_ENABLED") != "true":
        parser.error("Activa WHATSAPP_PILOT_ENABLED en la configuración del piloto.")
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    cloud = CloudSettings.from_env()
    if cloud and not cloud.template:
        parser.error("Configura una plantilla de WhatsApp aprobada para enviar recordatorios.")
    engine = database_engine()
    admissions = None
    try:
        if cloud:
            admissions = AdmissionsStore.from_environment()
        while True:
            if cloud and not cloud.active():
                logger.info("Cloud API fuera de la ventana del piloto.")
                break
            try:
                with Session(engine) as db:
                    queued = enqueue_reminders(db, bool(cloud and cloud.registered_only))
                    sent = dispatch(db, cloud, admissions) if cloud else simulate_dispatch(db)
                if queued or sent or not args.watch:
                    logger.info("Nuevos avisos: %d. Procesados por el transporte: %d.", queued, sent)
            except Exception:
                if not args.watch:
                    raise
                logger.exception("La pasada falló. Se volverá a intentar en 30 segundos.")
            if not args.watch:
                break
            sleep(30)
    except KeyboardInterrupt:
        return
    finally:
        engine.dispose()
        if admissions is not None:
            admissions.close()


if __name__ == "__main__":
    main()
