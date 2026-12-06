from fastapi import APIRouter
from pydantic import BaseModel

from backend.servicios import viajes

# Assuming the registrar_resultado_llamada function now accepts the 'modo' parameter as well

router = APIRouter(prefix="/webhooks")


class ResultadoLlamada(BaseModel):
    viaje_id: int
    contesto: bool
    estado: str  # ok | emergencia | no_claro
    detalle: str = ""
    modo: str | None = None


@router.post("/llamada_resultado")
def llamada_resultado(r: ResultadoLlamada):
    viajes.registrar_resultado_llamada(r.viaje_id, r.contesto, r.estado, r.detalle, r.modo)
    return {"ok": True}
