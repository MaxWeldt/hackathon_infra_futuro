"""La alerta se resuelve sola cuando el PESCADOR confirma que está bien (chat o llamada del agente pescador);
nunca con una emergencia, un mensaje negativo ni un resultado del agente FAMILIA. Resolución manual de la caleta."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from backend import config, db, reloj
from backend.main import app
from backend.models import Estado, Evento, Pescador, Viaje
from backend.seed import seed
from backend.servicios import notificaciones, scheduler, stt_tts, telegram, viajes
from backend.webhooks import whatsapp

JOSE, ROSA, SINDICATO = "+56942165088", "+56991280178", "+56977777777"
CHAT_JOSE, CHAT_SINDICATO = 4242, 5151
ZARPE = "salgo 12 millas al oeste, vamos 4, vuelvo a las 6"


@pytest.fixture()
def rx(monkeypatch):
    db.usar_engine("sqlite://")
    seed(reset=True)
    whatsapp.BORRADORES.clear()
    monkeypatch.setattr(config, "CANAL", "telegram")
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "1:x")
    monkeypatch.setattr(config, "TELEGRAM_WEBHOOK_SECRET", "s")
    monkeypatch.setattr(config, "LLAMADAS_REALES", True)
    monkeypatch.setattr(config, "TELEFONO_SINDICATO", SINDICATO)
    monkeypatch.setattr(config, "TELEFONOS_PERMITIDOS", [JOSE, ROSA, SINDICATO])
    monkeypatch.setattr(config, "NUMEROS_PERMITIDOS", {JOSE, ROSA, SINDICATO})
    reg = {"tg": [], "llamar": []}
    monkeypatch.setattr(telegram, "api", lambda m, **p: reg["tg"].append((m, p)) or {"message_id": 1})
    monkeypatch.setattr(notificaciones, "enviar_whatsapp", lambda *a, **k: pytest.fail("no debe usar WhatsApp"))
    monkeypatch.setattr(notificaciones, "llamar", lambda to, modo, v: reg["llamar"].append((to, modo, v)) or f"c-{to}")
    monkeypatch.setattr(stt_tts, "transcribir", lambda *a: ZARPE)
    with Session(db.engine) as s:  # José con chat; el sindicato también tiene Telegram; Rosa no
        p = s.exec(select(Pescador).where(Pescador.telefono_e164 == JOSE)).one()
        p.telegram_chat_id = CHAT_JOSE
        s.add(p)
        s.add(Pescador(nombre="Sindicato Tumbes", telefono_e164=SINDICATO, caleta_id=1, telegram_chat_id=CHAT_SINDICATO))
        s.commit()
    return reg


_uid = iter(range(50_000, 10**6))


def _tg(texto=None, **extra):
    msg = {"message_id": 1, "chat": {"id": CHAT_JOSE, "type": "private"}, "from": {"id": CHAT_JOSE}, **extra}
    if texto is not None:
        msg["text"] = texto
    TestClient(app).post("/webhooks/telegram", json={"update_id": next(_uid), "message": msg},
                         headers={"X-Telegram-Bot-Api-Secret-Token": "s"})


def _a(reg, chat):
    return [p["text"] for m, p in reg["tg"] if m == "sendMessage" and p["chat_id"] == chat]


def _viaje() -> Viaje:
    with Session(db.engine) as s:
        p = s.exec(select(Pescador).where(Pescador.telefono_e164 == JOSE)).one()
        return s.exec(select(Viaje).where(Viaje.pescador_id == p.id)).one()


def _eventos(vid, tipo):
    with Session(db.engine) as s:
        return [e.detalle_json for e in s.exec(select(Evento).where(Evento.viaje_id == vid, Evento.tipo == tipo)
                                               .order_by(Evento.id)).all()]


def _llevar_a(destino: Estado) -> int:
    """Zarpe de José por Telegram y escalamiento hasta `destino` (con sus acciones: llamadas, avisos)."""
    _tg(ZARPE)
    vid = _viaje().id
    for e in (Estado.ATRASADO, Estado.LLAMANDO, Estado.ALERTA_CALETA, Estado.ALERTA_SAR):
        with viajes.LOCK, Session(db.engine, expire_on_commit=False) as s:
            viajes.transicionar(s.get(Viaje, vid), e, "test", s)
        if e == destino:
            break
    return vid


# ------------------------------------------------------------------ pedidos explícitos
def test_ok_por_chat_en_alerta_sar_vuelve_a_en_mar(rx):
    vid = _llevar_a(Estado.ALERTA_SAR)
    llamadas_antes = len(rx["llamar"])
    assert ROSA in [to for to, _, _ in rx["llamar"]]  # la familia sí fue alertada (llamada)
    _tg("ok, todo bien, estamos pescando")
    v = _viaje()
    assert v.estado == Estado.EN_MAR and v.llamada_id is None and v.checkin_pedido_ts is None
    (res,) = _eventos(vid, "alerta_resuelta")
    assert res["desde"] == "ALERTA_SAR" and res["origen"] == "mensaje"
    assert res["motivo"].startswith("José respondió OK por Telegram ") and res["motivo"][-5:].replace(":", "").isdigit()
    assert _a(rx, CHAT_JOSE)[-1] == viajes.TXT_RESUELTA_PESCADOR  # un solo mensaje: no además "Anotado"
    assert "está bien" in _a(rx, CHAT_SINDICATO)[-1]  # contacto con Telegram: avisado por mensaje
    avisos = {a["telefono"]: a for a in res["avisos"]}
    assert avisos[ROSA]["estado"] == "solo_registro" and avisos[SINDICATO]["canal"] == "telegram"
    assert len(rx["llamar"]) == llamadas_antes  # ninguna llamada nueva


def test_resultado_ok_del_pescador_que_llega_tarde_resuelve(rx):
    vid = _llevar_a(Estado.ALERTA_CALETA)  # la llamada al pescador venció y se escaló
    viajes.registrar_resultado_llamada(vid, True, "ok", "dice que se le apagó el celular")
    assert _viaje().estado == Estado.EN_MAR
    (res,) = _eventos(vid, "alerta_resuelta")
    assert res["origen"] == "llamada" and "José confirmó por llamada" in res["motivo"]
    assert _eventos(vid, "resultado_llamada")[-1]["modo"] == "pescador"


def test_volcamiento_en_alerta_caleta_sigue_en_alerta(rx):
    vid = _llevar_a(Estado.ALERTA_CALETA)
    _tg("nos volcamos, todo bien no, ayuda")
    assert _viaje().estado == Estado.ALERTA_CALETA
    assert _eventos(vid, "alerta_resuelta") == []
    _tg("nos volcamos")
    assert _viaje().estado == Estado.ALERTA_CALETA and _eventos(vid, "alerta_resuelta") == []


@pytest.mark.parametrize("como", ["offset", "modo"])
def test_resultado_ok_de_la_familia_no_cambia(rx, como):
    vid = _llevar_a(Estado.ALERTA_CALETA)
    if como == "offset":  # así llega HOY: la tool compartida manda la variable viaje_id del agente familia
        viajes.registrar_resultado_llamada(vid + viajes.OFFSET_VIAJE_FAMILIA, True, "ok", "su esposa dice que está bien")
    else:
        viajes.registrar_resultado_llamada(vid, True, "ok", "su esposa dice que está bien", modo="familia")
    assert _viaje().estado == Estado.ALERTA_CALETA
    assert _eventos(vid, "alerta_resuelta") == []
    assert _eventos(vid, "resultado_llamada")[-1]["modo"] == "familia"


# ------------------------------------------------------------------ bordes
def test_las_llamadas_llevan_modo_y_el_viaje_id_real(rx):
    vid = _llevar_a(Estado.ALERTA_CALETA)
    variables = {to: v for to, modo, v in rx["llamar"] if modo == "familia"}
    assert variables[ROSA]["viaje_id"] == vid and variables[ROSA]["modo"] == "familia"
    pescador = [v for to, modo, v in rx["llamar"] if modo == "pescador"]
    assert pescador and pescador[0]["viaje_id"] == vid and pescador[0]["modo"] == "pescador"


def test_resultado_con_offset_y_modo_igual_se_entiende(rx):
    vid = _llevar_a(Estado.ALERTA_CALETA)  # llamadas viejas: viaje_id + offset (aunque la tool ya mande modo)
    viajes.registrar_resultado_llamada(vid + viajes.OFFSET_VIAJE_FAMILIA, True, "ok", "", modo="familia")
    assert _viaje().estado == Estado.ALERTA_CALETA and _eventos(vid, "resultado_llamada")[-1]["modo"] == "familia"


@pytest.mark.parametrize("texto", ["no estamos bien", "hola, cómo va", "estamos mal"])
def test_en_alerta_un_mensaje_que_no_confirma_pide_confirmacion(rx, texto):
    vid = _llevar_a(Estado.ALERTA_CALETA)
    _tg(texto)
    assert _viaje().estado == Estado.ALERTA_CALETA and _eventos(vid, "alerta_resuelta") == []
    assert _a(rx, CHAT_JOSE)[-1] == whatsapp.TXT_CONFIRMAR


def test_ubicacion_en_alerta_resuelve(rx):
    vid = _llevar_a(Estado.ALERTA_SAR)
    _tg(location={"latitude": -36.6, "longitude": -73.3})
    assert _viaje().estado == Estado.EN_MAR
    assert "José mandó su ubicación por Telegram" in _eventos(vid, "alerta_resuelta")[0]["motivo"]


def test_atrasado_cualquier_mensaje_no_negativo_resuelve_y_no_avisa_contactos(rx):
    vid = _llevar_a(Estado.ATRASADO)
    al_sindicato = len(_a(rx, CHAT_SINDICATO))  # ya recibió el plan de zarpe (aviso informativo)
    _tg("seguimos pescando")
    assert _viaje().estado == Estado.EN_MAR
    (res,) = _eventos(vid, "alerta_resuelta")
    assert res["desde"] == "ATRASADO" and res["avisos"] == []  # nadie había sido alertado
    assert len(_a(rx, CHAT_SINDICATO)) == al_sindicato


def test_regreso_desde_alerta_sar_cierra_el_viaje(rx):
    _llevar_a(Estado.ALERTA_SAR)
    _tg("llegamos a tierra, todos bien")
    assert _viaje().estado == Estado.REGRESADO


def test_despues_de_resolver_no_re_alerta_aunque_el_eta_haya_vencido(rx, monkeypatch):
    vid = _llevar_a(Estado.ALERTA_CALETA)
    t = {"v": _viaje().eta_ts + timedelta(hours=2)}
    monkeypatch.setattr(reloj, "ahora", lambda: t["v"])
    _tg("ok")
    scheduler.tick()
    assert _viaje().estado == Estado.EN_MAR
    t["v"] += timedelta(minutes=config.INTERVALO_CHECKIN_MIN_DEFAULT)  # el ciclo de check-in sigue
    scheduler.tick()
    v = _viaje()
    assert v.estado == Estado.EN_MAR and v.checkin_pedido_ts is not None
    assert len(_eventos(vid, "alerta_resuelta")) == 1


# ------------------------------------------------------------------ manual y API
def test_resolucion_manual_desde_el_dashboard(rx):
    vid = _llevar_a(Estado.ALERTA_SAR)
    c = TestClient(app)
    r = c.post(f"/api/viajes/{vid}/resolver", params={"motivo": "lo vieron por radio"})
    assert r.status_code == 200 and r.json()["estado"] == "EN_MAR"
    res = r.json()["alerta_resuelta"]
    assert res["origen"] == "caleta" and res["motivo"].startswith("Resuelta por la caleta: lo vieron por radio")
    assert _a(rx, CHAT_JOSE)[-1] != viajes.TXT_RESUELTA_PESCADOR  # al pescador no se le escribe
    assert "está bien" in _a(rx, CHAT_SINDICATO)[-1]
    assert c.post(f"/api/viajes/{vid}/resolver").status_code == 409  # ya no hay alerta
    assert c.post("/api/viajes/9999/resolver").status_code == 404
    lista = {v["id"]: v for v in c.get("/api/viajes").json()}
    assert lista[vid]["alerta_resuelta"]["motivo"] == res["motivo"]
    assert c.get(f"/api/viajes/{vid}").json()["alerta_resuelta"]["desde"] == "ALERTA_SAR"
    assert lista[1]["alerta_resuelta"] is None
