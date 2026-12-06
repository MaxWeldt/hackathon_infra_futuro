"""
T-R1 · Exploración de Open-Meteo frente a Talcahuano.

Uso (desde la raíz del repo):
    python scripts/explorar_openmeteo.py           # Tumbes (4 puntos al oeste)
    python scripts/explorar_openmeteo.py tongoy    # Tongoy (3 puntos al oeste/noroeste de la bahía)

- Pide Marine API (oleaje, corrientes, marea) y Forecast API (viento en nudos)
  para 4 puntos en línea recta al oeste de Caleta Tumbes.
- Cuenta nulls por variable. Si un punto viene con nulls, reintenta con models=best_match.
- Guarda las respuestas crudas en backend/fixtures/ (respaldo offline para riesgo.py y deriva.py).
- Imprime un resumen para revisar convenciones de dirección y rangos.

Solo usa la librería estándar: no hay que instalar nada.
"""
import json
import math
import urllib.parse
import urllib.error
import urllib.request
from pathlib import Path

# Caleta Tumbes (Talcahuano), aprox. VERIFICAR en el mapa (Benja la pone exacta en seed.py)
CALETA_LAT, CALETA_LON = -36.63, -73.10
MN_KM = 1.852  # 1 milla náutica


def punto_al_oeste(millas: float) -> tuple[float, float]:
    """Desplaza la caleta `millas` mn hacia el oeste (misma latitud)."""
    km = millas * MN_KM
    km_por_grado_lon = 111.32 * math.cos(math.radians(CALETA_LAT))
    return round(CALETA_LAT, 4), round(CALETA_LON - km / km_por_grado_lon, 4)


PUNTOS = {
    "costa_2mn": punto_al_oeste(2),
    "oeste_5mn": punto_al_oeste(5),
    "oeste_12mn": punto_al_oeste(12),  # zona de la demo ("12 millas al oeste")
    "oeste_20mn": punto_al_oeste(20),
}

# Tongoy (piloto): la bahía abre al norte/noroeste; Punta Lengua de Vaca cierra por el oeste.
TONGOY_LAT, TONGOY_LON = -30.2563, -71.4993


def desde_tongoy(millas: float, rumbo: float) -> tuple[float, float]:
    """Punto a `millas` mn de Tongoy con rumbo verdadero `rumbo` (0 = norte, 270 = oeste)."""
    km, r = millas * MN_KM, math.radians(rumbo)
    return (round(TONGOY_LAT + km * math.cos(r) / 111.32, 4),
            round(TONGOY_LON + km * math.sin(r) / (111.32 * math.cos(math.radians(TONGOY_LAT))), 4))


PUNTOS_TONGOY = {
    "tongoy_noroeste_4mn": desde_tongoy(4, 315),
    "tongoy_oeste_8mn": desde_tongoy(8, 290),     # demo: "8 millas al oeste" (al norte de Lengua de Vaca)
    "tongoy_noroeste_15mn": desde_tongoy(15, 300),
}

MARINE_VARS = [
    "wave_height", "wave_period", "wave_direction",
    "swell_wave_height", "wind_wave_height",
    "ocean_current_velocity", "ocean_current_direction",
    "sea_level_height_msl",  # marea (incluye barómetro invertido)
]
WIND_VARS = ["wind_speed_10m", "wind_direction_10m", "wind_gusts_10m"]

FIXTURES = Path("backend/fixtures")


def get_json(base: str, params: dict) -> dict:
    url = f"{base}?{urllib.parse.urlencode(params)}"
    try:
        with urllib.request.urlopen(url, timeout=20) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:  # Open-Meteo explica el error en el body
        raise SystemExit(f"Error {e.code} en {url}\n{e.read().decode()}")
    data["_url"] = url  # para reproducir la consulta
    return data


def nulls(data: dict, variables: list[str]) -> dict[str, float]:
    h = data.get("hourly", {})
    out = {}
    for v in variables:
        serie = h.get(v)
        out[v] = 100.0 if not serie else round(100 * sum(x is None for x in serie) / len(serie), 1)
    return out


def maximo(data: dict, var: str):
    vals = [x for x in data.get("hourly", {}).get(var, []) if x is not None]
    return max(vals) if vals else None


def pedir_marine(lat: float, lon: float) -> dict:
    base_params = {
        "latitude": lat, "longitude": lon,
        "hourly": ",".join(MARINE_VARS),
        "timezone": "America/Santiago", "forecast_days": 3,
    }
    data = get_json("https://marine-api.open-meteo.com/v1/marine", base_params)
    if any(p > 0 for p in nulls(data, ["wave_height", "ocean_current_velocity"]).values()):
        print(f"   nulls en ({lat},{lon}) → reintento con models=best_match")
        data = get_json("https://marine-api.open-meteo.com/v1/marine",
                        {**base_params, "models": "best_match"})
    return data


def pedir_viento(lat: float, lon: float) -> dict:
    return get_json("https://api.open-meteo.com/v1/forecast", {
        "latitude": lat, "longitude": lon,
        "hourly": ",".join(WIND_VARS),
        "wind_speed_unit": "kn",
        "timezone": "America/Santiago", "forecast_days": 3,
    })


def main():
    import sys
    FIXTURES.mkdir(parents=True, exist_ok=True)
    resumen = []
    puntos = PUNTOS_TONGOY if sys.argv[1:] == ["tongoy"] else PUNTOS
    for nombre, (lat, lon) in puntos.items():
        print(f"→ {nombre} ({lat}, {lon})")
        marine = pedir_marine(lat, lon)
        viento = pedir_viento(lat, lon)
        (FIXTURES / f"marine_{nombre}.json").write_text(json.dumps(marine, indent=1))
        (FIXTURES / f"viento_{nombre}.json").write_text(json.dumps(viento, indent=1))

        n = {**nulls(marine, MARINE_VARS), **nulls(viento, WIND_VARS)}
        cur_unit = marine.get("hourly_units", {}).get("ocean_current_velocity")
        resumen.append({
            "punto": nombre, "lat": lat, "lon": lon,
            "celda_usada": (marine.get("latitude"), marine.get("longitude")),
            "nulls_%": {k: v for k, v in n.items() if v > 0} or "ninguno",
            "ola_max_m": maximo(marine, "wave_height"),
            "rafaga_max_kn": maximo(viento, "wind_gusts_10m"),
            f"corriente_max_{cur_unit}": maximo(marine, "ocean_current_velocity"),
            "marea_rango_m": (
                min(x for x in marine["hourly"]["sea_level_height_msl"] if x is not None),
                maximo(marine, "sea_level_height_msl"),
            ) if maximo(marine, "sea_level_height_msl") is not None else None,
        })

    print("\n================ RESUMEN ================")
    for r in resumen:
        print(json.dumps(r, ensure_ascii=False))
    print("\nConvenciones (según docs de Open-Meteo):")
    print(" - wind_direction_10m: DESDE dónde viene el viento (meteorológica)")
    print(" - ocean_current_direction: HACIA dónde va la corriente (0° = hacia el norte)")
    print(" - ocean_current_velocity viene en km/h por defecto → convertir a m/s (/3.6) en deriva.py")
    print(f"\nFixtures guardados en {FIXTURES.resolve()}")


if __name__ == "__main__":
    main()
