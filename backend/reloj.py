import time
from datetime import datetime, timedelta, timezone

from backend import config

_inicio_sim = datetime.now(timezone.utc)
_inicio_real = time.time()


def ahora() -> datetime:
    """Única fuente de 'ahora' en el backend."""
    return _inicio_sim + timedelta(
        seconds=(time.time() - _inicio_real) * config.DEMO_SPEED
    )


def reset(inicio_sim: datetime | None = None) -> None:
    global _inicio_sim, _inicio_real

    inicio = inicio_sim or datetime.now(timezone.utc)
    if inicio.tzinfo is None or inicio.utcoffset() is None:
        raise ValueError("inicio_sim debe incluir zona horaria")
    _inicio_sim = inicio.astimezone(timezone.utc)
    _inicio_real = time.time()