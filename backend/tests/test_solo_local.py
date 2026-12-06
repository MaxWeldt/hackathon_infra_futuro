"""Controles de demo y "Resolver alerta": solo desde el propio PC. Por ngrok (o desde otro equipo) → 403.
Los webhooks y las lecturas del dashboard siguen funcionando por ngrok."""
import pytest
from fastapi.testclient import TestClient

from backend import config
from backend.main import app
from backend.seed import seed
from backend.servicios import telegram

NGROK = {"X-Forwarded-For": "200.1.2.3", "X-Forwarded-Proto": "https"}  # ngrok entra por 127.0.0.1 con esta cabecera
PROTEGIDOS = ["/api/demo/reset", "/api/demo/avanzar?minutos=1", "/api/demo/velocidad?x=60",
              "/api/demo/simular_silencio/1", "/api/demo/escalar/1", "/api/viajes/1/resolver?motivo=x"]


@pytest.fixture()
def db_demo():
    from backend import db

    db.usar_engine("sqlite://")
    seed(reset=True)


def cliente(host: str) -> TestClient:
    return TestClient(app, client=(host, 50000))


@pytest.mark.parametrize("ruta", PROTEGIDOS)
def test_por_ngrok_responde_403(db_demo, ruta):
    r = cliente("127.0.0.1").post(ruta, headers=NGROK)
    assert r.status_code == 403 and "PC del servidor" in r.json()["detail"]


@pytest.mark.parametrize("ruta", PROTEGIDOS)
@pytest.mark.parametrize("cabecera", ["X-Forwarded-For", "Forwarded", "X-Real-IP"])
def test_cualquier_cabecera_de_proxy_bloquea(db_demo, ruta, cabecera):
    assert cliente("127.0.0.1").post(ruta, headers={cabecera: "200.1.2.3"}).status_code == 403


@pytest.mark.parametrize("ruta", PROTEGIDOS)
def test_desde_otro_equipo_responde_403(db_demo, ruta):
    assert cliente("200.1.2.3").post(ruta).status_code == 403


@pytest.mark.parametrize("host", ["127.0.0.1", "::1"])
@pytest.mark.parametrize("ruta", PROTEGIDOS)
def test_desde_el_propio_pc_funciona(db_demo, ruta, host):
    assert cliente(host).post(ruta).status_code != 403  # 200, 404 o 409 según el estado: nunca bloqueado


def test_lecturas_del_dashboard_siguen_publicas(db_demo):
    c = cliente("127.0.0.1")
    for ruta in ("/api/viajes", "/api/reloj", "/api/viajes/1", "/api/viajes/1/sar", "/api/demo/cuota"):
        assert c.get(ruta, headers=NGROK).status_code == 200, ruta


def test_webhooks_siguen_funcionando_por_ngrok(db_demo, monkeypatch):
    c = cliente("127.0.0.1")
    # llamadas (ElevenLabs)
    r = c.post("/webhooks/llamada_resultado", headers=NGROK, json={"viaje_id": 1, "contesto": True, "estado": "ok"})
    assert r.status_code == 200 and r.json() == {"ok": True}
    # WhatsApp (Twilio)
    assert c.post("/webhooks/whatsapp", headers=NGROK, data={"From": "", "Body": ""}).status_code == 200
    # Telegram
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setattr(config, "TELEGRAM_WEBHOOK_SECRET", "s")
    enviados = []
    monkeypatch.setattr(telegram, "api", lambda m, **p: enviados.append(m) or {"message_id": 1})
    update = {"update_id": 1, "message": {"message_id": 1, "chat": {"id": 9, "type": "private"},
                                          "from": {"id": 9, "first_name": "X"}, "text": "/start"}}
    r = c.post("/webhooks/telegram", json=update, headers={**NGROK, "X-Telegram-Bot-Api-Secret-Token": "s"})
    assert r.status_code == 200 and "sendMessage" in enviados
