"""Parser (solo fallback regex, sin LLM) y enrutamiento del webhook de WhatsApp."""
from datetime import datetime

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from backend import config, db, reloj
from backend.main import app
from backend.models import Estado, Viaje
from backend.seed import CALETAS as CALETAS_SEED, seed
from backend.servicios import envios, notificaciones, parser_llm, stt_tts
from backend.servicios.parser_llm import desplazar, parsear
from backend.webhooks import whatsapp

CALETAS = [{"id": i + 1, **c} for i, c in enumerate(CALETAS_SEED)]  # mismos ids que el seed
CALETA = next(c for c in CALETAS if c["nombre"] == "Caleta Tumbes")  # caleta del pescador en estos tests
MANANA_8AM = datetime(2026, 12, 5, 8, 0, tzinfo=parser_llm.zona_horaria())


@pytest.fixture(autouse=True)
def sin_llm_y_reloj_fijo(monkeypatch):
    monkeypatch.setattr(config, "VELUM_API_KEY", "")
    monkeypatch.setattr(reloj, "ahora", lambda: MANANA_8AM)
    monkeypatch.setattr(parser_llm, "caletas_db", lambda: CALETAS)


# ------------------------------------------------------------------ 8+ frases chilenas
FRASES = [
    # (texto, intencion, tripulantes, eta, millas, rumbo)
    ("Salgo de Tumbes a la jibia, unas 12 millas al oeste, vamos 4, vuelvo a las 6",
     "zarpe", 4, "18:00", 12, "O"),
    ("zarpamos con los cabros, somos cuatro, 8 millas al noroeste, volvemos como a las 5 de la tarde",
     "zarpe", 4, "17:00", 8, "NO"),
    ("Voy solo a la merluza, a unas 5 millas no más, vuelvo a las 14:30",
     "zarpe", 1, "14:30", 5, "O"),
    ("salimos tres a calar frente a la isla, volvemos a las seis y media",
     "zarpe", 3, "18:30", None, None),
    ("zarpo a las 5 de la mañana con otros 2 cabros, a 10 millas al sur",
     "zarpe", 3, None, 10, "S"),
    ("Todo bien por acá compadre, sin novedad", "checkin", None, None, None, None),
    ("Llegamos a la caleta, todo ok", "regreso", None, None, None, None),
    ("ya estoy en tierra", "regreso", None, None, None, None),
    ("AUXILIO nos volcamos, hombre al agua!!", "emergencia", None, None, None, None),
    ("Se nos paró el motor y está entrando agua, necesitamos ayuda", "emergencia", None, None, None, None),
]


@pytest.mark.parametrize("texto,intencion,trip,eta,millas,rumbo", FRASES)
def test_frases(texto, intencion, trip, eta, millas, rumbo):
    r = parsear(texto, CALETA)
    assert r["fuente"] == "regex"
    assert r["intencion"] == intencion
    assert r["es_emergencia"] == (intencion == "emergencia")
    assert r["tripulantes"] == trip
    assert r["eta_local"] == eta
    assert r["millas"] == millas
    assert r["rumbo"] == rumbo
    for k in ("intencion", "zona_desc", "zona_lat", "zona_lon", "tripulantes", "eta_local", "faltantes", "es_emergencia"):
        assert k in r  # contrato 8.2


def test_faltantes_en_zarpe():
    assert parsear(FRASES[0][0], CALETA)["faltantes"] == []
    assert parsear(FRASES[3][0], CALETA)["faltantes"] == [parser_llm.FALTA_ZONA]  # "frente a la isla"
    assert parsear(FRASES[4][0], CALETA)["faltantes"] == [parser_llm.FALTA_ETA]  # 5 AM es la salida


def test_falsos_positivos():
    assert parsear("gracias por la ayuda, todo bien", CALETA)["intencion"] == "checkin"
    assert parsear("salimos 3, llegamos a las 6 de la tarde, 8 millas al norte", CALETA)["intencion"] == "zarpe"


def test_hora_ambigua_depende_de_la_hora_actual(monkeypatch):
    monkeypatch.setattr(reloj, "ahora", lambda: MANANA_8AM.replace(hour=4))
    assert parsear("salgo, vuelvo a las 6", CALETA)["eta_local"] == "06:00"
    monkeypatch.setattr(reloj, "ahora", lambda: MANANA_8AM.replace(hour=20))
    assert parsear("salgo, vuelvo a las 10", CALETA)["eta_local"] == "22:00"


# ------------------------------------------------------------------ millas → lat/lon en código
def test_millas_a_latlon():
    lat, lon = desplazar(-36.633, -73.088, 12, "O")
    assert lat == pytest.approx(-36.633)
    km = (lon + 73.088) * 111.32 * 0.8027  # cos(36.633°)
    assert km == pytest.approx(-12 * 1.852, rel=1e-3)
    lat, lon = desplazar(-36.633, -73.088, 10, "N")
    assert (lat + 36.633) * 111.32 == pytest.approx(18.52, rel=1e-3) and lon == pytest.approx(-73.088)
    lat, lon = desplazar(-36.633, -73.088, 8, "NO")
    assert lat > -36.633 and lon < -73.088


def test_zona_calculada_queda_en_el_mar():
    r = parsear(FRASES[0][0], CALETA)
    assert r["zona_lat"] == pytest.approx(-36.6402) and r["zona_lon"] < -73.3  # 12 mn al oeste de Tumbes


# ------------------------------------------------------------------ LLM: si falla, regex
def test_llm_que_falla_usa_regex(monkeypatch):
    monkeypatch.setattr(config, "VELUM_API_KEY", "x")
    monkeypatch.setattr(config, "VELUM_BASE_URL", "http://velum.invalid/v1")
    monkeypatch.setattr(config, "LLM_MODEL", "m")

    def timeout(*a, **k):
        raise httpx.ReadTimeout("timeout")

    monkeypatch.setattr(parser_llm, "llamar_llm", timeout)
    assert parsear(FRASES[0][0], CALETA)["fuente"] == "regex"
    monkeypatch.setattr(parser_llm, "llamar_llm", lambda s, u: "no soy json")
    assert parsear(FRASES[0][0], CALETA)["fuente"] == "regex"
    monkeypatch.setattr(parser_llm, "llamar_llm", lambda s, u: '{"intencion": "zarpe", "eta_local": "25:99"}')
    assert parsear(FRASES[0][0], CALETA)["fuente"] == "regex"  # pydantic rechaza la hora


def test_llm_valido_y_regex_rellena_y_emergencia_gana(monkeypatch):
    monkeypatch.setattr(config, "VELUM_API_KEY", "x")
    monkeypatch.setattr(config, "VELUM_BASE_URL", "http://velum.invalid/v1")
    monkeypatch.setattr(config, "LLM_MODEL", "m")
    monkeypatch.setattr(
        parser_llm, "llamar_llm",
        lambda s, u: '```json\n{"intencion": "zarpe", "millas": 12, "rumbo": "oeste", "tripulantes": 4, '
                     '"eta_local": null, "faltantes": [], "es_emergencia": false}\n```',
    )
    r = parsear(FRASES[0][0], CALETA)
    assert r["fuente"] == "llm" and r["rumbo"] == "O" and r["eta_local"] == "18:00"  # el regex rellenó la hora
    r = parsear("auxilio nos volcamos", CALETA)
    assert r["es_emergencia"] and r["intencion"] == "emergencia"  # el LLM dijo que no; el regex manda


# ------------------------------------------------------------------ webhook
@pytest.fixture()
def wa(monkeypatch):
    db.usar_engine("sqlite://")
    seed(reset=True)
    enviados = []
    monkeypatch.setattr(notificaciones, "enviar_whatsapp", lambda to, texto, audio_url=None: enviados.append((to, texto)))
    monkeypatch.setattr(envios, "avisar_contactos", lambda *a, **k: [])
    monkeypatch.setattr(config, "WHATSAPP_REAL", True)
    monkeypatch.setattr(config, "WHATSAPP_DESTINO_DEMO", "+56911111111")  # el "pescador" de estos tests
    whatsapp.BORRADORES.clear()
    return TestClient(app), enviados


def _post(client, body, sid, tel="+56911111111", **extra):
    return client.post("/webhooks/whatsapp", data={"From": f"whatsapp:{tel}", "Body": body, "MessageSid": sid, **extra})


def _viajes_de(tel):
    with Session(db.engine) as s:
        from backend.models import Pescador

        p = s.exec(select(Pescador).where(Pescador.telefono_e164 == tel)).first()
        return list(s.exec(select(Viaje).where(Viaje.pescador_id == p.id)).all()) if p else []


def test_webhook_zarpe_completo_crea_viaje_y_responde(wa):
    client, enviados = wa
    r = _post(client, FRASES[0][0], "SM1")
    assert r.status_code == 200 and r.text == "<Response></Response>"
    vs = _viajes_de("+56911111111")
    assert len(vs) == 1 and Estado(vs[0].estado) == Estado.EN_MAR and vs[0].tripulantes == 4
    assert vs[0].semaforo == "amarillo"  # mock de riesgo
    assert enviados and enviados[-1][0] == "+56911111111"


def test_webhook_idempotente_por_message_sid(wa):
    client, _ = wa
    _post(client, FRASES[0][0], "SM2")
    _post(client, FRASES[0][0], "SM2")  # reintento de Twilio
    assert len(_viajes_de("+56911111111")) == 1


def test_webhook_borrador_pide_dato_faltante(wa):
    client, enviados = wa
    _post(client, "salgo a la jibia, 12 millas al oeste, vamos 4", "SM3")
    assert _viajes_de("+56911111111") == []
    assert parser_llm.FALTA_ETA in enviados[-1][1]
    _post(client, "a las 6 de la tarde", "SM4")
    vs = _viajes_de("+56911111111")
    assert len(vs) == 1 and vs[0].tripulantes == 4


def test_webhook_checkin_regreso_y_emergencia(wa):
    client, _ = wa
    _post(client, FRASES[0][0], "SM5")
    _post(client, "todo bien", "SM6", Latitude="-36.6", Longitude="-73.3")
    v = _viajes_de("+56911111111")[0]
    assert v.ultima_lat == -36.6
    _post(client, "llegamos", "SM7")
    assert Estado(_viajes_de("+56911111111")[0].estado) == Estado.REGRESADO
    _post(client, "auxilio nos volcamos", "SM8")  # sin viaje abierto: se crea uno para alertar
    estados = sorted(Estado(v.estado).value for v in _viajes_de("+56911111111"))
    assert estados == ["ALERTA_CALETA", "REGRESADO"]


def test_webhook_audio_se_transcribe(wa, monkeypatch):
    client, _ = wa
    monkeypatch.setattr(stt_tts, "transcribir", lambda url, ct: FRASES[1][0])
    _post(client, "", "SM9", NumMedia="1", MediaUrl0="https://api.twilio.com/x", MediaContentType0="audio/ogg")
    vs = _viajes_de("+56911111111")
    assert len(vs) == 1 and vs[0].zona_desc.startswith("8 millas al noroeste")


# ------------------------------------------------------------------ caletas por nombre
def _caleta(nombre):
    return next(c for c in CALETAS if c["nombre"] == nombre)


def test_desde_tongoy_a_los_vilos():
    r = parsear("Voy saliendo desde tongoy a los vilos", CALETA)
    tongoy, vilos = _caleta("Caleta Tongoy"), _caleta("Caleta Los Vilos")
    assert r["intencion"] == "zarpe"
    assert r["caleta_origen"] == "Caleta Tongoy" and r["caleta_origen_id"] == tongoy["id"]
    assert r["caleta_destino"] == "Caleta Los Vilos"
    assert r["zona_desc"].startswith("Hacia Caleta Los Vilos")
    # ~5 mn al oeste del punto medio entre ambas caletas
    medio_lat, medio_lon = (tongoy["lat"] + vilos["lat"]) / 2, (tongoy["lon"] + vilos["lon"]) / 2
    assert r["zona_lat"] == pytest.approx(medio_lat, abs=1e-4)
    assert r["zona_lon"] == pytest.approx(medio_lon - 5 * 1.852 / (111.32 * 0.856), abs=2e-3)
    assert r["zona_lon"] < min(tongoy["lon"], vilos["lon"])  # mar adentro
    assert r["faltantes"] == [parser_llm.FALTA_ETA, parser_llm.FALTA_TRIPULANTES]


def test_salgo_de_quintay_10_millas_al_norte():
    r = parsear("salgo de quintay 10 millas al norte, vamos 3, vuelvo a las 5", CALETA)
    quintay = _caleta("Caleta Quintay")
    assert r["intencion"] == "zarpe" and r["caleta_origen"] == "Caleta Quintay" and r["caleta_destino"] is None
    assert r["tripulantes"] == 3 and r["eta_local"] == "17:00" and r["faltantes"] == []
    assert r["zona_lat"] == pytest.approx(quintay["lat"] + 10 * 1.852 / 111.32, abs=1e-4)  # desde Quintay, no Tumbes
    assert r["zona_lon"] == pytest.approx(quintay["lon"], abs=1e-4)


@pytest.mark.parametrize("texto,esperada", [
    ("zarpo desde Tongoi, 5 millas", "Caleta Tongoy"),  # difuso
    ("salgo de lo vilos, 5 millas", "Caleta Los Vilos"),
    ("salgo de Los Vílos, 5 millas", "Caleta Los Vilos"),  # tildes y mayúsculas
    ("salimos de la caleta san antonio 4 millas al sur", "Caleta San Antonio"),
    ("salgo 5 millas al oeste", "Caleta Tumbes"),  # sin caleta: la del pescador
])
def test_origen_por_nombre(texto, esperada):
    assert parsear(texto, CALETA)["caleta_origen"] == esperada


def test_destino_igual_al_origen_no_cuenta():
    r = parsear("salgo 8 millas, vuelvo a tumbes a las 6", CALETA)
    assert r["caleta_destino"] is None and r["zona_desc"].startswith("8 millas")


def test_webhook_zarpe_desde_otra_caleta_con_borrador(wa, monkeypatch):
    monkeypatch.setattr(parser_llm, "caletas_db", lambda: CALETAS)
    client, enviados = wa
    _post(client, "Voy saliendo desde tongoy a los vilos", "SMt1")
    assert _viajes_de("+56911111111") == [] and parser_llm.FALTA_ETA in enviados[-1][1]
    _post(client, "vamos 3, a las 6 de la tarde", "SMt2")
    v = _viajes_de("+56911111111")[0]
    assert v.caleta_id == _caleta("Caleta Tongoy")["id"] and v.tripulantes == 3
    assert v.zona_desc.startswith("Hacia Caleta Los Vilos") and -32 < v.zona_lat < -30
