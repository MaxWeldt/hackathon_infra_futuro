"""Robustez: timeouts y 'error_externo' en servicios externos, riesgo con fixture, webhook sin 500,
y un solo viaje aunque lleguen dos mensajes seguidos del mismo número."""
import threading
import time

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from backend import config, db
from backend.main import app
from backend.models import Estado, Evento, Viaje
from backend.seed import seed
from backend.servicios import envios, externos, notificaciones, parser_llm, riesgo, viajes
from backend.servicios.riesgo import evaluar as riesgo_real  # antes de que conftest lo reemplace
from backend.webhooks import whatsapp

TEL = "+56911111111"
ZARPE = "salgo 10 millas al oeste, vamos 3, vuelvo a las 5"


@pytest.fixture()
def ctx(monkeypatch):
    db.usar_engine("sqlite://")
    seed(reset=True)
    whatsapp.BORRADORES.clear()
    reg = {"wa": [], "llamar": []}
    monkeypatch.setattr(notificaciones, "enviar_whatsapp", lambda to, texto, audio_url=None: reg["wa"].append((to, texto)))
    monkeypatch.setattr(notificaciones, "llamar", lambda to, modo, v: reg["llamar"].append(to) or "call-1")
    monkeypatch.setattr(config, "WHATSAPP_REAL", True)
    monkeypatch.setattr(config, "WHATSAPP_DESTINO_DEMO", TEL)
    monkeypatch.setattr(config, "LLAMADAS_REALES", True)
    monkeypatch.setattr(config, "TELEFONOS_PERMITIDOS", [TEL, "+56922222222"])
    monkeypatch.setattr(config, "NUMEROS_PERMITIDOS", {TEL, "+56922222222"})
    monkeypatch.setattr(externos, "TIMEOUTS", {k: 0.3 for k in externos.TIMEOUTS})
    return reg


def _viajes_de(tel=TEL) -> list[Viaje]:
    from backend.models import Pescador

    with Session(db.engine) as s:
        p = s.exec(select(Pescador).where(Pescador.telefono_e164 == tel)).first()
        return s.exec(select(Viaje).where(Viaje.pescador_id == p.id)).all() if p else []


def _errores(viaje_id: int) -> list[dict]:
    with Session(db.engine) as s:
        return [e.detalle_json for e in s.exec(select(Evento).where(Evento.viaje_id == viaje_id,
                                                                     Evento.tipo == "error_externo")).all()]


def _colgado(*a, **k):
    time.sleep(3)


# ------------------------------------------------------------------ Twilio / ElevenLabs
def test_twilio_colgado_corta_por_timeout_y_el_zarpe_sigue(ctx, monkeypatch):
    monkeypatch.setattr(notificaciones, "enviar_whatsapp", _colgado)
    t = time.time()
    whatsapp.procesar_mensaje(f"whatsapp:{TEL}", ZARPE)
    assert time.time() - t < 2.5  # no esperó los 3 s de Twilio
    (v,) = _viajes_de()
    assert v.estado == Estado.EN_MAR
    errores = _errores(v.id)
    assert errores and errores[0]["servicio"] == "twilio" and "sin respuesta" in errores[0]["error"]


def test_elevenlabs_falla_para_un_contacto_queda_error_externo_y_sigue(ctx, monkeypatch):
    from backend.models import Pescador

    with Session(db.engine) as s:
        p = s.get(Pescador, 1)
        p.contactos_emergencia = [{"nombre": "Malo", "telefono": "+56922222222", "relacion": "hijo"},
                                  {"nombre": "María", "telefono": TEL, "relacion": "esposa"}]
        s.add(p)
        s.commit()

    def llamar(to, modo, v):
        if to == "+56922222222":
            raise RuntimeError("HTTP 500 de ElevenLabs")
        ctx["llamar"].append(to)
        return "ok"

    monkeypatch.setattr(notificaciones, "llamar", llamar)
    with viajes.LOCK, Session(db.engine, expire_on_commit=False) as s:
        v = s.get(Viaje, 1)
        v.fantasma = False
        s.add(v)
        s.commit()
        viajes.transicionar(v, Estado.ALERTA_CALETA, "test", s)
    with Session(db.engine) as s:
        assert s.get(Viaje, 1).estado == Estado.ALERTA_CALETA
    (err,) = _errores(1)
    assert err["servicio"] == "elevenlabs" and err["telefono"] == "+56922222222" and "500" in err["error"]
    assert ctx["wa"] and ctx["llamar"] == [TEL]  # la esposa igual recibió WhatsApp y llamada


# ------------------------------------------------------------------ Open-Meteo → fixtures
def test_open_meteo_lento_usa_fixture(ctx, monkeypatch):
    def lento(lat, lon, desde, hasta, usar_fixture=False):
        if usar_fixture:
            return {"semaforo": "amarillo", "razon": "Ola 2.1 m (fixture)", "fuente": "fixture"}
        time.sleep(3)

    monkeypatch.setattr(riesgo, "evaluar", lento)
    t = time.time()
    whatsapp.procesar_mensaje(f"whatsapp:{TEL}", ZARPE)
    assert time.time() - t < 2.5
    (v,) = _viajes_de()
    assert v.semaforo == "amarillo"
    (err,) = _errores(v.id)
    assert err["servicio"] == "open_meteo" and err["respaldo"] == "fixture"


def test_open_meteo_caido_con_riesgo_real_usa_los_fixtures_de_rafa(ctx, monkeypatch):
    def caido(*a, **k):
        raise ConnectionError("Open-Meteo caído")

    monkeypatch.setattr(riesgo, "evaluar", riesgo_real)
    monkeypatch.setattr(riesgo, "_pedir_api", caido)
    monkeypatch.setattr(riesgo, "_cache", {})
    from datetime import timedelta

    from backend import reloj

    r, err = externos.evaluar_riesgo(-36.70, -73.25, reloj.ahora(), reloj.ahora() + timedelta(hours=6))
    assert r["fuente"] == "fixture" and r["semaforo"] in ("verde", "amarillo", "rojo")
    assert err["servicio"] == "open_meteo"


# ------------------------------------------------------------------ Velum
@pytest.mark.parametrize("falla", ["excepcion", "colgado"])
def test_velum_falla_o_se_cuelga_y_el_parser_usa_regex(ctx, monkeypatch, falla):
    monkeypatch.setattr(parser_llm, "llm_configurado", lambda: True)

    def roto(*a, **k):
        if falla == "colgado":
            time.sleep(3)
        raise RuntimeError("respuesta rara del proveedor")

    monkeypatch.setattr(parser_llm, "parsear_llm", roto)
    t = time.time()
    p = parser_llm.parsear(ZARPE, {"nombre": "Caleta Tumbes", "lat": -36.64, "lon": -73.09})
    assert time.time() - t < 2.5
    assert p["fuente"] == "regex" and p["intencion"] == "zarpe" and p["tripulantes"] == 3
    assert externos.ULTIMOS_ERRORES[-1]["servicio"] == "velum"


# ------------------------------------------------------------------ webhook nunca 500
def test_webhook_nunca_responde_500(ctx, monkeypatch):
    c = TestClient(app, raise_server_exceptions=False)
    raro = c.post("/webhooks/whatsapp", data={"From": f"whatsapp:{TEL}", "Body": "hola", "NumMedia": "abc",
                                              "Latitude": "norte", "MessageSid": "SMraro"})
    assert raro.status_code == 200 and raro.text == whatsapp.TWIML_VACIO
    assert c.post("/webhooks/whatsapp", content=b"\xff\xfe basura", headers={"content-type": "text/plain"}).status_code == 200

    def explota(*a, **k):
        raise RuntimeError("bug interno")

    monkeypatch.setattr(whatsapp, "_primera_vez", explota)
    assert c.post("/webhooks/whatsapp", data={"From": f"whatsapp:{TEL}", "Body": ZARPE}).status_code == 200
    monkeypatch.undo()


def test_error_interno_procesando_igual_responde_200_y_avisa(ctx, monkeypatch):
    def explota(*a, **k):
        raise RuntimeError("bug interno")

    monkeypatch.setattr(parser_llm, "parsear", explota)
    r = TestClient(app, raise_server_exceptions=False).post(
        "/webhooks/whatsapp", data={"From": f"whatsapp:{TEL}", "Body": ZARPE, "MessageSid": "SMbug"})
    assert r.status_code == 200
    assert ctx["wa"][-1] == (TEL, whatsapp.TXT_ERROR)


# ------------------------------------------------------------------ bloqueo por teléfono
def test_dos_zarpes_seguidos_del_mismo_numero_crean_un_solo_viaje(ctx, monkeypatch):
    def lento(lat, lon, desde, hasta, usar_fixture=False):
        time.sleep(0.15)  # ventana de carrera: ambos hilos "ven" que no hay viaje abierto
        return {"semaforo": "verde", "razon": "ok", "fuente": "api"}

    monkeypatch.setattr(riesgo, "evaluar", lento)
    hilos = [threading.Thread(target=whatsapp.procesar_mensaje, args=(f"whatsapp:{TEL}", ZARPE)) for _ in range(2)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(5)
    assert len(_viajes_de()) == 1
    textos = [t for _, t in ctx["wa"]]
    assert whatsapp.TXT_YA_EN_MAR in textos  # el segundo mensaje cuenta como check-in del viaje abierto
