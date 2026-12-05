import time
from datetime import datetime, timedelta

from backend import config

_inicio_sim = datetime.now().astimezone()  # con zona horaria local (Chile)
_inicio_real = time.time()


def ahora() -> datetime:
    """Única fuente de 'ahora' en el backend (datetime con zona horaria)."""
    return _inicio_sim + timedelta(seconds=(time.time() - _inicio_real) * config.DEMO_SPEED)


def reset(inicio_sim: datetime | None = None) -> None:
    global _inicio_sim, _inicio_real
    if inicio_sim is not None and inicio_sim.tzinfo is None:
        inicio_sim = inicio_sim.astimezone()  # naive → hora local
    _inicio_sim = inicio_sim or datetime.now().astimezone()
    _inicio_real = time.time()
