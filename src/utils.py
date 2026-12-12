"""Funciones auxiliares compartidas: logging y reintentos con backoff."""
import logging
import random
import time
from typing import Callable, TypeVar

T = TypeVar("T")

log = logging.getLogger("boca")


def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-7s | %(message)s",
        datefmt="%H:%M:%S",
    )
    # Las librerías de Google/HTTP son muy charlatanas; las silenciamos un poco.
    for noisy in ("httpx", "googleapiclient", "google_genai", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def retry(
    fn: Callable[[], T],
    *,
    what: str,
    attempts: int = 3,
    base_delay: float = 2.0,
    retry_on: tuple = (Exception,),
) -> T:
    """
    Ejecuta fn() y, si falla, la reintenta esperando cada vez más
    (2 s, 4 s, 8 s... + un poco de azar). Si se agotan los intentos,
    vuelve a lanzar el último error.
    """
    for i in range(1, attempts + 1):
        try:
            return fn()
        except retry_on as e:  # noqa: PERF203
            if i == attempts:
                raise
            wait = base_delay * 2 ** (i - 1) + random.uniform(0, 1)
            log.warning("%s falló (intento %d/%d): %s. Reintento en %.1f s",
                        what, i, attempts, e, wait)
            time.sleep(wait)
    raise RuntimeError("inalcanzable")


class PipelineError(Exception):
    """Error 'entendible' que corta el pipeline con un mensaje claro."""
