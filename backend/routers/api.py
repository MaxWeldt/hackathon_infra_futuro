# DUEÑO: Lucas — API de lectura para el dashboard (contrato 8.5)
import json
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, or_, select

from backend import config, reloj
from backend.db import get_session
from backend.models import ESTADOS_ACTIVOS, Embarcacion, Estado, Evento, Pescador, Viaje
from backend.servicios import sar

router = APIRouter(prefix="/api")

VENTANA_RECIENTES = timedelta(hours=24)  # REGRESADO dentro de esta ventana sigue en la lista


def _viaje_dict(v: Viaje, s: Session) -> dict:
    """Viaje (campos del contrato 8.1) + embarcacion y pescador embebidos + deriva parseada."""
    d = v.model_dump(exclude={"deriva_json"})
    d["estado"] = v.estado.value if isinstance(v.estado, Estado) else v.estado
    d["deriva"] = json.loads(v.deriva_json) if v.deriva_json else None
    emb = s.get(Embarcacion, v.embarcacion_id)
    pes = s.get(Pescador, v.pescador_id)
    d["embarcacion"] = emb.model_dump() if emb else None
    d["pescador"] = pes.model_dump() if pes else None
    return d


@router.get("/reloj")
def get_reloj():
    return {"ahora": reloj.ahora().isoformat(), "demo_speed": config.DEMO_SPEED}


@router.get("/viajes")
def listar_viajes(s: Session = Depends(get_session)):
    limite = reloj.ahora() - VENTANA_RECIENTES
    q = (
        select(Viaje)
        .where(
            or_(
                Viaje.estado.in_(ESTADOS_ACTIVOS),
                Viaje.ultimo_contacto_ts >= limite,
                Viaje.eta_ts >= limite,
            )
        )
        .order_by(Viaje.id)
    )
    return [_viaje_dict(v, s) for v in s.exec(q).all()]


@router.get("/viajes/{viaje_id}")
def detalle_viaje(viaje_id: int, s: Session = Depends(get_session)):
    v = s.get(Viaje, viaje_id)
    if v is None:
        raise HTTPException(404, "Viaje no encontrado")
    d = _viaje_dict(v, s)
    eventos = s.exec(select(Evento).where(Evento.viaje_id == viaje_id).order_by(Evento.ts, Evento.id)).all()
    d["eventos"] = [e.model_dump() for e in eventos]
    d["riesgo"] = {"semaforo": v.semaforo, "razon": v.semaforo_razon}
    return d


@router.get("/viajes/{viaje_id}/sar")
def paquete_sar(viaje_id: int, s: Session = Depends(get_session)):
    """Paquete SAR (context.md 6.4): JSON + "texto" para leer por teléfono. Horas en hora de Chile."""
    p = sar.paquete_sar(viaje_id, s)
    if p is None:
        raise HTTPException(404, "Viaje no encontrado")
    return p
