# DUEÑO: Lucas — mock hasta T-L3 (DB)
from datetime import timedelta

from fastapi import APIRouter

from backend import reloj

router = APIRouter(prefix="/api")


@router.get("/reloj")
def get_reloj():
    return {"ahora": reloj.ahora().isoformat()}


@router.get("/viajes")
def listar_viajes():
    # MOCK (Lucas, T-L3): 1 viaje con el formato del contrato 8.1
    t = reloj.ahora()
    return [
        {
            "id": 1,
            "embarcacion_id": 1,
            "pescador_id": 1,
            "tripulantes": 4,
            "zona_desc": "12 millas al oeste de Punta Tumbes",
            "zona_lat": -36.62,
            "zona_lon": -73.33,
            "salida_ts": (t - timedelta(hours=3)).isoformat(),
            "eta_ts": (t + timedelta(hours=4)).isoformat(),
            "intervalo_checkin_min": 120,
            "estado": "EN_MAR",
            "ultima_lat": -36.62,
            "ultima_lon": -73.33,
            "ultima_pos_ts": (t - timedelta(minutes=40)).isoformat(),
            "ultimo_contacto_ts": (t - timedelta(minutes=40)).isoformat(),
            "semaforo": "amarillo",
            "semaforo_razon": "Ola máx 2.3 m; ráfagas 24 kn",
        }
    ]
