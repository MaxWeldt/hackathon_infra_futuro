from datetime import datetime

from fastapi import APIRouter

from backend.servicios import riesgo

router = APIRouter(prefix="/api")


@router.get("/riesgo")
def get_riesgo(lat: float, lon: float, desde: datetime, hasta: datetime):
    return riesgo.evaluar(lat, lon, desde, hasta)
