"""
Servicio de deriva (Rafa) · contrato 8.4 de context.md

simular(lat, lon, t0, horas, objeto, n) -> {"t0", "resultados": [{"horas", "centro", "poligono_50", "poligono_90"}]}
Coordenadas siempre [lat, lon].

Monte Carlo "leeway": cada partícula avanza con  v = corriente + α_objeto · viento10m + ε,  dt = 10 min.
- Viento: Open-Meteo Forecast (dirección DESDE donde viene, en nudos).
- Corriente: Open-Meteo Marine (dirección HACIA donde va, en km/h).
- ε: error propio de cada partícula (incertidumbre de los datos, crece lineal con el tiempo)
  + ruido por paso (turbulencia, crece con √t).
- Polígonos: envolvente convexa del 50% y 90% de las partículas más cercanas al centroide.
Si la API falla, usa el fixture más cercano de backend/fixtures/.
"""
from __future__ import annotations

import json
import math
import time
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import numpy as np
from scipy.spatial import ConvexHull

from backend import config

TZ = ZoneInfo("America/Santiago")
FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"
MARINE_URL = "https://marine-api.open-meteo.com/v1/marine"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

DT_S = 600  # paso de 10 minutos
R0_M = 300  # incertidumbre de la posición inicial (1σ)
SIGMA_PARTICULA_MS = 0.10  # error de corriente/viento por partícula (1σ, m/s). Supuesto.
SIGMA_PASO_MS = 0.05  # ruido por paso (1σ, m/s). Supuesto.
KN_A_MS = 0.514444
M_POR_GRADO = 111_320

Serie = tuple[np.ndarray, np.ndarray, np.ndarray]  # (t epoch s, u este m/s, v norte m/s)


# ---------------------------------------------------------------- datos

def _epoch(horas_locales: list[str]) -> np.ndarray:
    return np.array([datetime.fromisoformat(h).replace(tzinfo=TZ).timestamp() for h in horas_locales])


def _num(xs: list) -> np.ndarray:
    return np.nan_to_num(np.array([np.nan if x is None else x for x in xs], dtype=float))  # null cerca de costa → 0


def _a_vectores(marine: dict, viento: dict) -> tuple[Serie, Serie]:
    """Ambas series a vectores (u este, v norte) en m/s con la convención 'hacia dónde va'."""
    hv, hm = viento["hourly"], marine["hourly"]
    vs, vd = _num(hv["wind_speed_10m"]) * KN_A_MS, np.radians(_num(hv["wind_direction_10m"]))
    cs, cd = _num(hm["ocean_current_velocity"]) / 3.6, np.radians(_num(hm["ocean_current_direction"]))
    # viento viene DESDE vd → empuja hacia vd+180°; corriente va HACIA cd
    return (_epoch(hv["time"]), -vs * np.sin(vd), -vs * np.cos(vd)), (_epoch(hm["time"]), cs * np.sin(cd), cs * np.cos(cd))


def _pedir_api(lat: float, lon: float) -> tuple[dict, dict]:
    comun = {"latitude": lat, "longitude": lon, "timezone": "America/Santiago", "forecast_days": 3}
    with httpx.Client(timeout=3) as c:  # corto: se llama dentro del tick del scheduler
        marine = c.get(MARINE_URL, params={**comun, "hourly": "ocean_current_velocity,ocean_current_direction"}).json()
        viento = c.get(FORECAST_URL, params={**comun, "hourly": "wind_speed_10m,wind_direction_10m", "wind_speed_unit": "kn"}).json()
    if "hourly" not in marine or "hourly" not in viento:
        raise RuntimeError(f"Open-Meteo sin datos: {marine.get('reason')} {viento.get('reason')}")
    return marine, viento


def _fixture_mas_cercano(lat: float, lon: float) -> tuple[dict, dict]:
    def dist(p: Path) -> float:
        m = json.loads(p.read_text())
        return (m["latitude"] - lat) ** 2 + (m["longitude"] - lon) ** 2

    f = min(FIXTURES.glob("marine_*.json"), key=dist)
    return json.loads(f.read_text()), json.loads(f.with_name(f.name.replace("marine_", "viento_")).read_text())


# ponytail: una sola serie de tiempo en el punto (sin grilla espacial). La celda de Open-Meteo Marine
# es de ~5-8 km, del orden de la deriva en 6 h; grilla 3×3 si las zonas de búsqueda se ven muy rectas.
@lru_cache(maxsize=64)
def _forzantes(lat: float, lon: float, _bloque_30min: int) -> tuple[tuple[Serie, Serie], str]:
    try:
        return _a_vectores(*_pedir_api(lat, lon)), "api"
    except Exception:
        return _a_vectores(*_fixture_mas_cercano(lat, lon)), "fixture"


# ---------------------------------------------------------------- modelo

def _interp(s: Serie, t: float) -> tuple[float, float]:
    return float(np.interp(t, s[0], s[1])), float(np.interp(t, s[0], s[2]))  # fuera de rango: valor del borde


def _dentro_del_pronostico(viento: Serie, corriente: Serie, t0_s: float, horas_max: float) -> float:
    """Corre t0 en días enteros hasta que [t0, t0+horas_max] quepa en los datos (misma hora del día).
    Con DEMO_SPEED el reloj simulado se sale del pronóstico en ~70 min reales."""
    ini, fin, dia = max(viento[0][0], corriente[0][0]), min(viento[0][-1], corriente[0][-1]), 86400
    if t0_s + horas_max * 3600 > fin:
        t0_s -= math.ceil((t0_s + horas_max * 3600 - fin) / dia) * dia
    if t0_s < ini:  # serie más corta que la ventana o t0 antes de los datos
        t0_s += math.ceil((ini - t0_s) / dia) * dia
    return t0_s


def monte_carlo(viento: Serie, corriente: Serie, t0_s: float, horas: list[int], alpha: float, n: int, seed: int = 0) -> dict[int, np.ndarray]:
    """Posiciones (n, 2) en metros (x este, y norte) relativas al punto inicial, para cada hora pedida."""
    rng = np.random.default_rng(seed)  # semilla fija: la demo da siempre la misma zona
    p = rng.normal(0, R0_M, (n, 2))
    sesgo = rng.normal(0, SIGMA_PARTICULA_MS, (n, 2))
    pasos = {round(h * 3600 / DT_S): h for h in horas}
    out = {}
    for k in range(1, max(pasos) + 1):
        t = t0_s + (k - 0.5) * DT_S
        wu, wv = _interp(viento, t)
        cu, cv = _interp(corriente, t)
        vel = np.array([cu + alpha * wu, cv + alpha * wv]) + sesgo + rng.normal(0, SIGMA_PASO_MS, (n, 2))
        p = p + vel * DT_S
        if k in pasos:
            out[pasos[k]] = p.copy()
    return out


def _envolvente(p: np.ndarray, frac: float) -> np.ndarray:
    c = p.mean(axis=0)
    cerca = p[np.argsort(np.linalg.norm(p - c, axis=1))[: max(3, int(len(p) * frac))]]
    return cerca[ConvexHull(cerca).vertices]


def _a_latlon(xy: np.ndarray, lat0: float, lon0: float) -> list[list[float]]:
    lat = lat0 + xy[..., 1] / M_POR_GRADO
    lon = lon0 + xy[..., 0] / (M_POR_GRADO * math.cos(math.radians(lat0)))
    return np.round(np.stack([lat, lon], axis=-1), 5).tolist()


def simular(
    lat: float,
    lon: float,
    t0: datetime,
    horas: list[int] = [1, 3, 6],
    objeto: str = "bote_volcado",
    n: int = 2000,
) -> dict:
    if t0.tzinfo is None:
        t0 = t0.replace(tzinfo=timezone.utc)  # la DB guarda UTC sin zona
    (viento, corriente), fuente = _forzantes(round(lat, 2), round(lon, 2), int(time.time() // 1800))
    alpha = config.LEEWAY_ALPHA.get(objeto, config.LEEWAY_ALPHA["bote_volcado"])
    nubes = monte_carlo(viento, corriente, _dentro_del_pronostico(viento, corriente, t0.timestamp(), max(horas)), horas, alpha, n)
    return {
        "t0": t0.isoformat(),
        "objeto": objeto,
        "fuente": fuente,  # extra: api|fixture
        "resultados": [
            {
                "horas": h,
                "centro": _a_latlon(nubes[h].mean(axis=0), lat, lon),
                "poligono_50": _a_latlon(_envolvente(nubes[h], 0.5), lat, lon),
                "poligono_90": _a_latlon(_envolvente(nubes[h], 0.9), lat, lon),
            }
            for h in sorted(horas)
        ],
    }
