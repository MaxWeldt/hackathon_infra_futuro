"""GET /api/demo/preflight: checklist sin enviar mensajes ni hacer llamadas."""
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import config, db
from backend.main import app
from backend.seed import seed
from backend.servicios import notificaciones, preflight, scheduler


class Resp:
    def __init__(self, status=200, data=None):
        self.status_code, self._data = status, data if data is not None else {"hourly": {}}

    def json(self):
        return self._data


@pytest.fixture()
def pf(monkeypatch):
    db.usar_engine("sqlite://")
    seed(reset=True)
    llamadas = []
    monkeypatch.setattr(notificaciones, "enviar_whatsapp", lambda *a, **k: llamadas.append(("wa", a)))
    monkeypatch.setattr(notificaciones, "llamar", lambda *a, **k: llamadas.append(("call", a)))
    monkeypatch.setattr(preflight, "_http_get", lambda url, **k: Resp(data={"ok": True} if url.endswith("/health") else None))
    monkeypatch.setattr(config, "SCHEDULER_ACTIVO", True)
    monkeypatch.setattr(config, "PUBLIC_BASE_URL", "https://demo.ngrok.app")
    monkeypatch.setitem(scheduler.ESTADO, "corriendo", True)
    monkeypatch.setitem(scheduler.ESTADO, "ultimo_tick", time.time())
    monkeypatch.setitem(scheduler.ESTADO, "ticks", 5)
    monkeypatch.setitem(scheduler.ESTADO, "ultimo_error", None)
    return llamadas


def _por_nombre(r):
    return {c["check"]: c for c in r["checks"]}


def test_preflight_simulado_esta_listo_y_no_envia_nada(pf):
    r = TestClient(app).get("/api/demo/preflight").json()
    c = _por_nombre(r)
    assert r["listo"] is True, r["bloqueantes"]
    assert {"Base de datos", "Scheduler", "Reloj simulado", "WhatsApp", "Llamadas", "Credenciales Twilio",
            "Credenciales ElevenLabs", "LLM (Velum)", "Open-Meteo", "PUBLIC_BASE_URL", "Cuota"} <= set(c)
    assert c["Base de datos"]["estado"] == "✅" and c["Scheduler"]["estado"] == "✅"
    assert c["WhatsApp"]["estado"] == "⚠️" and c["Llamadas"]["estado"] == "⚠️"
    assert "DEMO_SPEED" in c["Reloj simulado"]["detalle"]
    assert pf == []  # ni mensajes ni llamadas


def test_preflight_detecta_fallas_bloqueantes(pf, monkeypatch):
    monkeypatch.setattr(config, "WHATSAPP_REAL", True)  # sin destino demo
    monkeypatch.setattr(config, "LLAMADAS_REALES", True)
    monkeypatch.setattr(config, "ELEVENLABS_API_KEY", "")
    monkeypatch.setattr(config, "PUBLIC_BASE_URL", "http://localhost:8000")
    monkeypatch.setitem(scheduler.ESTADO, "ultimo_tick", time.time() - 120)
    r = preflight.preflight()
    assert r["listo"] is False
    assert {"WhatsApp", "Credenciales ElevenLabs", "PUBLIC_BASE_URL", "Scheduler"} <= set(r["bloqueantes"])


def test_open_meteo_caido_usa_fixture_sin_bloquear(pf, monkeypatch):
    def falla(url, **k):
        raise httpx.ConnectTimeout("timeout")

    monkeypatch.setattr(preflight, "_http_get", falla)
    c = preflight.check_open_meteo()
    assert c["estado"] == "⚠️" and "fixtures" in c["detalle"] and c["ok"]
    assert preflight.check_public_url()["estado"] == "❌"


def test_cuota_agotada_bloquea(pf, monkeypatch):
    monkeypatch.setattr(config, "WHATSAPP_CUOTA_DIARIA", 1)
    monkeypatch.setattr(config, "WHATSAPP_REAL", True)
    monkeypatch.setattr(config, "WHATSAPP_DESTINO_DEMO", "+56911111111")
    from backend.servicios import envios

    envios.whatsapp("+56911111111", "hola")
    r = preflight.preflight()
    assert "Cuota" in r["bloqueantes"]
