# DUEÑO: Rafa — reemplazar mock por implementación real sin cambiar la firma
from datetime import datetime, timedelta


def evaluar(lat: float, lon: float, desde: datetime, hasta: datetime) -> dict:
    # MOCK: reemplazar por Open-Meteo (contrato 8.3)
    olas = [1.2, 1.5, 1.9, 2.3, 2.1, 1.8]
    vientos = [10, 12, 14, 16, 15, 13]
    rafagas = [15, 17, 20, 24, 22, 19]
    serie = [
        {
            "ts": (desde + timedelta(hours=i)).isoformat(),
            "ola_m": olas[i],
            "viento_kn": vientos[i],
            "rafaga_kn": rafagas[i],
        }
        for i in range(6)
    ]
    hora_peor = (desde + timedelta(hours=3)).strftime("%H:%M")
    return {
        "semaforo": "amarillo",
        "razon": f"Ola máx 2.3 m a las {hora_peor}; ráfagas 24 kn",
        "max_ola_m": 2.3,
        "max_rafaga_kn": 24,
        "hora_peor": hora_peor,
        "serie": serie,
    }
