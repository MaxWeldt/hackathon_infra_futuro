# DUEÑO: Lucas — tick de escalamiento (PLAN.md sección 4)
"""`tick()` recorre los viajes activos y aplica la tabla de la sección 4 según `reloj.ahora()`.

Corre cada TICK_SEGUNDOS reales como tarea asyncio de fondo; el trabajo (DB + servicios) va en un
hilo (`asyncio.to_thread`) para no bloquear los requests. Los ticks nunca se solapan (el loop espera
a que termine uno antes de dormir) y todo cambio va dentro de `viajes.LOCK`.

Protección contra dobles disparos:
- Cada transición exige el estado de origen (`transicionar` no hace nada si ya cambió).
- Los temporizadores se miden desde `estado_desde_ts`, que se reinicia en cada transición.
- El pedido de check-in marca `checkin_pedido_ts` antes de enviar, así no se repite en el próximo tick.
"""
import asyncio
import logging
import time
from datetime import datetime, timedelta

from sqlmodel import Session, select

from backend import config, db, reloj
from backend.models import Estado, Evento, Pescador, Viaje
from backend.servicios import envios, mensajes, viajes

log = logging.getLogger(__name__)

ESTADOS_TICK = [Estado.EN_MAR, Estado.ATRASADO, Estado.LLAMANDO, Estado.ALERTA_CALETA]


def _min(m: float) -> timedelta:
    return timedelta(minutes=m)


def _max_ts(*ts: datetime | None) -> datetime | None:
    vals = [t for t in ts if t is not None]
    return max(vals) if vals else None


def checkin_pendiente(v: Viaje) -> bool:
    """Hay un pedido de check-in sin respuesta (ningún contacto después del pedido)."""
    return v.checkin_pedido_ts is not None and (
        v.ultimo_contacto_ts is None or v.ultimo_contacto_ts < v.checkin_pedido_ts
    )


def _tick_en_mar(s: Session, v: Viaje, ahora: datetime) -> None:
    # Fila 2: check-in pedido sin respuesta tras la gracia → recordatorio + ATRASADO
    if checkin_pendiente(v) and ahora - v.checkin_pedido_ts >= _min(config.GRACIA_CHECKIN_MIN):
        viajes.transicionar(v, Estado.ATRASADO, "check-in sin respuesta", s)
        return
    # Fila 2 (b): ETA + gracia vencida, sin contacto desde entonces → recordatorio + ATRASADO
    limite_eta = v.eta_ts + _min(config.GRACIA_ETA_MIN)
    if ahora >= limite_eta and (v.ultimo_contacto_ts is None or v.ultimo_contacto_ts < limite_eta):
        viajes.transicionar(v, Estado.ATRASADO, "ETA vencida", s)
        return
    # Fila 1: pasó el intervalo desde el último pedido (o el último contacto / la salida) → pedir check-in
    if not checkin_pendiente(v):
        base = _max_ts(v.checkin_pedido_ts, v.ultimo_contacto_ts, v.salida_ts)
        if ahora - base >= _min(v.intervalo_checkin_min or config.INTERVALO_CHECKIN_MIN_DEFAULT):
            v.checkin_pedido_ts = ahora  # se marca ANTES de enviar: no se repite el pedido
            s.add(v)
            texto = mensajes.pedir_checkin(v, *viajes.nombres_de(s, v))
            s.add(Evento(viaje_id=v.id, ts=ahora, tipo="checkin_pedido", detalle_json={"texto": texto}))
            s.commit()
            pescador = s.get(Pescador, v.pescador_id)
            if pescador:
                viajes._mensaje(s, v, pescador.telefono_e164, texto, "pedir_checkin")
                s.commit()


def _tick_viaje(s: Session, v: Viaje, ahora: datetime) -> None:
    estado = viajes._estado(v)
    desde = v.estado_desde_ts or ahora
    if estado == Estado.EN_MAR:
        _tick_en_mar(s, v, ahora)
    elif estado == Estado.ATRASADO and ahora - desde >= _min(config.ATRASADO_A_LLAMADA_MIN):
        viajes.transicionar(v, Estado.LLAMANDO, "atrasado sin respuesta", s)
    elif estado == Estado.LLAMANDO and ahora - desde >= _min(config.ESPERA_RESULTADO_LLAMADA_MIN):
        if envios.es_simulada(v.llamada_id):
            motivo = "llamada simulada: se asume que no contestó"
        elif not v.llamada_id:
            motivo = "llamada no realizada: se asume que no contestó"
        else:
            motivo = "llamada sin resultado"
        viajes.transicionar(v, Estado.ALERTA_CALETA, motivo, s)
    elif estado == Estado.ALERTA_CALETA and ahora - desde >= _min(config.ALERTA_CALETA_A_SAR_MIN):
        viajes.transicionar(v, Estado.ALERTA_SAR, "alerta caleta sin novedades", s)


def tick() -> None:
    """Un paso del escalamiento. Un error en un viaje no detiene a los demás."""
    with viajes.LOCK, Session(db.engine, expire_on_commit=False) as s:
        ahora = reloj.ahora()
        q = select(Viaje).where(Viaje.estado.in_(ESTADOS_TICK), Viaje.fantasma == False)  # noqa: E712
        for v in s.exec(q).all():
            try:
                _tick_viaje(s, v, ahora)
            except Exception:  # noqa: BLE001
                log.exception("tick falló en viaje %s", v.id)
                s.rollback()


# Estado del loop de fondo (lo lee el preflight): tiempos en segundos REALES (time.time()).
ESTADO = {"corriendo": False, "ultimo_tick": None, "ticks": 0, "ultimo_error": None}


async def loop() -> None:
    """Tarea de fondo: tick cada TICK_SEGUNDOS reales, sin bloquear el event loop."""
    ESTADO["corriendo"] = True
    try:
        while True:
            try:
                await asyncio.to_thread(tick)
                ESTADO["ultimo_error"] = None
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                log.exception("tick falló")
                ESTADO["ultimo_error"] = repr(e)
            ESTADO["ultimo_tick"] = time.time()
            ESTADO["ticks"] += 1
            await asyncio.sleep(config.TICK_SEGUNDOS)
    finally:
        ESTADO["corriendo"] = False
