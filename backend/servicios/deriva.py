from datetime import datetime


def simular(
    lat: float,
    lon: float,
    t0: datetime,
    horas: list[int] = [1, 3, 6],
    objeto: str = "bote_volcado",
    n: int = 2000,
) -> dict:
    # MOCK (Rafa): reemplazar por Monte Carlo sin cambiar la firma
    resultados = []
    for h in horas:
        d = 0.01 * h
        poligono = [[lat + d, lon - d], [lat + d, lon + d], [lat - d, lon + d], [lat - d, lon - d]]
        resultados.append(
            {"horas": h, "centro": [lat, lon], "poligono_50": poligono, "poligono_90": poligono}
        )
    return {"t0": t0.isoformat(), "resultados": resultados}
