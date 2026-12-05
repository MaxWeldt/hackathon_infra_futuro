"""Paquete SAR y aviso al sindicato al entrar a ALERTA_SAR."""
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from backend import config, db, reloj
from backend.main import app
from backend.models import Estado
from backend.seed import seed
from backend.servicios import envios, notificaciones, viajes

T0 = datetime(2026, 12, 5, 8, 0, tzinfo=reloj.zona_horaria())  # sábado 05/12 08:00 Chile


@pytest.fixture()
def ctx(monkeypatch):
    reloj_t = {"t": T0}
    monkeypatch.setattr(reloj, "ahora", lambda: reloj_t["t"])
    reg = {"whatsapp": [], "avisar": []}
    monkeypatch.setattr(notificaciones, "enviar_whatsapp", lambda to, texto, audio_url=None: reg["whatsapp"].append((to, texto)))
    monkeypatch.setattr(envios, "avisar_contactos", lambda vid, texto, llamar_tambien=False, **k: reg["avisar"].append((vid, texto)))
    reg["llamar"] = []
    monkeypatch.setattr(notificaciones, "llamar", lambda to, modo, variables: reg["llamar"].append((to, modo, variables)) or "call-x")
    monkeypatch.setattr(config, "WHATSAPP_REAL", True)
    monkeypatch.setattr(config, "WHATSAPP_DESTINO_DEMO", "+56900000001")  # el pescador
    db.usar_engine("sqlite://")
    seed(reset=True)
    # Juan Pérez (Tumbes), embarcación "Don Lucho"; sale a las 08:00, vuelve a las 18:00
    v = viajes.crear_viaje(1, 1, 4, "12 millas al oeste", -36.64, -73.34, eta_ts=T0.replace(hour=18), caleta_id=1)
    reloj_t["t"] = T0 + timedelta(hours=2)
    viajes.registrar_checkin(v.id, lat=-36.65, lon=-73.36, texto="todo bien")
    reloj_t["t"] = T0 + timedelta(hours=4)
    viajes.marcar_emergencia(v.id, "nos volcamos")  # → ALERTA_CALETA con deriva
    return v.id, reg, reloj_t


def test_paquete_sar_completo(ctx):
    vid, _, _ = ctx
    p = TestClient(app).get(f"/api/viajes/{vid}/sar").json()
    assert p["embarcacion"] == {"nombre": "Don Lucho", "matricula": "TAL-1234", "eslora_m": 9.5, "color": "azul"}
    assert p["tripulantes"] == 4 and p["patron"]["nombre"] == "Juan Pérez"
    assert p["caleta"]["nombre"] == "Caleta Tumbes" and p["caleta"]["capitania"] == "Talcahuano"
    # horas en hora de Chile
    assert p["zarpe"] == "2026-12-05T08:00-03:00" and p["eta"] == "2026-12-05T18:00-03:00"
    assert p["ultima_posicion"] == {"lat": -36.65, "lon": -73.36, "ts": "2026-12-05T10:00-03:00", "fuente": "informada"}
    assert p["zona_declarada"]["descripcion"] == "12 millas al oeste"
    assert [c["ts"] for c in p["checkins"]] == ["2026-12-05T10:00-03:00"]
    assert p["riesgo"].keys() == {"semaforo", "razon"}
    assert [r["horas"] for r in p["deriva"]["resultados"]] == [1, 3, 6]
    assert all(len(r["centro"]) == 2 and r["poligono_50"] and r["poligono_90"] for r in p["deriva"]["resultados"])
    assert p["contactos"][0]["nombre"] == "María Pérez"
    assert p["sar_url"].endswith(f"/sar/{vid}")


def test_texto_para_leer_por_telefono(ctx):
    vid, _, _ = ctx
    t = TestClient(app).get(f"/api/viajes/{vid}/sar").json()["texto"]
    for esperado in [
        "PAQUETE SAR", "«Don Lucho»", "matrícula TAL-1234", "eslora 9,5 metros", "A bordo: 4 personas",
        "Zarpó de Caleta Tumbes (Capitanía de Talcahuano) a las 08:00 del sábado 05/12",
        "Regreso estimado: las 18:00 del sábado 05/12",
        "Última posición: 36° 39,0' S, 73° 21,6' O, a las 10:00",
        "Check-ins: 10:00", "Zona de búsqueda estimada por deriva: a 1 hora", "María Pérez (esposa)",
        "hora de Chile",
    ]:
        assert esperado in t, esperado


def test_sar_404():
    assert TestClient(app).get("/api/viajes/999/sar").status_code == 404


def test_alerta_sar_avisa_al_sindicato(ctx, monkeypatch):
    vid, reg, reloj_t = ctx
    monkeypatch.setattr(config, "TELEFONO_SINDICATO", "+56977777777")
    monkeypatch.setattr(config, "WHATSAPP_DESTINO_DEMO", "+56977777777")  # el sindicato es el celular del sandbox
    monkeypatch.setattr(config, "PUBLIC_BASE_URL", "https://demo.ngrok.app")
    reloj_t["t"] = T0 + timedelta(hours=5)
    assert TestClient(app).post(f"/api/demo/escalar/{vid}").status_code == 200
    assert reg["whatsapp"][-1][0] == "+56977777777"
    from backend.tests.test_viajes import eventos

    ev = eventos(vid, "paquete_sar")[0].detalle_json
    assert ev["sar_url"] == f"https://demo.ngrok.app/sar/{vid}" and ev["destino"] == "+56977777777"


def test_alerta_sar_sin_sindicato_avisa_a_contactos(ctx, monkeypatch):
    vid, reg, _ = ctx
    monkeypatch.setattr(config, "TELEFONO_SINDICATO", "")
    n = len(reg["avisar"])
    with viajes.LOCK:
        from sqlmodel import Session

        from backend.models import Viaje

        with Session(db.engine, expire_on_commit=False) as s:
            viajes.transicionar(s.get(Viaje, vid), Estado.ALERTA_SAR, "test", s)
    assert len(reg["avisar"]) == n + 1
