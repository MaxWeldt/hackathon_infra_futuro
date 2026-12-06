"""Sanity checks de la deriva (PLAN T-R4). Sin red: forzantes constantes o fixtures."""
import time
from datetime import datetime, timezone

import numpy as np
from scipy.spatial import ConvexHull

from backend.servicios import deriva

T0 = datetime(2026, 12, 5, 15, 0, tzinfo=timezone.utc).timestamp()


def serie(u: float, v: float) -> deriva.Serie:
    t = np.array([T0 - 86400, T0 + 86400])
    return t, np.array([u, u]), np.array([v, v])


def centro(u_corr=0.0, v_corr=0.0, u_viento=0.0, v_viento=0.0, alpha=0.02, horas=6):
    nube = deriva.monte_carlo(serie(u_viento, v_viento), serie(u_corr, v_corr), T0, [horas], alpha, 2000)[horas]
    return nube.mean(axis=0)


def test_sin_forzantes_queda_centrada():
    assert np.linalg.norm(centro()) < 100  # metros; el ruido no desplaza el centro


def test_corriente_norte_mueve_al_norte():
    x, y = centro(v_corr=0.5)  # 0.5 m/s · 6 h ≈ 10.8 km
    assert abs(y - 10_800) < 300 and abs(x) < 300


def test_viento_desde_el_oeste_empuja_al_este():
    viento, _ = deriva._a_vectores(
        {"hourly": {"time": ["2026-12-05T12:00"], "ocean_current_velocity": [0], "ocean_current_direction": [0]}},
        {"hourly": {"time": ["2026-12-05T12:00"], "wind_speed_10m": [20], "wind_direction_10m": [270]}},
    )
    assert viento[1][0] > 10 and abs(viento[2][0]) < 1e-9  # u este positivo, v ≈ 0


def test_corriente_hacia_el_sur_en_kmh():
    _, corr = deriva._a_vectores(
        {"hourly": {"time": ["2026-12-05T12:00"], "ocean_current_velocity": [3.6], "ocean_current_direction": [180]}},
        {"hourly": {"time": ["2026-12-05T12:00"], "wind_speed_10m": [0], "wind_direction_10m": [0]}},
    )
    assert abs(corr[2][0] + 1.0) < 1e-9  # 3.6 km/h hacia el sur = -1 m/s norte


def test_mas_horas_mas_area():
    nubes = deriva.monte_carlo(serie(0, 0), serie(0, 0), T0, [1, 3, 6], 0.02, 2000)
    areas = [ConvexHull(deriva._envolvente(nubes[h], 0.9)).volume for h in (1, 3, 6)]
    assert areas[0] < areas[1] < areas[2]


def test_contrato_y_tiempo_con_fixture(monkeypatch):
    def sin_red(*a):
        raise RuntimeError("sin red")

    monkeypatch.setattr(deriva, "_pedir_api", sin_red)
    deriva._forzantes.cache_clear()
    ini = time.perf_counter()
    r = deriva.simular(-36.62, -73.33, datetime(2026, 12, 5, 18, 0))
    assert time.perf_counter() - ini < 2
    assert r["fuente"] == "fixture" and [x["horas"] for x in r["resultados"]] == [1, 3, 6]
    for x in r["resultados"]:
        lat, lon = x["centro"]
        assert -37.5 < lat < -36 and -74.5 < lon < -72.5  # [lat, lon], cerca de Talcahuano
        assert len(x["poligono_50"]) >= 3 and len(x["poligono_90"]) >= 3
        assert all(len(p) == 2 for p in x["poligono_90"])


def test_reloj_simulado_fuera_del_pronostico_usa_la_misma_hora():
    t = T0 + np.arange(0, 48) * 3600.0  # 2 días de datos, corriente que cambia con la hora
    corr = (t, np.zeros_like(t), np.sin(2 * np.pi * (t - T0) / 86400))
    quieto = (t, np.zeros_like(t), np.zeros_like(t))
    adentro = T0 + 3 * 3600
    afuera = adentro + 10 * 86400  # reloj simulado 10 días adelante
    t_corrido = deriva._dentro_del_pronostico(quieto, corr, afuera, 6)
    assert t[0] <= t_corrido and t_corrido + 6 * 3600 <= t[-1] and (t_corrido - adentro) % 86400 == 0
