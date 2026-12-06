"""Demo y piloto en Tongoy: seed, parser (caleta por defecto y frases reales) y consulta de riesgo mar adentro."""
from datetime import datetime, timedelta

import pytest
from sqlmodel import Session, select

from backend import config, db, reloj
from backend.models import Caleta, Embarcacion, Pescador, Viaje
from backend.seed import CALETAS, VIAJES, seed
from backend.servicios import externos, parser_llm, riesgo
from backend.servicios.parser_llm import desplazar, parsear
from backend.webhooks import whatsapp

SEIS_AM = datetime(2026, 12, 7, 6, 0, tzinfo=reloj.zona_horaria())  # hora del piloto
CALETAS_IDS = [{"id": i + 1, **c} for i, c in enumerate(CALETAS)]  # mismos ids que el seed
TONGOY = CALETAS_IDS[0]
JOSE = "+56942165088"


@pytest.fixture()
def a_las_6(monkeypatch):
    monkeypatch.setattr(reloj, "ahora", lambda: SEIS_AM)
    monkeypatch.setattr(config, "VELUM_API_KEY", "")  # regex: determinista


@pytest.fixture()
def bd(a_las_6):
    db.usar_engine("sqlite://")
    seed(reset=True)
    whatsapp.BORRADORES.clear()


# ------------------------------------------------------------------ seed
def test_caleta_principal_es_tongoy_en_tierra():
    assert CALETAS[0]["nombre"] == config.CALETA_PRINCIPAL == "Caleta Tongoy"
    assert CALETAS[0]["capitania"] == "Coquimbo"
    assert CALETAS[0]["lat"] == pytest.approx(-30.257, abs=0.01) and CALETAS[0]["lon"] == pytest.approx(-71.493, abs=0.01)


def test_jose_y_dona_rosa_en_tongoy(bd):
    with Session(db.engine) as s:
        p = s.exec(select(Pescador).where(Pescador.telefono_e164 == JOSE)).one()
        assert s.get(Caleta, p.caleta_id).nombre == "Caleta Tongoy"
        assert [e.nombre for e in s.exec(select(Embarcacion).where(Embarcacion.armador_id == p.id))] == ["Doña Rosa"]
        assert p.contactos_emergencia == [{"nombre": "Rosa Contreras", "telefono": "+56991280178", "relacion": "esposa"}]
        tongoy = s.exec(select(Caleta).where(Caleta.nombre == "Caleta Tongoy")).one()
        assert {x.caleta_id for x in s.exec(select(Pescador))} == {tongoy.id}  # todos inscritos en Tongoy


@pytest.mark.parametrize("i", range(len(VIAJES)))
def test_viajes_fantasma_mar_adentro_frente_a_tongoy(bd, i):
    """Oeste / noroeste de la bahía, a 12 mn (verificado en el mar con Open-Meteo elevation y Nominatim)."""
    _, _, zona, lat, lon, *_ = VIAJES[i]
    rumbo = "NO" if "noroeste" in zona else "O"
    assert (lat, lon) == pytest.approx(desplazar(TONGOY["lat"], TONGOY["lon"], 12, rumbo), abs=1e-3)
    assert lon < -71.6 and -30.3 < lat < -30.0  # mar abierto: al oeste de Punta Lengua de Vaca (-71.63)
    with Session(db.engine) as s:
        fantasmas = s.exec(select(Viaje).where(Viaje.fantasma == True)).all()  # noqa: E712
        assert len(fantasmas) == 2 and all(v.ultima_lon < -71.6 for v in fantasmas)


# ------------------------------------------------------------------ parser
def test_salgo_de_tongoy_a_la_reineta(a_las_6):
    r = parsear("Salgo de Tongoy a la reineta, 8 millas al oeste, vamos 3, vuelvo a las 2", {}, [TONGOY])
    assert r["intencion"] == "zarpe" and r["faltantes"] == [] and not r["es_emergencia"]
    assert r["caleta_origen"] == "Caleta Tongoy" and r["caleta_destino"] is None
    assert (r["millas"], r["rumbo"], r["tripulantes"], r["eta_local"]) == (8, "O", 3, "14:00")
    assert (r["zona_lat"], r["zona_lon"]) == pytest.approx(desplazar(TONGOY["lat"], TONGOY["lon"], 8, "O"))


def test_salgo_de_tongoi_a_la_jibia_al_noroeste(a_las_6):
    r = parsear("salgo de tongoi a la jibia 12 millas al noroeste, somos 4, vuelvo a las 5", {}, CALETAS_IDS)
    assert r["intencion"] == "zarpe" and r["faltantes"] == []
    assert r["caleta_origen"] == "Caleta Tongoy"  # "tongoi": difuso
    assert (r["millas"], r["rumbo"], r["tripulantes"], r["eta_local"]) == (12, "NO", 4, "17:00")
    assert r["zona_lat"] > TONGOY["lat"] and r["zona_lon"] < TONGOY["lon"]


def test_caleta_por_defecto_es_tongoy(a_las_6):
    r = parsear("salgo 5 millas al oeste, vamos 2, vuelvo a las 4", {}, CALETAS_IDS)
    assert r["caleta_origen"] == "Caleta Tongoy" and r["caleta_origen_id"] == 1
    tumbes = next(c for c in CALETAS_IDS if c["nombre"] == "Caleta Tumbes")
    assert parsear("salgo 5 millas al oeste", tumbes, CALETAS_IDS)["caleta_origen"] == "Caleta Tumbes"  # la suya manda


def test_zarpe_de_jose_por_el_pipeline(bd, monkeypatch):
    monkeypatch.setattr(whatsapp, "_enviar", lambda *a, **k: None)
    whatsapp.procesar_mensaje(JOSE, "Salgo de Tongoy a la reineta, 8 millas al oeste, vamos 3, vuelvo a las 2")
    with Session(db.engine) as s:
        p = s.exec(select(Pescador).where(Pescador.telefono_e164 == JOSE)).one()
        v = s.exec(select(Viaje).where(Viaje.pescador_id == p.id)).one()
        assert s.get(Caleta, v.caleta_id).nombre == "Caleta Tongoy" and v.tripulantes == 3
        assert v.zona_lon < -71.6 and reloj.a_local(v.eta_ts).hour == 14


def test_numero_nuevo_en_demo_queda_en_tongoy(bd, monkeypatch):
    monkeypatch.setattr(config, "DEMO_MODE", True)
    with Session(db.engine) as s:
        p = whatsapp._pescador_por_telefono(s, "+56911112222")
        assert s.get(Caleta, p.caleta_id).nombre == "Caleta Tongoy"


# ------------------------------------------------------------------ riesgo mar adentro
def _r(fuente, ola):
    return {"semaforo": "verde" if ola else "amarillo", "razon": "x", "max_ola_m": ola, "max_rafaga_kn": 10,
            "hora_peor": None, "serie": [], "fuente": fuente}


def test_sin_oleaje_en_el_punto_consulta_mas_mar_adentro(monkeypatch):
    pedidos = []

    def evaluar(lat, lon, desde, hasta, usar_fixture=False):
        pedidos.append((lat, lon))
        return _r("api", None if len(pedidos) == 1 else 1.2)  # el primer punto (costero) viene en null

    monkeypatch.setattr(riesgo, "evaluar", evaluar)
    r, err = externos.evaluar_riesgo(-30.24, -71.52, SEIS_AM, SEIS_AM + timedelta(hours=8))
    assert err is None and r["max_ola_m"] == 1.2 and len(pedidos) == 2
    assert pedidos[1][1] < pedidos[0][1] and r["punto_consulta"]["mar_adentro_mn"] == externos.MAR_ADENTRO_MN[0]


def test_con_oleaje_no_reintenta(monkeypatch):
    pedidos = []
    monkeypatch.setattr(riesgo, "evaluar", lambda lat, lon, *a, **k: pedidos.append(1) or _r("api", 0.9))
    r, err = externos.evaluar_riesgo(-30.116, -71.656, SEIS_AM, SEIS_AM + timedelta(hours=8))
    assert len(pedidos) == 1 and "punto_consulta" not in r and err is None


def test_siempre_null_se_queda_con_el_ultimo_intento(monkeypatch):
    pedidos = []
    monkeypatch.setattr(riesgo, "evaluar", lambda lat, lon, *a, **k: pedidos.append(lon) or _r("api", None))
    r, _ = externos.evaluar_riesgo(-30.24, -71.52, SEIS_AM, SEIS_AM + timedelta(hours=8))
    assert len(pedidos) == 1 + len(externos.MAR_ADENTRO_MN) and r["semaforo"] == "amarillo"  # "sin datos": precaución
