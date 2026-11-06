"""Worker de facturacion electronica: reintenta lo pendiente y recupera lo atascado.

Es un proceso APARTE de la API, del mismo proyecto, que no escucha ningun puerto (se comunica con la API
solo por la base de datos). Se ejecuta con:

    venv\\Scripts\\python.exe -m app.core.Facturaelectronica.worker

En el VPS se declara como un servicio mas (systemd, Docker o el supervisor que se use), junto a la API.
Para desarrollar sin un segundo terminal existe el modo embebido (`FE_WORKER_EMBEBIDO=1`), que lo corre
como un hilo dentro de la API (ver app/main.py).

Variables de entorno: FE_WORKER_INTERVALO (segundos entre ciclos, 10), FE_WORKER_LOTE (facturas por ciclo, 20).
"""
import logging
import os
import signal
import socket
import threading
from typing import Tuple

from sqlalchemy import text

import app.main  # noqa: F401  (registra todos los modelos, igual que en los scripts)
from app.database import SessionLocal
from . import emision

log = logging.getLogger("facturaelectronica.worker")

PROCESO = "worker"


def _latido(procesadas: int) -> None:
    """La API no habla con el worker por HTTP: sabe que esta vivo por esta fila."""
    with SessionLocal() as s:
        s.execute(text("""
            INSERT INTO t_fe_latido (proceso, ultimo_ciclo, procesadas, host, pid)
            VALUES (:proceso, now(), :procesadas, :host, :pid)
            ON CONFLICT (proceso) DO UPDATE
                SET ultimo_ciclo = now(), procesadas = EXCLUDED.procesadas, host = EXCLUDED.host, pid = EXCLUDED.pid
        """), {"proceso": PROCESO, "procesadas": procesadas, "host": socket.gethostname(), "pid": os.getpid()})
        s.commit()


def correr(detener: threading.Event) -> None:
    intervalo = float(os.getenv("FE_WORKER_INTERVALO", "10"))
    lote = int(os.getenv("FE_WORKER_LOTE", str(emision.LOTE)))
    log.info("Worker de facturación electrónica iniciado (ciclo cada %ss, lote de %s)", intervalo, lote)
    while not detener.is_set():
        procesadas = 0
        try:
            procesadas = emision.ejecutar_ciclo(lote)
        except Exception:                  # el ciclo nunca debe matar al worker
            log.exception("Fallo un ciclo del worker de facturación electrónica")
        try:
            _latido(procesadas)
        except Exception:
            log.exception("No se pudo escribir el latido del worker")
        detener.wait(intervalo)
    log.info("Worker de facturación electrónica detenido")


def iniciar_en_hilo() -> Tuple[threading.Thread, threading.Event]:
    """Modo embebido (solo desarrollo): el worker como hilo de la API."""
    detener = threading.Event()
    hilo = threading.Thread(target=correr, args=(detener,), name="fe-worker", daemon=True)
    hilo.start()
    return hilo, detener


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    detener = threading.Event()
    for senal in (signal.SIGINT, signal.SIGTERM):
        signal.signal(senal, lambda *_: detener.set())     # termina el envio en curso y sale
    correr(detener)


if __name__ == "__main__":
    main()
