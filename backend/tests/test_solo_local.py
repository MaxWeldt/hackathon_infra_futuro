"""Controles de demo y "Resolver alerta": solo desde el propio PC. Por ngrok (o desde otro equipo) → 403.
Los webhooks y las lecturas del dashboard siguen funcionando por ngrok."""
import re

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


# ------------------------------------------------------------------ candado extra: preflight, transcribir, deriva
EXTRA = [("GET", "/api/demo/preflight"), ("POST", "/transcribir"), ("POST", "/api/deriva")]


@pytest.mark.parametrize("metodo,ruta", EXTRA)
def test_extra_por_ngrok_o_desde_otro_equipo_responde_403(db_demo, metodo, ruta):
    assert cliente("127.0.0.1").request(metodo, ruta, headers=NGROK).status_code == 403
    assert cliente("200.1.2.3").request(metodo, ruta).status_code == 403


@pytest.mark.parametrize("metodo,ruta", EXTRA)
def test_extra_desde_el_propio_pc_funciona(db_demo, monkeypatch, metodo, ruta):
    from backend.servicios import preflight

    monkeypatch.setattr(preflight, "preflight", lambda: {"listo": True})  # sin red
    r = cliente("127.0.0.1").request(metodo, ruta)
    assert r.status_code != 403  # 200 (preflight), 422 (sin audio / sin cuerpo) o 503 (sin GROQ_API_KEY)


def test_deriva_local_responde(db_demo):
    r = cliente("127.0.0.1").post("/api/deriva", json={"lat": -30.25, "lon": -71.72, "t0": "2026-12-06T08:00:00"})
    assert r.status_code == 200 and r.json()["resultados"]


# ------------------------------------------------------------------ teléfonos enmascarados en las lecturas públicas
TELEFONO_COMPLETO = re.compile(r"\+\d{8,15}(?!\d)|(?<![\d+])56\d{9}(?!\d)")


def _lecturas(c: TestClient, headers: dict) -> dict[str, str]:
    return {ruta: c.get(ruta, headers=headers).text
            for ruta in ("/api/viajes", "/api/viajes/1", "/api/viajes/1/sar", "/api/demo/cuota")}


@pytest.fixture()
def con_datos_personales(db_demo, monkeypatch):
    """Teléfonos reales en todos lados: patrón, contactos, chat de Telegram, eventos, texto SAR y destino demo."""
    from sqlmodel import Session

    from backend import db
    from backend.models import Pescador
    from backend.servicios import viajes

    monkeypatch.setattr(config, "WHATSAPP_DESTINO_DEMO", "+56942165088")
    with Session(db.engine) as s:
        p = s.get(Pescador, 1)
        p.telegram_chat_id = 987654321
        s.add(p)
        viajes._evento(s, 1, "whatsapp_omitido", to="+56900000011", texto="aviso a 56942165088")
        s.commit()


def test_por_ngrok_los_telefonos_van_enmascarados(con_datos_personales):
    for ruta, cuerpo in _lecturas(cliente("127.0.0.1"), NGROK).items():
        assert not TELEFONO_COMPLETO.search(cuerpo), (ruta, TELEFONO_COMPLETO.search(cuerpo))
        assert "****" in cuerpo, ruta
        assert "987654321" not in cuerpo, ruta  # telegram_chat_id
    sar = cliente("127.0.0.1").get("/api/viajes/1/sar", headers=NGROK).json()
    assert sar["patron"]["telefono"] == "+569****0001" and "+569****0001" in sar["texto"]


def test_desde_otro_equipo_tambien_enmascara(con_datos_personales):
    assert not TELEFONO_COMPLETO.search(cliente("200.1.2.3").get("/api/viajes/1").text)


def test_desde_el_propio_pc_los_telefonos_van_completos(con_datos_personales):
    lecturas = _lecturas(cliente("127.0.0.1"), {})
    assert "+56900000001" in lecturas["/api/viajes"] and "987654321" in lecturas["/api/viajes"]
    assert "+56900000011" in lecturas["/api/viajes/1"] and "56942165088" in lecturas["/api/viajes/1"]
    assert "+56942165088" in lecturas["/api/demo/cuota"]
    assert cliente("127.0.0.1").get("/api/viajes/1/sar").json()["patron"]["telefono"] == "+56900000001"


def test_enmascarar_no_toca_fechas_coordenadas_ni_ids():
    from backend.seguridad import enmascarar

    datos = {"ts": "2026-12-06T06:49:00-03:00", "lat": -30.2572, "sid": "SMabc12345678901", "id": 7, "t": "+56942165088"}
    assert enmascarar(datos) == {**datos, "t": "+569****5088"}
