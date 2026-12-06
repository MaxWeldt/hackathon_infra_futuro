"""Tests de riesgo.py sin internet: se reemplaza la API por datos sintéticos."""
import json
from datetime import datetime, timedelta

import pytest

from backend.servicios import riesgo

DESDE = datetime(2026, 12, 6, 6, 0)
HASTA = datetime(2026, 12, 6, 18, 0)


def fake_openmeteo(olas, rafagas, inicio="2026-12-06T00:00"):
    t0 = datetime.fromisoformat(inicio)
    horas = [t0.replace(hour=h).isoformat(timespec="minutes") for h in range(len(olas))]
    marine = {"latitude": -36.62, "longitude": -73.37,
              "hourly": {"time": horas, "wave_height": olas, "swell_wave_height": olas,
                         "sea_level_height_msl": [0.3] * len(olas)}}
    viento = {"latitude": -36.62, "longitude": -73.37,
              "hourly": {"time": horas, "wind_speed_10m": [r * 0.7 for r in rafagas],
                         "wind_direction_10m": [200] * len(olas), "wind_gusts_10m": rafagas}}
    return marine, viento


@pytest.fixture(autouse=True)
def limpiar_cache():
    riesgo._cache.clear()


def con_api(monkeypatch, olas, rafagas):
    monkeypatch.setattr(riesgo, "_pedir_api", lambda lat, lon: fake_openmeteo(olas, rafagas))


def test_verde(monkeypatch):
    con_api(monkeypatch, [1.0] * 24, [12] * 24)
    r = riesgo.evaluar(-36.62, -73.33, DESDE, HASTA)
    assert r["semaforo"] == "verde"
    assert r["fuente"] == "api"
    assert len(r["serie"]) == 13  # 06:00..18:00


def test_amarillo_por_rafaga(monkeypatch):
    rafagas = [12] * 24
    rafagas[15] = 24
    con_api(monkeypatch, [1.2] * 24, rafagas)
    r = riesgo.evaluar(-36.62, -73.33, DESDE, HASTA)
    assert r["semaforo"] == "amarillo"
    assert r["hora_peor"] == "15:00"
    assert "15:00" in r["razon"] and "24 nudos" in r["razon"]


def test_rojo_por_ola(monkeypatch):
    olas = [1.5] * 24
    olas[10] = 3.2
    con_api(monkeypatch, olas, [15] * 24)
    r = riesgo.evaluar(-36.62, -73.33, DESDE, HASTA)
    assert r["semaforo"] == "rojo"
    assert r["razon"].startswith("No salga")


def test_ignora_lo_que_esta_fuera_de_la_ventana(monkeypatch):
    rafagas = [12] * 24
    rafagas[22] = 40  # 22:00, después del regreso
    con_api(monkeypatch, [1.0] * 24, rafagas)
    assert riesgo.evaluar(-36.62, -73.33, DESDE, HASTA)["semaforo"] == "verde"


def test_amarillo_por_empeoramiento(monkeypatch):
    rafagas = [5] * 24
    rafagas[14] = 17  # bajo 20, pero sube 12 kn dentro de la ventana
    con_api(monkeypatch, [1.0] * 24, rafagas)
    assert riesgo.evaluar(-36.62, -73.33, DESDE, HASTA)["semaforo"] == "amarillo"


def test_fallback_a_fixture_si_falla_la_api(monkeypatch, tmp_path):
    marine, viento = fake_openmeteo([1.0] * 24, [25] * 24, inicio="2026-12-05T00:00")  # fixture de AYER
    (tmp_path / "marine_oeste_12mn.json").write_text(json.dumps(marine))
    (tmp_path / "viento_oeste_12mn.json").write_text(json.dumps(viento))
    monkeypatch.setattr(riesgo, "FIXTURES", tmp_path)

    def caida(lat, lon):
        raise ConnectionError("sin internet")
    monkeypatch.setattr(riesgo, "_pedir_api", caida)

    r = riesgo.evaluar(-36.62, -73.33, DESDE, HASTA)
    assert r["fuente"] == "fixture"
    assert r["semaforo"] == "amarillo"  # 25 kn
    assert len(r["serie"]) == 13         # usó las mismas horas del día anterior


def test_endpoint(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from backend.routers.riesgo import router

    con_api(monkeypatch, [1.0] * 24, [12] * 24)
    app = FastAPI()
    app.include_router(router)
    r = TestClient(app).get("/api/riesgo", params={
        "lat": -36.62, "lon": -73.33, "desde": "2026-12-06T06:00", "hasta": "2026-12-06T18:00"})
    assert r.status_code == 200
    assert set(r.json()) >= {"semaforo", "razon", "max_ola_m", "max_rafaga_kn", "hora_peor", "serie"}


def test_reloj_simulado_fuera_del_pronostico_igual_tiene_datos(monkeypatch):
    """Con DEMO_SPEED el reloj se adelanta días: no debe caer en 'No tengo datos del mar'."""
    con_api(monkeypatch, olas=[1.0] * 24, rafagas=[10] * 24)  # datos solo del 06/12
    desde = DESDE + timedelta(days=10)
    r = riesgo.evaluar(-36.6, -73.3, desde, desde + timedelta(hours=4))
    assert r["max_ola_m"] is not None and r["serie"]
