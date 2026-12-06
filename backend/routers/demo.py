# DUEÑO: Lucas — botones de la demo (contrato 8.5)
from datetime import timedelta

from fastapi import APIRouter, HTTPException
from sqlmodel import Session

from backend import config, db, reloj
from backend.models import Estado, Evento, Viaje
from backend.seed import seed
from backend.servicios import cuota, preflight, viajes

router = APIRouter(prefix="/api/demo")


@router.post("/reset")
def reset():
    """Borra la DB, re-siembra y reinicia el reloj simulado."""
    with viajes.LOCK:
        reloj.reset()
        seed(reset=True)
    return {"ok": True, "ahora": reloj.ahora().isoformat()}


@router.post("/simular_silencio/{viaje_id}")
def simular_silencio(viaje_id: int):
    """Fuerza un check-in perdido: el próximo tick pasa el viaje a ATRASADO."""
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


@router.post("/escalar/{viaje_id}")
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
def cuota_envios():
    """Cuántos WhatsApp/llamadas se han enviado hoy (hora de Chile) y cuánta cuota queda."""
    return cuota.resumen()


@router.get("/preflight")
def preflight_demo():
    """Checklist antes de la demo (✅/❌/⚠️). No envía mensajes ni hace llamadas."""
    return preflight.preflight()
