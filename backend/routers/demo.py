# DUEÑO: Lucas — botones de la demo (contrato 8.5)
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlmodel import Session, select

from backend import config, db, reloj
from backend.models import Estado, Evento, Pescador, Viaje
from backend.seed import seed
from backend.seguridad import para_publico, solo_local
from backend.servicios import cuota, preflight, scheduler, viajes

router = APIRouter(prefix="/api/demo")  # todo POST: solo desde el PC (seguridad.solo_local)


def _no_en_piloto(que: str) -> None:
    """En MODO_PILOTO el reloj es real y la base tiene datos reales: los controles de demo no existen."""
    if config.MODO_PILOTO:
        raise HTTPException(409, f"MODO_PILOTO=true: {que} está deshabilitado (reloj real, datos reales)")


def _chats_telegram() -> dict[str, int]:
    try:
        with Session(db.engine) as s:
            return {p.telefono_e164: p.telegram_chat_id
                    for p in s.exec(select(Pescador).where(Pescador.telegram_chat_id.is_not(None))).all()}
    except Exception:  # noqa: BLE001 — DB vacía o con el esquema anterior: no hay chats que conservar
        return {}


@router.post("/reset", dependencies=[Depends(solo_local)])
def reset():
    """Estado inicial SIEMPRE igual (determinista): DB re-sembrada (solo viajes fantasma, sin viajes
    reales abiertos), reloj a las 10:00 hora de Chile de hoy y sin borradores de zarpe en memoria.
    No toca DEMO_SPEED ni el contador de cuota (la cuota de Twilio es real)."""
    from backend.webhooks import whatsapp  # import tardío: el webhook importa servicios del núcleo

    _no_en_piloto("el reset")
    inicio = reloj.inicio_demo()
    with viajes.LOCK:
        chats = _chats_telegram()  # los chats de Telegram vinculados sobreviven al reset (no repetir /start)
        seed(reset=True, ahora=inicio)
        if chats:
            with Session(db.engine) as s:
                for p in s.exec(select(Pescador).where(Pescador.telefono_e164.in_(list(chats)))).all():
                    p.telegram_chat_id = chats[p.telefono_e164]
                    s.add(p)
                s.commit()
        whatsapp.BORRADORES.clear()
        reloj.reset(inicio)
    return {"ok": True, "ahora": reloj.a_local(reloj.ahora()).isoformat(timespec="seconds"),
            "demo_speed": config.DEMO_SPEED}


@router.post("/avanzar", dependencies=[Depends(solo_local)])
def avanzar(minutos: float = Query(..., gt=0, le=24 * 60, description="Minutos simulados a adelantar")):
    """Adelanta el reloj simulado N minutos y corre un tick al tiro (p. ej. para mostrar el pedido de
    check-in sin esperar). Los plazos se cuentan desde la nueva hora: no se dispara toda la cadena de golpe."""
    _no_en_piloto("avanzar el reloj")
    antes = reloj.ahora()
    ahora = reloj.avanzar(minutos)
    scheduler.tick()
    return {"ok": True, "minutos": minutos, "antes": reloj.a_local(antes).isoformat(timespec="seconds"),
            "ahora": reloj.a_local(ahora).isoformat(timespec="seconds")}


@router.post("/velocidad", dependencies=[Depends(solo_local)])
def velocidad(x: float = Query(..., gt=0, le=3600, description="Minutos simulados por minuto real (1 = tiempo real)")):
    """Cambia DEMO_SPEED en caliente (60 para la demo, 1 para probar a velocidad normal). La hora no salta."""
    _no_en_piloto("cambiar la velocidad")
    anterior = config.DEMO_SPEED
    ahora = reloj.fijar_velocidad(x)
    return {"ok": True, "demo_speed": config.DEMO_SPEED, "anterior": anterior,
            "ahora": reloj.a_local(ahora).isoformat(timespec="seconds")}


@router.post("/simular_silencio/{viaje_id}", dependencies=[Depends(solo_local)])
def simular_silencio(viaje_id: int):
    """Fuerza un check-in perdido: el próximo tick pasa el viaje a ATRASADO."""
    _no_en_piloto("simular silencio")
    with viajes.LOCK, Session(db.engine) as s:
        v = s.get(Viaje, viaje_id)
        if v is None:
            raise HTTPException(404, "Viaje no encontrado")
        if viajes._estado(v) != Estado.EN_MAR:
            raise HTTPException(409, f"El viaje está {viajes._estado(v).value}, debe estar EN_MAR")
        ahora = reloj.ahora()
        pedido = ahora - timedelta(minutes=config.GRACIA_CHECKIN_MIN + 1)
        v.checkin_pedido_ts = pedido
        v.fantasma = False  # el botón activa el escalamiento también en viajes de relleno
        if v.ultimo_contacto_ts is None or v.ultimo_contacto_ts >= pedido:
            v.ultimo_contacto_ts = pedido - timedelta(minutes=1)
        s.add(v)
        s.add(Evento(viaje_id=v.id, ts=ahora, tipo="demo_silencio", detalle_json={"checkin_pedido_ts": pedido.isoformat()}))
        s.commit()
    return {"ok": True, "viaje_id": viaje_id}


@router.post("/escalar/{viaje_id}", dependencies=[Depends(solo_local)])
def escalar(viaje_id: int):
    """Botón 'escalar' (humano en el loop): ALERTA_CALETA → ALERTA_SAR."""
    with viajes.LOCK, Session(db.engine, expire_on_commit=False) as s:
        v = s.get(Viaje, viaje_id)
        if v is None:
            raise HTTPException(404, "Viaje no encontrado")
        if viajes._estado(v) != Estado.ALERTA_CALETA:
            raise HTTPException(409, f"El viaje está {viajes._estado(v).value}, debe estar ALERTA_CALETA")
        viajes.transicionar(v, Estado.ALERTA_SAR, "escalado manual", s)
        return {"ok": True, "viaje_id": viaje_id, "estado": Estado.ALERTA_SAR.value}


@router.get("/cuota")
def cuota_envios(request: Request):
    """Cuántos WhatsApp/llamadas se han enviado hoy (hora de Chile) y cuánta cuota queda."""
    return para_publico(request, cuota.resumen())


@router.get("/preflight", dependencies=[Depends(solo_local)])
def preflight_demo():
    """Checklist antes de la demo (✅/❌/⚠️). No envía mensajes ni hace llamadas."""
    return preflight.preflight()
