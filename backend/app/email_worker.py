"""Procesa la cola de correo académico en segundo plano."""
import logging
from time import sleep

from sqlalchemy.orm import Session

from .academic_email import enqueue_deadlines, process_pending, transport
from .db import database_engine
from .whatsapp_pilot import pilot_today


def main():
    logging.basicConfig(level=logging.INFO)
    mode, send = transport()
    engine = database_engine()
    try:
        while True:
            try:
                with Session(engine) as db:
                    queued = enqueue_deadlines(db, pilot_today())
                    outcomes = process_pending(db, send)
                if queued or outcomes:
                    logging.info("Correo %s, nuevos recordatorios %d, estados %s", mode, queued, outcomes)
            except Exception:
                logging.exception("Falló el procesamiento de la cola de correo.")
            sleep(30)
    except KeyboardInterrupt:
        pass
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
