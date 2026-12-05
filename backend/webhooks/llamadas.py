from fastapi import APIRouter
from pydantic import BaseModel

from backend.servicios import viajes

router = APIRouter(prefix="/webhooks")


class ResultadoLlamada(BaseModel):
    viaje_id: int
    contesto: bool
    estado: str  # ok | emergencia | no_claro
    detalle: str = ""


@router.post("/llamada_resultado")
def llamada_resultado(r: ResultadoLlamada):
    viajes.registrar_resultado_llamada(r.viaje_id, r.contesto, r.estado, r.detalle)
    return {"ok": True}
