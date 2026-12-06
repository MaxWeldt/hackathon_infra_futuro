# DUEÑO: Lucas — API de lectura para el dashboard (contrato 8.5)
import json
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlmodel import Session, or_, select

from backend import config, reloj
from backend.db import get_session
from backend.seguridad import para_publico, solo_local
from backend.models import ESTADOS_ACTIVOS, Embarcacion, Estado, Evento, Pescador, Viaje
from backend.servicios import sar, viajes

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
    d["alerta_resuelta"] = _ultima_resolucion(v.id, s)
    return d


def _ultima_resolucion(viaje_id: int, s: Session) -> dict | None:
    """Último evento alerta_resuelta (para el aviso verde del dashboard) o None."""
    e = s.exec(select(Evento).where(Evento.viaje_id == viaje_id, Evento.tipo == "alerta_resuelta")
               .order_by(Evento.id.desc())).first()
    if e is None:
        return None
    d = e.detalle_json or {}
    return {"ts": e.ts.isoformat() if e.ts else None, "motivo": d.get("motivo"), "origen": d.get("origen"),
            "desde": d.get("desde"), "avisos": d.get("avisos", [])}


@router.get("/reloj")
def get_reloj():
    return {"ahora": reloj.ahora().isoformat(), "demo_speed": config.DEMO_SPEED, "modo": config.MODO}


@router.get("/viajes")
def listar_viajes(request: Request, s: Session = Depends(get_session)):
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
    return para_publico(request, [_viaje_dict(v, s) for v in s.exec(q).all()])


@router.get("/viajes/{viaje_id}")
def detalle_viaje(viaje_id: int, request: Request, s: Session = Depends(get_session)):
    v = s.get(Viaje, viaje_id)
    if v is None:
        raise HTTPException(404, "Viaje no encontrado")
    d = _viaje_dict(v, s)
    eventos = s.exec(select(Evento).where(Evento.viaje_id == viaje_id).order_by(Evento.ts, Evento.id)).all()
    d["eventos"] = [e.model_dump() for e in eventos]
    d["riesgo"] = {"semaforo": v.semaforo, "razon": v.semaforo_razon}
    return para_publico(request, d)


@router.post("/viajes/{viaje_id}/resolver", dependencies=[Depends(solo_local)])
def resolver(viaje_id: int, motivo: str = "sin detalle", s: Session = Depends(get_session)):
    """Resolución manual desde el dashboard (la caleta confirmó por radio, en persona, etc.).
    Avisa a familia/sindicato ya alertados por su canal de mensajes; al pescador no se le escribe."""
    v = s.get(Viaje, viaje_id)
    if v is None:
        raise HTTPException(404, "Viaje no encontrado")
    estado = v.estado if isinstance(v.estado, Estado) else Estado(v.estado)
    if estado not in viajes.ESTADOS_RESOLUBLES:
        raise HTTPException(409, f"El viaje está {estado.value}: no hay alerta que resolver")
    texto = f"Resuelta por la caleta: {motivo.strip() or 'sin detalle'} {reloj.a_local(reloj.ahora()):%H:%M}"
    if not viajes.resolver_alerta(viaje_id, texto, origen="caleta", avisar_pescador=False):
        raise HTTPException(409, "La alerta ya no estaba activa")
    s.expire_all()
    return {"ok": True, "viaje_id": viaje_id, "estado": Estado.EN_MAR.value, "alerta_resuelta": _ultima_resolucion(viaje_id, s)}


@router.get("/viajes/{viaje_id}/sar")
def paquete_sar(viaje_id: int, request: Request, s: Session = Depends(get_session)):
    """Paquete SAR (context.md 6.4): JSON + "texto" para leer por teléfono. Horas en hora de Chile."""
    p = sar.paquete_sar(viaje_id, s)
    if p is None:
        raise HTTPException(404, "Viaje no encontrado")
    return para_publico(request, p)
