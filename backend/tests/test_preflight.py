"""GET /api/demo/preflight: checklist sin enviar mensajes ni hacer llamadas."""
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import config, db
from backend.main import app
from backend.seed import seed
from backend.servicios import notificaciones, preflight, scheduler, transcripcion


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
    def get(url, **k):
        if url == preflight.GROQ_MODELOS_URL:
            return Resp(data={"data": [{"id": transcripcion.MODELO}]})
        return Resp(data={"ok": True} if url.endswith("/health") else None)

    monkeypatch.setattr(preflight, "_http_get", get)
    monkeypatch.setattr(config, "GROQ_API_KEY", "gsk_prueba")  # notas de voz: Groq siempre (sin clave = ❌)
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
    assert c["Transcripción de audio"]["estado"] == "✅"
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


# ------------------------------------------------------------------ ElevenLabs (solo GET)
NUM_ID, AG_P, AG_F = "phnum_1", "agent_p", "agent_f"


def _eleven(monkeypatch, numeros=None, status_numeros=200, agentes=(AG_P, AG_F)):
    monkeypatch.setattr(config, "ELEVENLABS_API_KEY", "sk_test")
    monkeypatch.setattr(config, "ELEVENLABS_AGENT_ID", AG_P)
    monkeypatch.setattr(config, "ELEVENLABS_PHONE_NUMBER_ID", NUM_ID)
    monkeypatch.setenv("ELEVENLABS_FAMILY_AGENT_ID", AG_F)
    if numeros is None:
        numeros = [{"phone_number_id": NUM_ID, "phone_number": "+15550001", "provider": "twilio",
                    "supports_outbound": True, "assigned_agent": {"agent_id": AG_P, "agent_name": "Pescador"}}]
    vistos = []

    def get(url, **k):
        vistos.append((url, k.get("headers", {}).get("xi-api-key")))
        if url.endswith("/v1/convai/phone-numbers"):
            if status_numeros != 200:
                return Resp(status_numeros, {"detail": {"message": "The API key you used is missing the permission convai_read"}})
            return Resp(200, numeros)
        agente = url.rsplit("/", 1)[-1]
        return Resp(200, {"name": f"Agente {agente}"}) if agente in agentes else Resp(404, {"detail": "Not found"})

    monkeypatch.setattr(preflight, "_http_get", get)
    return vistos


def test_elevenlabs_ok(pf, monkeypatch):
    vistos = _eleven(monkeypatch)
    c = preflight.check_elevenlabs()
    assert c["estado"] == "✅", c["detalle"]
    assert "+15550001" in c["detalle"] and "twilio" in c["detalle"] and "Pescador" in c["detalle"]
    assert all(k == "sk_test" for _, k in vistos) and len(vistos) == 3  # solo GET: números + 2 agentes


def test_elevenlabs_sin_permiso_convai_bloquea_con_llamadas_reales(pf, monkeypatch):
    _eleven(monkeypatch, status_numeros=401)
    monkeypatch.setattr(config, "LLAMADAS_REALES", True)
    c = preflight.check_elevenlabs()
    assert c["estado"] == "❌" and c["bloqueante"] and "convai_read" in c["detalle"] and "401" in c["detalle"]
    monkeypatch.setattr(config, "LLAMADAS_REALES", False)
    assert preflight.check_elevenlabs()["estado"] == "⚠️"


@pytest.mark.parametrize("numeros, agentes, esperado", [
    ([], (AG_P, AG_F), "PHONE_NUMBER_ID no existe"),
    ([{"phone_number_id": NUM_ID, "provider": "sip_trunk", "supports_outbound": True,
       "assigned_agent": {"agent_id": AG_P}}], (AG_P, AG_F), "no Twilio"),
    ([{"phone_number_id": NUM_ID, "provider": "twilio", "supports_outbound": False,
       "assigned_agent": {"agent_id": AG_P}}], (AG_P, AG_F), "salientes"),
    ([{"phone_number_id": NUM_ID, "provider": "twilio", "assigned_agent": None}], (AG_P, AG_F), "no tiene agente asignado"),
    (None, (AG_P,), "ELEVENLABS_FAMILY_AGENT_ID no existe"),
])
def test_elevenlabs_detecta_cada_problema(pf, monkeypatch, numeros, agentes, esperado):
    _eleven(monkeypatch, numeros=numeros, agentes=agentes)
    c = preflight.check_elevenlabs()
    assert c["estado"] == "⚠️" and esperado.lower() in c["detalle"].lower(), c["detalle"]


# ------------------------------------------------------------------ aviso a botes cercanos (no bloquea)
def test_aviso_botes_visible_en_preflight(pf, monkeypatch):
    monkeypatch.setattr(config, "AVISO_BOTES_CERCANOS", False)  # no depender del .env local
    monkeypatch.setattr(config, "AVISO_BOTES_CERCANOS_PEDIDO", False)
    c, = [c for c in preflight.preflight()["checks"] if c["check"] == "Aviso a botes cercanos"]
    assert "AVISO_BOTES_CERCANOS=false" in c["detalle"] and not c["bloqueante"]
    monkeypatch.setattr(config, "AVISO_BOTES_CERCANOS", True)
    monkeypatch.setattr(config, "RADIO_AVISO_BOTES_MN", 7.5)
    monkeypatch.setattr(config, "TELEFONOS_PERMITIDOS", ["+56900000002"])
    c = preflight.check_aviso_botes()
    assert c["estado"] == "✅" and "ACTIVO" in c["detalle"] and "7.5 mn" in c["detalle"] and "sin llamadas" in c["detalle"]


def test_aviso_botes_siempre_desactivado_en_piloto(pf, monkeypatch):
    monkeypatch.setattr(config, "MODO_PILOTO", True)
    monkeypatch.setattr(config, "AVISO_BOTES_CERCANOS_PEDIDO", True)
    monkeypatch.setattr(config, "AVISO_BOTES_CERCANOS", True)
    c = preflight.check_aviso_botes()
    assert "DESACTIVADO" in c["detalle"] and "MODO_PILOTO" in c["detalle"] and "se ignora" in c["detalle"]


def test_config_apaga_aviso_botes_en_piloto(monkeypatch):
    import importlib
    antes = dict(vars(config))
    monkeypatch.setenv("MODO_PILOTO", "true")
    monkeypatch.setenv("AVISO_BOTES_CERCANOS", "true")
    monkeypatch.setenv("RADIO_AVISO_BOTES_MN", "4")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    try:
        importlib.reload(config)
        assert config.AVISO_BOTES_CERCANOS_PEDIDO is True and config.AVISO_BOTES_CERCANOS is False
        assert config.RADIO_AVISO_BOTES_MN == 4.0
        monkeypatch.setenv("MODO_PILOTO", "false")
        importlib.reload(config)
        assert config.AVISO_BOTES_CERCANOS is True
    finally:
        vars(config).update(antes)
