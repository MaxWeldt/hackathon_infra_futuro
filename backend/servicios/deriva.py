# DUEÑO: Rafa — reemplazar mock por implementación real sin cambiar la firma
from datetime import datetime


def _cuadrado(lat: float, lon: float, d: float) -> list[list[float]]:
    # Orden [lat, lon] (contrato 8.4)
    return [[lat + d, lon - d], [lat + d, lon + d], [lat - d, lon + d], [lat - d, lon - d]]


def simular(
    lat: float,
    lon: float,
    t0: datetime,
    horas: list[int] = [1, 3, 6],
    objeto: str = "bote_volcado",
    n: int = 2000,
) -> dict:
    # MOCK: reemplazar por Monte Carlo (contrato 8.4). Deriva falsa hacia el norte.
    resultados = []
    for h in horas:
        c_lat, c_lon = lat + 0.005 * h, lon
        resultados.append(
            {
                "horas": h,
                "centro": [c_lat, c_lon],
                "poligono_50": _cuadrado(c_lat, c_lon, 0.01 * h),
                "poligono_90": _cuadrado(c_lat, c_lon, 0.02 * h),
            }
        )
    return {"t0": t0.isoformat(), "resultados": resultados}
