from datetime import datetime

from fastapi import APIRouter, HTTPException, Query

from backend.servicios import riesgo

router = APIRouter(tags=["riesgo"])


@router.get("/api/riesgo")
def get_riesgo(
    lat: float,
    lon: float,
    desde: datetime,
    hasta: datetime,
    fixture: bool = Query(False, description="true = usar datos guardados (demo sin internet)"),
):
    if hasta <= desde:
        raise HTTPException(400, "hasta debe ser posterior a desde")
    return riesgo.evaluar(lat, lon, desde, hasta, usar_fixture=fixture)
