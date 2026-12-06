"""Textos al pescador: zarpe con semáforo (3 colores), check-in y recordatorio con nombre y embarcación."""
from datetime import datetime

import pytest
from sqlmodel import Session, select

from backend import config, db, reloj
from backend.models import Pescador, Viaje
from backend.seed import seed
from backend.servicios import envios, mensajes, riesgo, scheduler, viajes
from backend.webhooks import whatsapp

TZ = reloj.zona_horaria()
ETA = datetime(2026, 12, 7, 14, 0, tzinfo=TZ)
JOSE = "+56942165088"


def _viaje(**kw):
    return Viaje(id=1, embarcacion_id=1, pescador_id=1, tripulantes=3, zona_desc="8 mn", zona_lat=-30.25,
                 zona_lon=-71.64, salida_ts=ETA.replace(hour=6), eta_ts=ETA, intervalo_checkin_min=120, **kw)


def _serie(*puntos):
    return [{"ts": f"2026-12-07T{h}", "ola_m": o, "viento_kn": r - 5, "rafaga_kn": r} for h, o, r in puntos]


VERDE = {"semaforo": "verde", "razon": "Mar tranquilo: olas de hasta 0,9 metros y ráfagas de 12 nudos.",
         "max_ola_m": 0.9, "max_rafaga_kn": 12, "hora_peor": "11:00", "serie": _serie(("11:00", 0.9, 12)), "fuente": "api"}
AMARILLO = {"semaforo": "amarillo", "razon": "Ojo: a las 12:00 las ráfagas llegan a 20 nudos y la ola a 1,4 metros.",
            "max_ola_m": 1.4, "max_rafaga_kn": 20, "hora_peor": "12:00",
            "serie": _serie(("10:00", 1.1, 14), ("12:00", 1.4, 20)), "fuente": "fixture"}
ROJO = {"semaforo": "rojo", "razon": "No salga: a las 15:00 las ráfagas llegan a 34 nudos y la ola a 3,2 metros.",
        "max_ola_m": 3.2, "max_rafaga_kn": 34, "hora_peor": "15:00", "serie": _serie(("15:00", 3.2, 34)), "fuente": "api"}


def test_amarillo_formato_exacto():
    t = mensajes.zarpe_confirmado(_viaje(), AMARILLO, "José Contreras", "Doña Rosa")
    assert t == ("🟡 Zarpe registrado, José. Doña Rosa, 3 a bordo, vuelta a las 14:00.\n"
                 "Ojo: a las 12:00 sube el viento a 20 nudos y la ola a 1,4 metros. Si pueden, vuelvan antes.\n"
                 "Le escribiré cada 2 horas: responda OK.")


def test_verde():
    t = mensajes.zarpe_confirmado(_viaje(), VERDE, "José Contreras", "Doña Rosa")
    assert t.startswith("🟢 Zarpe registrado, José. Doña Rosa, 3 a bordo, vuelta a las 14:00.\n")
    assert "\nCondiciones buenas en su zona hasta las 14:00.\n" in t


def test_rojo():
    t = mensajes.zarpe_confirmado(_viaje(), ROJO, "José Contreras", "Doña Rosa")
    assert t.startswith("🔴 Zarpe registrado, José.")
    assert ("⚠️ Condiciones peligrosas en su zona: a las 15:00 sube el viento a 34 nudos y la ola a 3,2 metros. "
            "Le recomendamos no salir o volver lo antes posible. La decisión es suya; vamos a estar atentos.") in t


@pytest.mark.parametrize("r", [VERDE, AMARILLO, ROJO])
def test_nunca_menciona_el_fixture_ni_el_texto_viejo(r):
    t = mensajes.zarpe_confirmado(_viaje(), {**r, "fuente": "fixture"}, "José Contreras", "Doña Rosa").lower()
    assert "fixture" not in t and "ejemplo" not in t and "buen viaje, vamos a estar atentos" not in t


def test_amarillo_sin_hora_en_la_razon_dice_hasta_cuando():
    r = {**AMARILLO, "serie": [], "max_ola_m": None, "max_rafaga_kn": 18,
         "razon": "Ojo: el viento sube durante el día; a las 12:00 las ráfagas llegan a 18 nudos y la ola a 1,2 metros."}
    t = mensajes.zarpe_confirmado(_viaje(), r, "José", "Doña Rosa")
    assert "Ojo: el viento sube durante el día; a las 12:00 las ráfagas llegan a 18 nudos" in t and "vuelvan antes." in t
    r2 = {**AMARILLO, "serie": [], "max_ola_m": None, "razon": "Ojo: el viento sube durante la tarde."}
    assert "Si pueden, vuelvan antes de las 12:00." in mensajes.linea_semaforo(r2, "14:00")


def test_sin_datos_del_mar_o_sin_riesgo():
    sin_datos = {"semaforo": "amarillo", "razon": "No tengo datos del mar...", "max_ola_m": None, "max_rafaga_kn": None,
                 "hora_peor": None, "serie": []}
    for r in (sin_datos, None):
        t = mensajes.zarpe_confirmado(_viaje(), r, "José", "Doña Rosa")
        assert "No tengo el pronóstico de su zona: salga con precaución." in t


@pytest.mark.parametrize("minutos,texto", [(120, "cada 2 horas"), (60, "cada hora"), (90, "cada 90 minutos")])
def test_intervalo_real(minutos, texto):
    v = _viaje()
    v.intervalo_checkin_min = minutos
    assert f"Le escribiré {texto}: responda OK." in mensajes.zarpe_confirmado(v, VERDE, "José", "Doña Rosa")


def test_checkin_y_recordatorio_personalizados():
    v = _viaje()
    assert mensajes.pedir_checkin(v, "José Contreras", "Doña Rosa") == \
        "¿Todo bien en la Doña Rosa, José? Responda OK o mande su ubicación."
    assert mensajes.recordatorio(v, "José Contreras", "Doña Rosa") == \
        "José, no hemos sabido de la Doña Rosa. ¿Están bien? Responda OK o mande su ubicación."
    assert mensajes.pedir_checkin(v, "", "") == "¿Todo bien por allá? Responda OK o mande su ubicación."  # sin datos


# ------------------------------------------------------------------ de punta a punta
@pytest.fixture()
def bd(monkeypatch):
    db.usar_engine("sqlite://")
    seed(reset=True)
    whatsapp.BORRADORES.clear()
    monkeypatch.setattr(reloj, "ahora", lambda: datetime(2026, 12, 7, 6, 0, tzinfo=TZ))
    enviados = []
    monkeypatch.setattr(envios, "mensaje", lambda to, texto, audio_url=None, s=None: enviados.append((to, texto)) or "simulado")
    return enviados


@pytest.mark.parametrize("r,emoji", [(VERDE, "🟢"), (AMARILLO, "🟡"), (ROJO, "🔴")])
def test_el_pescador_recibe_el_semaforo_al_zarpar(bd, monkeypatch, r, emoji):
    monkeypatch.setattr(riesgo, "evaluar", lambda *a, **k: r)
    whatsapp.procesar_mensaje(JOSE, "Salgo de Tongoy a la reineta, 8 millas al oeste, vamos 3, vuelvo a las 2")
    (to, texto), *_ = [e for e in bd if e[0] == JOSE]
    assert texto.startswith(f"{emoji} Zarpe registrado, José. Doña Rosa, 3 a bordo, vuelta a las 14:00.")
    assert texto.endswith("Le escribiré cada 2 horas: responda OK.")


def test_checkin_y_recordatorio_reales_del_flujo(bd, monkeypatch):
    from datetime import timedelta

    monkeypatch.setattr(riesgo, "evaluar", lambda *a, **k: VERDE)
    whatsapp.procesar_mensaje(JOSE, "Salgo de Tongoy a la reineta, 8 millas al oeste, vamos 3, vuelvo a las 2")
    t = {"v": datetime(2026, 12, 7, 6, 0, tzinfo=TZ) + timedelta(minutes=121)}
    monkeypatch.setattr(reloj, "ahora", lambda: t["v"])
    scheduler.tick()  # pide check-in
    t["v"] += timedelta(minutes=config.GRACIA_CHECKIN_MIN + 1)
    scheduler.tick()  # → ATRASADO: recordatorio
    textos = [x for to, x in bd if to == JOSE]
    assert "¿Todo bien en la Doña Rosa, José? Responda OK o mande su ubicación." in textos
    assert "José, no hemos sabido de la Doña Rosa. ¿Están bien? Responda OK o mande su ubicación." in textos


def test_viento_en_nudos_enteros():
    r = {**AMARILLO, "serie": _serie(("12:00", 1.35, 26.8))}
    assert "sube el viento a 27 nudos y la ola a 1,4 metros" in mensajes.linea_semaforo(r, "14:00")
