"""
Genera los campos de viento y corriente para las partículas del dashboard (Rafa).

    python scripts/generar_campos.py

Crea en dashboard/public/data/ (formato leaflet-velocity, m/s):
  - viento_global.json   viento a 10 m, grilla global de 10°
  - viento_biobio.json   viento a 10 m, caja alrededor de Caleta Tumbes, 0,05°
  - corriente_biobio.json corriente superficial, misma caja (null en tierra)
  - viento_region.json / corriente_region.json  Valparaíso→Valdivia a 0,25° (al alejar el zoom)

Formato: lista de dos registros [U (este), V (norte)], cada uno con
header {nx, ny, lo1, la1, lo2, la2, dx, dy, ...} y data de norte a sur y de oeste a este.
Puntos sin dato van como null.

Es una foto del momento: los JSON se suben al repo para que la demo funcione sin internet.
Solo usa la biblioteca estándar. Todo: ~3.600 consultas-punto a ~600/min (~7 min; no correrlo en bucle).
"""
from __future__ import annotations

import json
import math
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SALIDA = Path(__file__).resolve().parent.parent / "dashboard" / "public" / "data"
FORECAST = "https://api.open-meteo.com/v1/forecast"
MARINE = "https://marine-api.open-meteo.com/v1/marine"
LOTE = 100  # puntos por consulta (Open-Meteo acepta listas de coordenadas)
PAUSA_S = 11  # el plan gratis permite ~600 puntos/minuto: 100 cada 11 s queda bajo el límite


def grilla(la1: float, la2: float, lo1: float, lo2: float, d: float) -> tuple[list[float], list[float]]:
    """Latitudes de norte a sur (la1 > la2) y longitudes de oeste a este."""
    ny = round((la1 - la2) / d) + 1
    nx = round((lo2 - lo1) / d) + 1
    return [round(la1 - i * d, 4) for i in range(ny)], [round(lo1 + j * d, 4) for j in range(nx)]


def consultar(url: str, params: dict, lats: list[float], lons: list[float]) -> list[dict]:
    """Valores 'current' para cada (lat, lon), en lotes. Reintenta 3 veces por lote."""
    out: list[dict] = []
    for i in range(0, len(lats), LOTE):
        q = {**params, "latitude": ",".join(map(str, lats[i:i + LOTE])), "longitude": ",".join(map(str, lons[i:i + LOTE]))}
        req = urllib.request.Request(f"{url}?{urllib.parse.urlencode(q)}", headers={"User-Agent": "piriguin-campos/1.0"})
        for intento in range(5):
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    datos = json.load(r)
                break
            except Exception as e:  # noqa: BLE001
                if intento == 4:
                    raise RuntimeError(f"Open-Meteo falló en el lote {i // LOTE}: {e}") from e
                # 429 = límite por minuto: esperar a que se libere; otros errores, reintento corto
                espera = 61 if getattr(e, "code", None) == 429 else 3 * (intento + 1)
                print(f"\n  {e} → reintento en {espera} s", flush=True)
                time.sleep(espera)
        datos = datos if isinstance(datos, list) else [datos]  # un solo punto devuelve un objeto
        out += [d.get("current", {}) for d in datos]
        print(f"  {min(i + LOTE, len(lats))}/{len(lats)}", end="\r", flush=True)
        time.sleep(PAUSA_S)
    print()
    return out


def a_uv(vel: float | None, dir_deg: float | None, desde: bool) -> tuple[float | None, float | None]:
    """Velocidad + dirección → (u este, v norte). desde=True: dirección meteorológica (viento viene DESDE)."""
    if vel is None or dir_deg is None:
        return None, None
    a = math.radians(dir_deg)
    s = -1 if desde else 1
    return round(s * vel * math.sin(a), 3), round(s * vel * math.cos(a), 3)


def registro(numero: int, nombre: str, lats: list[float], lons: list[float], d: float, ref: str, data: list) -> dict:
    return {
        "header": {
            "parameterCategory": 2, "parameterNumber": numero, "parameterNumberName": nombre,
            "parameterUnit": "m.s-1", "refTime": ref,
            "nx": len(lons), "ny": len(lats), "dx": d, "dy": d,
            "lo1": lons[0], "la1": lats[0], "lo2": lons[-1], "la2": lats[-1],
        },
        "data": data,
    }


def campo(nombre_archivo: str, lats: list[float], lons: list[float], d: float, tipo: str) -> None:
    pts_lat = [la for la in lats for _ in lons]  # norte→sur, y en cada fila oeste→este
    pts_lon = [lo for _ in lats for lo in lons]
    print(f"{nombre_archivo}: {len(pts_lat)} puntos ({len(lons)}×{len(lats)})")
    if tipo == "viento":
        cur = consultar(FORECAST, {"current": "wind_speed_10m,wind_direction_10m", "wind_speed_unit": "ms"}, pts_lat, pts_lon)
        uv = [a_uv(c.get("wind_speed_10m"), c.get("wind_direction_10m"), desde=True) for c in cur]
    else:
        cur = consultar(MARINE, {"current": "ocean_current_velocity,ocean_current_direction"}, pts_lat, pts_lon)
        # Open-Meteo Marine: velocidad en km/h y dirección HACIA donde va
        uv = [a_uv(None if c.get("ocean_current_velocity") is None else c["ocean_current_velocity"] / 3.6,
                   c.get("ocean_current_direction"), desde=False) for c in cur]
    ref = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0).isoformat()
    salida = [
        registro(2, f"eastward_{tipo}", lats, lons, d, ref, [u for u, _ in uv]),
        registro(3, f"northward_{tipo}", lats, lons, d, ref, [v for _, v in uv]),
    ]
    SALIDA.mkdir(parents=True, exist_ok=True)
    (SALIDA / nombre_archivo).write_text(json.dumps(salida, separators=(",", ":")))
    sin = sum(u is None for u, _ in uv)
    vel = [math.hypot(u, v) for u, v in uv if u is not None]
    print(f"  → sin dato: {sin}/{len(uv)} ({100 * sin / len(uv):.0f}%) · velocidad máx {max(vel, default=0):.1f} m/s\n")


if __name__ == "__main__":
    import sys
    caja = grilla(-36.0, -37.3, -73.9, -72.6, 0.05)  # ~1,3° alrededor de Caleta Tumbes (-36,63, -73,10), 0,05°
    region = grilla(-33.0, -40.0, -77.0, -71.0, 0.25)  # Valparaíso→Valdivia, 0,25° (25 × 29): lo que se ve al alejar el zoom
    trabajos = {
        "viento_global.json": (*grilla(90, -90, -180, 170, 10), 10, "viento"),  # 36 × 19, polos incluidos
        "viento_biobio.json": (*caja, 0.05, "viento"),
        "corriente_biobio.json": (*caja, 0.05, "corriente"),
        "viento_region.json": (*region, 0.25, "viento"),
        "corriente_region.json": (*region, 0.25, "corriente"),
    }
    # python scripts/generar_campos.py [archivo.json ...]  → solo esos (sin argumentos: todos)
    for nombre in sys.argv[1:] or trabajos:
        campo(nombre, *trabajos[nombre])
    print(f"Listo: {SALIDA}")
