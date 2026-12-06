import threading
import time
from datetime import datetime, timedelta, timezone

from backend import config

_inicio_sim = datetime.now(timezone.utc)
_inicio_real = time.time()
_LOCK = threading.RLock()  # ahora() lee los dos anclajes juntos


def ahora() -> datetime:
    with _LOCK:
        return _inicio_sim + timedelta(
            seconds=(time.time() - _inicio_real) * config.DEMO_SPEED
        )


def zona_horaria():
    """Zona horaria de Chile (config.ZONA_HORARIA). Sin tzdata: UTC-3 fijo (horario de verano)."""
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo(config.ZONA_HORARIA)
    except Exception:  # noqa: BLE001
        return timezone(timedelta(hours=-3))


def aware(dt: datetime | None) -> datetime | None:
    """Garantiza zona horaria. Una fecha sin zona se interpreta como HORA DE CHILE
    (es lo que manda una persona o el dashboard: "2026-12-05T08:00")."""
    if dt is None:
        return None
    if dt.tzinfo is None or dt.utcoffset() is None:
        return dt.replace(tzinfo=zona_horaria())
    return dt


def a_local(dt: datetime | None) -> datetime | None:
    """Fecha en hora de Chile (para mostrar)."""
    return aware(dt).astimezone(zona_horaria()) if dt is not None else None


def reset(inicio_sim: datetime | None = None) -> None:
    global _inicio_sim, _inicio_real

    inicio = inicio_sim or datetime.now(timezone.utc)
    if inicio.tzinfo is None or inicio.utcoffset() is None:
        raise ValueError("inicio_sim debe incluir zona horaria")
    with _LOCK:
        _inicio_sim = inicio.astimezone(timezone.utc)
        _inicio_real = time.time()


def inicio_demo() -> datetime:
    """Hora de partida de la demo: HOY (fecha real en Chile) a las 10:00 hora de Chile."""
    hoy = datetime.now(zona_horaria()).date()
    return datetime(hoy.year, hoy.month, hoy.day, 10, 0, tzinfo=zona_horaria())


def avanzar(minutos: float) -> datetime:
    """Adelanta el reloj simulado N minutos (sin cambiar la velocidad). Devuelve la nueva hora."""
    global _inicio_sim
    with _LOCK:
        _inicio_sim += timedelta(minutes=minutos)
    return ahora()


def fijar_velocidad(x: float) -> datetime:
    """Cambia DEMO_SPEED en caliente SIN saltos: la hora simulada sigue desde donde estaba."""
    global _inicio_sim, _inicio_real
    if x <= 0:
        raise ValueError("la velocidad debe ser > 0")
    with _LOCK:
        _inicio_sim, _inicio_real = ahora(), time.time()  # re-ancla con la velocidad anterior
        config.DEMO_SPEED = float(x)
    return ahora()