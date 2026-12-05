from datetime import datetime


def evaluar(lat: float, lon: float, desde: datetime, hasta: datetime) -> dict:
    # MOCK (Rafa): reemplazar por Open-Meteo sin cambiar la firma
    return {
        "semaforo": "verde",
        "razon": "Ola máx 1.2 m; ráfagas 15 kn",
        "max_ola_m": 1.2,
        "max_rafaga_kn": 15,
        "hora_peor": "15:00",
        "serie": [],
    }
