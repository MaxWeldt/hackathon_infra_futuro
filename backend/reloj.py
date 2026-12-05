import time
from datetime import datetime, timedelta

from backend import config

_inicio_sim = datetime.now()
_inicio_real = time.time()


def ahora() -> datetime:
    """Única fuente de 'ahora' en el backend."""
    return _inicio_sim + timedelta(seconds=(time.time() - _inicio_real) * config.DEMO_SPEED)


def reset(inicio_sim: datetime | None = None) -> None:
    global _inicio_sim, _inicio_real
    _inicio_sim = inicio_sim or datetime.now()
    _inicio_real = time.time()
