import pytest
from fastapi.testclient import TestClient

from backend import db
from backend.main import app
from backend.seed import seed


@pytest.fixture()
def client():
    db.usar_engine("sqlite://")  # DB en memoria
    seed(reset=True)
    with TestClient(app) as c:
        yield c


def test_viajes_devuelve_2(client):
    r = client.get("/api/viajes")
    assert r.status_code == 200
    viajes = r.json()
    assert len(viajes) == 2
    v = viajes[0]
    assert v["estado"] == "EN_MAR"
    assert v["embarcacion"]["nombre"] and v["pescador"]["telefono_e164"].startswith("+569")
    assert -30.3 < v["ultima_lat"] < -30.0 and v["ultima_lon"] < -71.6  # en el mar, al oeste de Tongoy


def test_detalle_con_eventos_ordenados(client):
    d = client.get("/api/viajes/1").json()
    ts = [e["ts"] for e in d["eventos"]]
    assert ts == sorted(ts) and len(ts) == 2
    assert client.get("/api/viajes/999").status_code == 404


def test_seed_idempotente(client):
    assert seed(reset=False) is False
    assert len(client.get("/api/viajes").json()) == 2


def test_reloj(client):
    r = client.get("/api/reloj").json()
    assert "ahora" in r and r["demo_speed"] > 0
