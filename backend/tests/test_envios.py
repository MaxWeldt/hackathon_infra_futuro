"""Cuota de WhatsApp: modo simulado, destino demo único, llamadas en vez de WhatsApp y contador."""
import importlib
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from backend import config, db, reloj
from backend.main import app
from backend.models import Evento, Pescador
from backend.seed import seed
from backend.servicios import cuota, envios, notificaciones, scheduler, stt_tts, viajes

DEMO = "+56911111111"  # celular conectado al sandbox
JUAN = "+56900000001"  # pescador del viaje 1 del seed (no es el demo)
T0 = datetime(2026, 12, 5, 8, 0, tzinfo=reloj.zona_horaria())


@pytest.fixture()
def tx(monkeypatch):
    """Transporte falso: registra lo que habría salido por Twilio / ElevenLabs."""
    reg = {"wa": [], "llamar": []}
    monkeypatch.setattr(notificaciones, "enviar_whatsapp", lambda to, texto, audio_url=None: reg["wa"].append((to, texto, audio_url)))
    monkeypatch.setattr(notificaciones, "llamar", lambda to, modo, variables: reg["llamar"].append((to, modo, variables)) or f"call-{to}")
    monkeypatch.setattr(config, "WHATSAPP_DESTINO_DEMO", DEMO)
    monkeypatch.setattr(config, "NOTA_DE_VOZ", False)
    monkeypatch.setattr(config, "TELEFONO_SINDICATO", "")
    monkeypatch.setattr(config, "LLAMADAS_REALES", True)
    permitidos = [DEMO, "+56922222222", "+56933333333", "+56977777777"]
    monkeypatch.setattr(config, "TELEFONOS_PERMITIDOS", permitidos)
    monkeypatch.setattr(config, "NUMEROS_PERMITIDOS", set(permitidos))
    monkeypatch.setattr(reloj, "ahora", lambda: T0)
    db.usar_engine("sqlite://")
    seed(reset=True)
    return reg


def _contactos(*lista):
    with Session(db.engine) as s:
        p = s.get(Pescador, 1)
        p.contactos_emergencia = [{"nombre": n, "telefono": t, "relacion": r} for n, t, r in lista]
        s.add(p)
        s.commit()


# ------------------------------------------------------------------ 1. WHATSAPP_REAL
def test_whatsapp_real_false_solo_imprime(tx, monkeypatch, capsys):
    monkeypatch.setattr(config, "WHATSAPP_REAL", False)
    assert envios.whatsapp(DEMO, "hola") == envios.SIMULADO
    assert tx["wa"] == [] and "[WA simulado]" in capsys.readouterr().out
    assert cuota.resumen()["whatsapp_simulados_hoy"] == 1 and cuota.resumen()["whatsapp_enviados_hoy"] == 0


def test_whatsapp_real_solo_al_destino_demo(tx, monkeypatch):
    monkeypatch.setattr(config, "WHATSAPP_REAL", True)
    assert envios.whatsapp(f"whatsapp:{DEMO}", "hola") == envios.ENVIADO
    assert envios.whatsapp(JUAN, "hola") == envios.OMITIDO
    assert tx["wa"] == [(DEMO, "hola", None)]
    r = cuota.resumen()
    assert r["whatsapp_enviados_hoy"] == 1 and r["whatsapp_omitidos_hoy"] == 1


def test_omitido_deja_evento_whatsapp_omitido(tx, monkeypatch):
    monkeypatch.setattr(config, "WHATSAPP_REAL", True)
    monkeypatch.setattr(reloj, "ahora", lambda: T0 + timedelta(hours=3))  # vence el intervalo del viaje 1
    with Session(db.engine) as s:  # el viaje 1 del seed es fantasma: lo activo
        from backend.models import Viaje

        v = s.get(Viaje, 1)
        v.fantasma = False
        s.add(v)
        s.commit()
    scheduler.tick()  # pide check-in a Juan, que no es el destino demo
    with Session(db.engine) as s:
        ev = s.exec(select(Evento).where(Evento.viaje_id == 1, Evento.tipo == "whatsapp_omitido")).all()
    assert len(ev) == 1 and ev[0].detalle_json["to"] == JUAN and ev[0].detalle_json["accion"] == "pedir_checkin"
    assert tx["wa"] == []


# ------------------------------------------------------------------ 2. avisar_contactos: llamada salvo destino demo
def test_avisar_contactos_llama_a_los_que_no_son_demo(tx, monkeypatch):
    monkeypatch.setattr(config, "WHATSAPP_REAL", True)
    monkeypatch.setattr(config, "TELEFONO_SINDICATO", "+56977777777")
    _contactos(("María", DEMO, "esposa"), ("Ana", "+56922222222", "hija"))
    res = envios.avisar_contactos(1, "No hemos podido contactar a Juan", llamar_tambien=False)
    assert [(r["telefono"], r["canal"], r["estado"]) for r in res] == [
        (DEMO, "whatsapp", "enviado"),
        ("+56922222222", "llamada", "enviado"),
        ("+56977777777", "llamada", "enviado"),  # el sindicato también por llamada
    ]
    assert tx["wa"] == [(DEMO, "No hemos podido contactar a Juan", None)]
    assert [(to, modo) for to, modo, _ in tx["llamar"]] == [("+56922222222", "familia"), ("+56977777777", "familia")]
    v = tx["llamar"][0][2]
    assert v["nombre"] == "Juan Pérez" and v["embarcacion"] == "Don Lucho" and v["contacto"] == "Ana"
    assert v["mensaje"] == "No hemos podido contactar a Juan" and v["hora"]


def test_avisar_contactos_demo_con_llamar_tambien_y_fallo_aislado(tx, monkeypatch):
    monkeypatch.setattr(config, "WHATSAPP_REAL", True)
    _contactos(("María", DEMO, "esposa"), ("Malo", "+56933333333", "hijo"), ("Ana", "+56922222222", "hija"))

    def llamar(to, modo, variables):
        if to == "+56933333333":
            raise PermissionError("no está en TELEFONOS_PERMITIDOS")
        tx["llamar"].append(to)
        return "ok"

    monkeypatch.setattr(notificaciones, "llamar", llamar)
    res = envios.avisar_contactos(1, "alerta", llamar_tambien=True)
    assert [r["estado"] for r in res] == ["enviado", "error", "enviado"]  # uno falla, los demás siguen
    assert tx["llamar"] == [DEMO, "+56922222222"]  # el demo recibe WhatsApp + llamada
    assert cuota.resumen()["llamadas_errores_hoy"] == 1


def test_aviso_informativo_no_llama(tx, monkeypatch):
    monkeypatch.setattr(config, "WHATSAPP_REAL", True)
    _contactos(("María", DEMO, "esposa"), ("Ana", "+56922222222", "hija"))
    res = envios.avisar_contactos(1, "plan de zarpe", solo_whatsapp=True)
    assert [r["estado"] for r in res] == ["enviado", "omitido"] and tx["llamar"] == []


def test_alerta_sar_al_sindicato_por_llamada(tx, monkeypatch):
    monkeypatch.setattr(config, "WHATSAPP_REAL", True)
    monkeypatch.setattr(config, "TELEFONO_SINDICATO", "+56977777777")
    monkeypatch.setattr(config, "PUBLIC_BASE_URL", "https://demo.ngrok.app")
    from backend.models import Estado, Viaje

    with viajes.LOCK, Session(db.engine, expire_on_commit=False) as s:
        v = s.get(Viaje, 1)
        v.estado = Estado.ALERTA_CALETA
        s.add(v)
        s.commit()
        viajes.transicionar(v, Estado.ALERTA_SAR, "test", s)
    to, modo, variables = tx["llamar"][-1]
    assert to == "+56977777777" and modo == "familia" and variables["sar_url"] == "https://demo.ngrok.app/sar/1"
    assert tx["wa"] == []


# ------------------------------------------------------------------ 3. respuestas al pescador: solo texto
def test_zarpe_responde_un_solo_mensaje_de_texto(tx, monkeypatch):
    monkeypatch.setattr(config, "WHATSAPP_REAL", True)
    sintetizado = []
    monkeypatch.setattr(stt_tts, "sintetizar", lambda texto: sintetizado.append(texto) or "https://x/a.mp3")
    monkeypatch.setattr(envios, "avisar_contactos", lambda *a, **k: [])
    TestClient(app).post("/webhooks/whatsapp", data={
        "From": f"whatsapp:{DEMO}", "Body": "salgo 12 millas al oeste, vamos 4, vuelvo a las 6", "MessageSid": "SMz"})
    assert len(tx["wa"]) == 1 and tx["wa"][0][2] is None and sintetizado == []
    assert cuota.resumen()["whatsapp_enviados_hoy"] == 1


def test_nota_de_voz_activa_cuenta_dos_mensajes(tx, monkeypatch):
    monkeypatch.setattr(config, "WHATSAPP_REAL", True)
    monkeypatch.setattr(config, "NOTA_DE_VOZ", True)
    envios.whatsapp(DEMO, "texto", "https://x/a.mp3")
    assert tx["wa"] == [(DEMO, "texto", "https://x/a.mp3")] and cuota.resumen()["whatsapp_enviados_hoy"] == 2


# ------------------------------------------------------------------ 4. contador en log
def test_contador_en_log_y_endpoint(tx, monkeypatch):
    monkeypatch.setattr(config, "WHATSAPP_REAL", True)
    monkeypatch.setattr(config, "WHATSAPP_CUOTA_DIARIA", 50)
    for i in range(3):
        envios.whatsapp(DEMO, f"mensaje {i}")
    envios.llamar("+56922222222", "familia", {})
    lineas = config.ENVIOS_LOG.read_text(encoding="utf-8").splitlines()
    assert len(lineas) == 4 and lineas[0].split("\t")[1:5] == ["whatsapp", "enviado", DEMO, "1"]
    r = TestClient(app).get("/api/demo/cuota").json()
    assert r["whatsapp_enviados_hoy"] == 3 and r["whatsapp_restantes_hoy"] == 47 and r["llamadas_hoy"] == 1
    # el contador sobrevive a un reinicio: se reconstruye leyendo el log
    cuota._cargado_de = None
    assert cuota.resumen()["whatsapp_enviados_hoy"] == 3


def test_destino_demo_entra_a_la_lista_blanca(monkeypatch):
    monkeypatch.setenv("WHATSAPP_DESTINO_DEMO", "whatsapp:+56 9 1111 1111")
    monkeypatch.setenv("TELEFONOS_PERMITIDOS", "+56922222222")
    try:
        importlib.reload(config)
        assert config.WHATSAPP_DESTINO_DEMO == DEMO
        assert config.TELEFONOS_PERMITIDOS == ["+56922222222", DEMO] and DEMO in config.NUMEROS_PERMITIDOS
    finally:
        monkeypatch.delenv("WHATSAPP_DESTINO_DEMO", raising=False)
        monkeypatch.delenv("TELEFONOS_PERMITIDOS", raising=False)
        importlib.reload(config)
        config.SCHEDULER_ACTIVO = False


# ------------------------------------------------------------------ LLAMADAS_REALES
def test_llamadas_simuladas_no_llaman_y_se_cuentan(tx, monkeypatch, capsys):
    monkeypatch.setattr(config, "LLAMADAS_REALES", False)
    lid = envios.llamar("+56922222222", "familia", {"nombre": "Juan"})
    assert envios.es_simulada(lid) and tx["llamar"] == [] and "[LLAMADA simulada]" in capsys.readouterr().out
    r = TestClient(app).get("/api/demo/cuota").json()
    assert r["llamadas_simuladas_hoy"] == 1 and r["llamadas_hoy"] == 0
    assert r["llamadas_reales"] is False and r["whatsapp_real"] is False


def test_llamada_real_fuera_de_lista_blanca_no_se_hace(tx, monkeypatch):
    assert envios.llamar("+56988888888", "familia", {}) is None
    assert tx["llamar"] == [] and cuota.resumen()["llamadas_omitidas_hoy"] == 1


def test_maquina_asume_no_contesto_con_llamada_simulada(tx, monkeypatch):
    from backend.models import Estado, Viaje

    monkeypatch.setattr(config, "LLAMADAS_REALES", False)
    t = {"v": T0}
    monkeypatch.setattr(reloj, "ahora", lambda: t["v"])
    with viajes.LOCK, Session(db.engine, expire_on_commit=False) as s:
        v = s.get(Viaje, 1)
        v.fantasma, v.estado = False, Estado.ATRASADO
        s.add(v)
        s.commit()
        viajes.transicionar(v, Estado.LLAMANDO, "test", s)
    with Session(db.engine) as s:
        assert envios.es_simulada(s.get(Viaje, 1).llamada_id)
    t["v"] = T0 + timedelta(minutes=config.ESPERA_RESULTADO_LLAMADA_MIN)
    scheduler.tick()
    with Session(db.engine) as s:
        assert s.get(Viaje, 1).estado == Estado.ALERTA_CALETA
        ultimo = s.exec(select(Evento).where(Evento.viaje_id == 1, Evento.tipo == "cambio_estado")
                        .order_by(Evento.id.desc())).first()
    assert ultimo.detalle_json["motivo"] == "llamada simulada: se asume que no contestó"
    assert tx["llamar"] == []
