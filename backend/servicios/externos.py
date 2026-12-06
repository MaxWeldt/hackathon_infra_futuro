# DUEÑO: Lucas — blindaje de llamadas externas (Twilio, ElevenLabs, Open-Meteo, Velum)
"""Toda llamada a un servicio externo del núcleo pasa por `llamar()`:

- Timeout duro por servicio (aunque la librería no tenga uno: el cliente de Twilio no trae timeout).
  La llamada corre en un hilo aparte; si vence, el flujo sigue con ErrorExterno (el hilo termina solo).
- Cualquier excepción se convierte en ErrorExterno(servicio, operacion, detalle).
- `registrar()` deja el evento "error_externo" en el viaje (si se conoce) y lo guarda en
  ULTIMOS_ERRORES (lo muestra el preflight), para que una falla nunca pase en silencio.

Los archivos de Max (notificaciones, stt_tts) y de Rafa (riesgo, deriva) no se modifican.
"""
import logging
import threading
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as _Timeout
from datetime import datetime, timezone

from backend import config

log = logging.getLogger(__name__)

TWILIO, ELEVENLABS, OPEN_METEO, VELUM, STT_TTS = "twilio", "elevenlabs", "open_meteo", "velum", "stt_tts"
TELEGRAM = "telegram"
# segundos reales
TIMEOUTS = {TWILIO: 15, ELEVENLABS: 35, OPEN_METEO: 5, VELUM: config.LLM_TIMEOUT_S + 2, STT_TTS: 25, TELEGRAM: 12}

_POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="externo")
ULTIMOS_ERRORES: deque = deque(maxlen=50)
_LOCK = threading.Lock()


MAX_RESPUESTA = 20_000  # caracteres del body de la respuesta que se guardan en error_externo


class ErrorExterno(Exception):
    def __init__(self, servicio: str, operacion: str, detalle: str, http_status: int | None = None,
                 respuesta: str | None = None):
        super().__init__(f"{servicio}.{operacion}: {detalle}")
        self.servicio, self.operacion, self.detalle = servicio, operacion, detalle
        self.http_status, self.respuesta = http_status, respuesta
        self.extra: dict = {}  # p. ej. {"reintento_en_s": 60}


def llamar(servicio: str, operacion: str, fn, *args, timeout: float | None = None, **kwargs):
    """Ejecuta fn con timeout duro. Lanza ErrorExterno si falla o tarda demasiado."""
    limite = timeout if timeout is not None else TIMEOUTS.get(servicio, 15)
    futuro = _POOL.submit(fn, *args, **kwargs)
    try:
        return futuro.result(timeout=limite)
    except _Timeout:
        futuro.cancel()
        raise ErrorExterno(servicio, operacion, f"sin respuesta en {limite:g} s") from None
    except ErrorExterno:
        raise
    except Exception as e:  # noqa: BLE001
        respuesta = getattr(e, "response", None)  # httpx.HTTPStatusError: el body explica la falla (ElevenLabs)
        if respuesta is not None:
            try:
                status, cuerpo = respuesta.status_code, respuesta.text
            except Exception:  # noqa: BLE001
                status, cuerpo = None, None
            if cuerpo is not None:
                raise ErrorExterno(servicio, operacion, f"HTTP {status}: {cuerpo[:300]}", status,
                                   cuerpo[:MAX_RESPUESTA]) from e
        raise ErrorExterno(servicio, operacion, repr(e)[:300]) from e


def detalle_de(e: Exception, servicio: str = "", operacion: str = "") -> dict:
    if isinstance(e, ErrorExterno):
        d = {"servicio": e.servicio, "operacion": e.operacion, "error": e.detalle}
        if e.http_status is not None:
            d["http_status"] = e.http_status
        if e.respuesta is not None:
            d["respuesta"] = e.respuesta  # body completo (p. ej. el JSON de error de ElevenLabs)
        return {**d, **e.extra}
    return {"servicio": servicio, "operacion": operacion, "error": repr(e)[:300]}


def registrar(e: Exception | dict, viaje_id: int | None = None, s=None, servicio: str = "", operacion: str = "",
              **extra) -> dict:
    """Deja constancia de una falla externa. Nunca lanza.

    - s: sesión abierta del llamador (dentro de viajes.LOCK). Se agrega el Evento sin commit.
    - sin s y con viaje_id: abre su propia sesión (no usar si el llamador ya tiene una sesión con escrituras).
    """
    det = dict(e) if isinstance(e, dict) else detalle_de(e, servicio, operacion)
    det.update(extra)
    print(f"[EXTERNO] {det.get('servicio')}.{det.get('operacion')} falló: {det.get('error')} (viaje {viaje_id})")
    with _LOCK:
        ULTIMOS_ERRORES.append({**det, "viaje_id": viaje_id, "ts_real": datetime.now(timezone.utc).isoformat()})
    if viaje_id is None:
        return det
    try:
        from backend.servicios import viajes  # import tardío: viajes usa este módulo

        if s is not None:
            viajes._evento(s, viaje_id, "error_externo", **det)
        else:
            with viajes.LOCK, viajes.sesion() as s2:
                viajes._evento(s2, viaje_id, "error_externo", **det)
                s2.commit()
    except Exception:  # noqa: BLE001
        log.exception("no pude registrar error_externo")
    return det


# Si Open-Meteo Marine no trae oleaje en el punto (celda de costa → nulls), se consulta mar adentro
# (al oeste: en Chile el mar abierto siempre queda al oeste). Millas náuticas extra, en orden.
MAR_ADENTRO_MN = (3, 6)


def _sin_oleaje(r: dict) -> bool:
    return r.get("fuente") == "api" and r.get("max_ola_m") is None


def evaluar_riesgo(lat: float, lon: float, desde, hasta) -> tuple[dict, dict | None]:
    """riesgo.evaluar (Rafa) con 5 s de tope. Si Open-Meteo falla o tarda → fixtures de backend/fixtures/
    y fuente="fixture". Si responde pero sin oleaje en ese punto (nulls), reintenta más mar adentro y deja
    el punto usado en r["punto_consulta"]. Devuelve (riesgo, detalle_del_error | None)."""
    from backend.servicios import riesgo
    from backend.servicios.parser_llm import desplazar

    try:
        r = llamar(OPEN_METEO, "riesgo", riesgo.evaluar, lat, lon, desde, hasta)
        for extra in MAR_ADENTRO_MN:
            if not _sin_oleaje(r):
                break
            lat2, lon2 = desplazar(lat, lon, extra, "O")
            print(f"[riesgo] Open-Meteo sin oleaje en ({lat:.4f},{lon:.4f}); consulto {extra} mn más al oeste")
            r2 = llamar(OPEN_METEO, "riesgo", riesgo.evaluar, lat2, lon2, desde, hasta)
            if r2.get("fuente") == "api":
                r = {**r2, "punto_consulta": {"lat": lat2, "lon": lon2, "mar_adentro_mn": extra}}
        if r.get("fuente") != "fixture":
            return r, None
        error = {"servicio": OPEN_METEO, "operacion": "riesgo", "error": "Open-Meteo falló: se usó el fixture"}
        return r, error
    except ErrorExterno as e:
        error = detalle_de(e)
    try:
        r = riesgo.evaluar(lat, lon, desde, hasta, usar_fixture=True)  # local, sin red
        r["fuente"] = "fixture"
        error["respaldo"] = "fixture"
    except Exception as e2:  # noqa: BLE001
        log.exception("riesgo con fixture también falló")
        r = {"semaforo": None, "razon": "Sin pronóstico disponible", "fuente": "ninguna"}
        error["respaldo"] = f"sin pronóstico ({e2!r})"[:200]
    return r, error
