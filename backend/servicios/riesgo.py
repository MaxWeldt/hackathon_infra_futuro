"""
Servicio de riesgo (Rafa) · contrato 8.3 de context.md

evaluar(lat, lon, desde, hasta) -> {
    "semaforo": "verde|amarillo|rojo",
    "razon": str,            # corta, para leer en voz alta
    "max_ola_m": float, "max_rafaga_kn": float, "hora_peor": "HH:MM",
    "serie": [{"ts","ola_m","viento_kn","rafaga_kn","marea_m"}],
    "fuente": "api|fixture",  # extra: de dónde salieron los datos
}

- Pide Open-Meteo Marine (oleaje + marea) y Forecast (viento en nudos).
- Cache en memoria de 30 min.
- Si la API falla (o fixture=True), usa el fixture guardado más cercano en backend/fixtures/.
- Las reglas del semáforo son deterministas; los umbrales salen de config.py si existen.
"""
from __future__ import annotations

import json
import math
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

try:
    from backend import config  # umbrales (dueño: Lucas)
except Exception:  # el servicio funciona aunque config.py no tenga los umbrales todavía
    config = None

TZ = ZoneInfo("America/Santiago")
FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"
CACHE_TTL_S = 30 * 60
_cache: dict[tuple, tuple[float, dict]] = {}

MARINE_URL = "https://marine-api.open-meteo.com/v1/marine"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"


def _umbral(nombre: str, defecto: float) -> float:
    return float(getattr(config, nombre, defecto)) if config else defecto


def umbrales() -> dict:
    """PROVISORIOS: validar con mentores / plan de mal tiempo de la Capitanía."""
    return {
        "ola_rojo": _umbral("OLA_ROJO_M", 3.0),
        "ola_amarillo": _umbral("OLA_AMARILLO_M", 2.0),
        "rafaga_rojo": _umbral("RAFAGA_ROJO_KN", 30.0),
        "rafaga_amarillo": _umbral("RAFAGA_AMARILLO_KN", 20.0),
        "empeora_kn": _umbral("EMPEORAMIENTO_KN", 10.0),  # subida de ráfaga dentro de la ventana
    }


# ---------------------------------------------------------------- datos

def _pedir_api(lat: float, lon: float) -> tuple[dict, dict]:
    comun = {"latitude": lat, "longitude": lon,
             "timezone": "America/Santiago", "forecast_days": 3}
    with httpx.Client(timeout=8) as c:
        marine = c.get(MARINE_URL, params={
            **comun, "hourly": "wave_height,swell_wave_height,sea_level_height_msl"}).json()
        viento = c.get(FORECAST_URL, params={
            **comun, "hourly": "wind_speed_10m,wind_direction_10m,wind_gusts_10m",
            "wind_speed_unit": "kn"}).json()
    if "hourly" not in marine or "hourly" not in viento:
        raise RuntimeError(f"Open-Meteo sin datos: {marine.get('reason')} {viento.get('reason')}")
    return marine, viento


def _fixture_mas_cercano(lat: float, lon: float) -> tuple[dict, dict]:
    mejor, dist_min = None, math.inf
    for f in FIXTURES.glob("marine_*.json"):
        m = json.loads(f.read_text())
        d = (m["latitude"] - lat) ** 2 + (m["longitude"] - lon) ** 2
        if d < dist_min:
            mejor, dist_min = f, d
    if mejor is None:
        raise RuntimeError(f"No hay fixtures en {FIXTURES}")
    viento_f = mejor.with_name(mejor.name.replace("marine_", "viento_"))
    return json.loads(mejor.read_text()), json.loads(viento_f.read_text())


def _obtener(lat: float, lon: float, usar_fixture: bool) -> tuple[dict, dict, str]:
    if usar_fixture:
        return (*_fixture_mas_cercano(lat, lon), "fixture")
    clave = (round(lat, 2), round(lon, 2))
    if clave in _cache and time.time() - _cache[clave][0] < CACHE_TTL_S:
        return (*_cache[clave][1], "api")
    try:
        datos = _pedir_api(lat, lon)
        _cache[clave] = (time.time(), datos)
        return (*datos, "api")
    except Exception as e:
        print(f"[riesgo] Open-Meteo falló ({e}); uso fixture")
        return (*_fixture_mas_cercano(lat, lon), "fixture")


# ---------------------------------------------------------------- serie

def _local_naive(dt: datetime) -> datetime:
    """Open-Meteo con timezone=America/Santiago entrega horas locales sin zona."""
    return dt.astimezone(TZ).replace(tzinfo=None) if dt.tzinfo else dt


def _armar_serie(marine: dict, viento: dict) -> list[dict]:
    hm, hv = marine["hourly"], viento["hourly"]
    idx_v = {t: i for i, t in enumerate(hv["time"])}
    serie = []
    for i, t in enumerate(hm["time"]):
        j = idx_v.get(t)
        if j is None:
            continue
        serie.append({
            "ts": t,
            "ola_m": hm["wave_height"][i],
            "viento_kn": hv["wind_speed_10m"][j],
            "rafaga_kn": hv["wind_gusts_10m"][j],
            "marea_m": (hm.get("sea_level_height_msl") or [None] * len(hm["time"]))[i],
        })
    return serie


def _ventana(serie: list[dict], desde: datetime, hasta: datetime, desplazar: bool) -> list[dict]:
    d0 = desde.replace(minute=0, second=0, microsecond=0)
    def filtrar(a, b):
        return [p for p in serie if a <= datetime.fromisoformat(p["ts"]) <= b]
    puntos = filtrar(d0, hasta)
    if not puntos and desplazar and serie:
        # Fixture de otro día: usar las mismas horas del reloj en el primer día del fixture.
        dias = (d0.date() - datetime.fromisoformat(serie[0]["ts"]).date()).days
        puntos = filtrar(d0 - timedelta(days=dias), hasta - timedelta(days=dias))
    return puntos


# ---------------------------------------------------------------- semáforo

def _num(x: float, dec: int = 1) -> str:
    """2.5 -> '2,5' (se lee bien en el TTS en español)."""
    s = f"{x:.{dec}f}".replace(".", ",")
    return s[:-2] if s.endswith(",0") else s


def clasificar(puntos: list[dict]) -> dict:
    u = umbrales()
    validos = [p for p in puntos if p["ola_m"] is not None and p["rafaga_kn"] is not None]
    if not validos:
        return {"semaforo": "amarillo", "razon": "No tengo datos del mar para esa zona y hora. Salga con precaución.",
                "max_ola_m": None, "max_rafaga_kn": None, "hora_peor": None}

    max_ola = max(p["ola_m"] for p in validos)
    max_raf = max(p["rafaga_kn"] for p in validos)
    # hora peor = la más cercana a un umbral rojo (ola o ráfaga, la que pese más)
    peor = max(validos, key=lambda p: max(p["ola_m"] / u["ola_rojo"], p["rafaga_kn"] / u["rafaga_rojo"]))
    hora = peor["ts"][11:16]
    empeora = max_raf - validos[0]["rafaga_kn"] >= u["empeora_kn"]

    if max_ola >= u["ola_rojo"] or max_raf >= u["rafaga_rojo"]:
        semaforo = "rojo"
    elif max_ola >= u["ola_amarillo"] or max_raf >= u["rafaga_amarillo"] or empeora:
        semaforo = "amarillo"
    else:
        semaforo = "verde"

    if semaforo == "verde":
        razon = f"Mar tranquilo: olas de hasta {_num(max_ola)} metros y ráfagas de {_num(max_raf, 0)} nudos."
    else:
        detalle = f"a las {hora} las ráfagas llegan a {_num(peor['rafaga_kn'], 0)} nudos y la ola a {_num(peor['ola_m'])} metros"
        if empeora and semaforo == "amarillo" and max_raf < u["rafaga_amarillo"]:
            detalle = f"el viento sube durante el día; {detalle}"
        razon = ("No salga: " if semaforo == "rojo" else "Ojo: ") + detalle + "."

    return {"semaforo": semaforo, "razon": razon, "max_ola_m": round(max_ola, 2),
            "max_rafaga_kn": round(max_raf, 1), "hora_peor": hora}


def evaluar(lat: float, lon: float, desde: datetime, hasta: datetime, usar_fixture: bool = False) -> dict:
    marine, viento, fuente = _obtener(lat, lon, usar_fixture)
    serie = _armar_serie(marine, viento)
    # desplazar siempre: con DEMO_SPEED el reloj simulado se sale del pronóstico (3 días) en ~70 min reales;
    # entonces se usan las mismas horas del reloj en el primer día con datos.
    puntos = _ventana(serie, _local_naive(desde), _local_naive(hasta), desplazar=True)
    return {**clasificar(puntos), "serie": puntos, "fuente": fuente}
