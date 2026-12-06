"""Controles de la demo: reset determinista, avanzar el reloj y cambiar la velocidad."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from backend import config, db, reloj
from backend.main import app
from backend.models import Caleta, Embarcacion, Estado, Evento, Pescador, Viaje
from backend.webhooks import whatsapp


@pytest.fixture()
def cli(monkeypatch):
    db.usar_engine("sqlite://")
    monkeypatch.setattr(config, "DEMO_SPEED", 60.0)
    yield TestClient(app)
    reloj.reset()


def _foto() -> dict:
    """Todo el contenido de la DB, sin lo que depende del instante del reset."""
    with Session(db.engine) as s:
        return {
            m.__name__: [r.model_dump() for r in s.exec(select(m).order_by(m.id)).all()]
            for m in (Caleta, Pescador, Embarcacion, Viaje, Evento)
        }


def test_reset_dos_veces_deja_el_mismo_estado(cli):
    r1 = cli.post("/api/demo/reset").json()
    whatsapp.BORRADORES["+56911111111"] = {"intencion": "zarpe"}  # basura de la demo anterior
    cli.post("/webhooks/whatsapp", data={"From": "whatsapp:+56911111111", "MessageSid": "SMr1",
                                         "Body": "salgo 10 millas al oeste, vamos 3, vuelvo a las 5"})
    cli.post("/api/demo/avanzar", params={"minutos": 90})
    cli.post("/api/demo/reset")
    foto1 = _foto()
    r2 = cli.post("/api/demo/reset").json()
    foto2 = _foto()
    assert foto1 == foto2
    assert r1["ahora"][11:16] == r2["ahora"][11:16] == "10:00"
    assert whatsapp.BORRADORES == {}
    viajes = foto2["Viaje"]
    assert viajes and all(v["fantasma"] for v in viajes)  # sin viajes reales abiertos
    ahora = reloj.a_local(reloj.ahora())
    assert ahora.hour == 10 and ahora.minute <= 1


def test_avanzar_muestra_el_pedido_de_checkin(cli):
    cli.post("/api/demo/reset")
    with Session(db.engine) as s:  # un viaje "real" (no fantasma) en el mar
        v = s.get(Viaje, 1)
        v.fantasma = False
        s.add(v)
        s.commit()
    r = cli.post("/api/demo/avanzar", params={"minutos": config.INTERVALO_CHECKIN_MIN_DEFAULT}).json()
    assert r["ok"] and r["ahora"][11:16] == "12:00"
    with Session(db.engine) as s:
        v = s.get(Viaje, 1)
        assert v.checkin_pedido_ts is not None and v.estado == Estado.EN_MAR  # pide check-in, aún no ATRASADO
        pedidos = s.exec(select(Evento).where(Evento.viaje_id == 1, Evento.tipo == "checkin_pedido")).all()
    assert len(pedidos) == 1


def test_avanzar_valida_minutos(cli):
    assert cli.post("/api/demo/avanzar", params={"minutos": 0}).status_code == 422
    assert cli.post("/api/demo/avanzar").status_code == 422


def test_velocidad_en_caliente_sin_saltos(cli):
    cli.post("/api/demo/reset")
    antes = reloj.ahora()
    r = cli.post("/api/demo/velocidad", params={"x": 1}).json()
    assert r["demo_speed"] == 1.0 and r["anterior"] == 60.0 and config.DEMO_SPEED == 1.0
    despues = reloj.ahora()
    assert timedelta(0) <= despues - antes < timedelta(seconds=30)  # no salta
    assert cli.get("/api/reloj").json()["demo_speed"] == 1.0
    assert cli.post("/api/demo/velocidad", params={"x": 0}).status_code == 422
