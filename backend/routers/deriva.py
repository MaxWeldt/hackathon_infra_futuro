from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from backend.seguridad import solo_local
from backend.servicios import deriva

router = APIRouter(prefix="/api")


class DerivaIn(BaseModel):
    lat: float
    lon: float
    t0: datetime
    horas: list[int] = [1, 3, 6]
    objeto: str = "bote_volcado"
    n: int = 2000


@router.post("/deriva", dependencies=[Depends(solo_local)])  # el dashboard no la usa (la deriva va en el viaje)
def post_deriva(b: DerivaIn):
    return deriva.simular(b.lat, b.lon, b.t0, b.horas, b.objeto, b.n)
