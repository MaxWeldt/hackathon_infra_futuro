"""Canal Telegram con updates simulados: /start, vincular contacto, mismo pipeline que WhatsApp,
check-ins/recordatorios por Telegram, llamadas sin cambios, secret token, preflight y script."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from backend import config, db, reloj
from backend.main import app
from backend.models import Embarcacion, Estado, Evento, Pescador, Viaje
from backend.seed import seed
from backend.servicios import cuota, envios, notificaciones, preflight, scheduler, stt_tts, telegram, viajes
from backend.webhooks import whatsapp

TOKEN, SECRETO = "123456:ABC-token", "secreto-de-prueba"
JOSE_TEL, JOSE_USER, CHAT = "+56942165088", 4242, 4242
ZARPE = "salgo 12 millas al oeste, vamos 4, vuelvo a las 6"


@pytest.fixture()
def tg(monkeypatch):
    db.usar_engine("sqlite://")
    seed(reset=True)
    whatsapp.BORRADORES.clear()
    monkeypatch.setattr(config, "CANAL", "telegram")
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", TOKEN)
    monkeypatch.setattr(config, "TELEGRAM_WEBHOOK_SECRET", SECRETO)
    monkeypatch.setattr(config, "LLAMADAS_REALES", True)
    monkeypatch.setattr(config, "TELEFONOS_PERMITIDOS", [JOSE_TEL, "+56991280178"])
    monkeypatch.setattr(config, "NUMEROS_PERMITIDOS", {JOSE_TEL, "+56991280178"})
    reg = {"api": [], "wa": [], "llamar": [], "stt": []}

    def api(metodo, **p):
        reg["api"].append((metodo, p))
        if metodo == "getFile":
            return {"file_path": "voice/file_7.oga"}
        if metodo == "getMe":
            return {"username": "piriguin_bot", "first_name": "Pirigüín"}
        if metodo == "getWebhookInfo":
            return {"url": telegram.url_webhook(), "pending_update_count": 0}
        return {"message_id": len(reg["api"])}

    monkeypatch.setattr(telegram, "api", api)
    monkeypatch.setattr(notificaciones, "enviar_whatsapp", lambda *a, **k: reg["wa"].append(a))
    monkeypatch.setattr(notificaciones, "llamar", lambda to, modo, v: reg["llamar"].append((to, modo)) or "conv_1")
    monkeypatch.setattr(stt_tts, "transcribir", lambda url, ct: reg["stt"].append((url, ct)) or ZARPE)
    return reg


_uid = iter(range(1000, 10**6))


def _update(chat=CHAT, user=JOSE_USER, **mensaje) -> dict:
    return {"update_id": next(_uid), "message": {"message_id": 1, "chat": {"id": chat, "type": "private"},
                                                 "from": {"id": user, "first_name": "José"}, **mensaje}}


def _post(update, secreto=SECRETO):
    return TestClient(app).post("/webhooks/telegram", json=update,
                                headers={"X-Telegram-Bot-Api-Secret-Token": secreto} if secreto else {})


def _textos(reg, chat=CHAT):
    return [p["text"] for m, p in reg["api"] if m == "sendMessage" and p["chat_id"] == chat]


def _vincular_jose():
    _post(_update(contact={"phone_number": "56942165088", "first_name": "José", "user_id": JOSE_USER}))


def _viaje_jose() -> Viaje | None:
    with Session(db.engine) as s:
        p = s.exec(select(Pescador).where(Pescador.telefono_e164 == JOSE_TEL)).one()
        return s.exec(select(Viaje).where(Viaje.pescador_id == p.id)).first()


# ------------------------------------------------------------------ vinculación
def test_start_pide_el_numero_con_boton(tg):
    assert _post(_update(text="/start")).status_code == 200
    (metodo, p), = tg["api"]
    assert metodo == "sendMessage" and p["chat_id"] == CHAT
    boton = p["reply_markup"]["keyboard"][0][0]
    assert boton["request_contact"] is True and "Compartir mi número" in boton["text"]


def test_contacto_propio_vincula_chat_al_pescador(tg):
    _vincular_jose()  # Telegram manda el teléfono sin "+"
    with Session(db.engine) as s:
        p = s.exec(select(Pescador).where(Pescador.telegram_chat_id == CHAT)).one()
    assert p.nombre == "José Contreras" and p.telefono_e164 == JOSE_TEL
    (texto,) = _textos(tg)
    assert "Listo, José Contreras" in texto and JOSE_TEL in texto
    assert tg["api"][-1][1]["reply_markup"] == {"remove_keyboard": True}


def test_contacto_ajeno_no_vincula(tg):
    _post(_update(contact={"phone_number": "+56942165088", "first_name": "José", "user_id": 999}))
    with Session(db.engine) as s:
        assert s.exec(select(Pescador).where(Pescador.telegram_chat_id.is_not(None))).all() == []
    assert "SU propio número" in _textos(tg)[0]


def test_chat_sin_vincular_pide_start(tg):
    _post(_update(text=ZARPE))
    assert "/start" in _textos(tg)[0] and _viaje_jose() is None


def test_reset_conserva_el_chat_vinculado(tg):
    _vincular_jose()
    TestClient(app).post("/api/demo/reset")
    with Session(db.engine) as s:
        p = s.exec(select(Pescador).where(Pescador.telefono_e164 == JOSE_TEL)).one()
    assert p.telegram_chat_id == CHAT


# ------------------------------------------------------------------ mismo pipeline que WhatsApp
def test_zarpe_por_texto_responde_por_telegram(tg):
    _vincular_jose()
    _post(_update(text=ZARPE))
    v = _viaje_jose()
    assert v is not None and v.estado == Estado.EN_MAR and v.tripulantes == 4
    assert any("Zarpe registrado" in t for t in _textos(tg))
    assert tg["wa"] == []  # nada por WhatsApp
    assert cuota.resumen()["telegram_enviados_hoy"] >= 2


def test_nota_de_voz_usa_getfile_y_el_mismo_stt(tg):
    _vincular_jose()
    _post(_update(voice={"file_id": "AwACAgEAAx", "duration": 4, "mime_type": "audio/ogg"}))
    (url, ct), = tg["stt"]
    assert url.endswith("/voice/file_7.oga") and ct == "audio/ogg"
    assert ("getFile", {"file_id": "AwACAgEAAx"}) in tg["api"]
    assert _viaje_jose() is not None


def test_nombre_de_embarcacion_en_audio_actualiza_el_bote(tg, monkeypatch):
    _vincular_jose()
    monkeypatch.setattr(stt_tts, "transcribir", lambda *a: "Soy jose y voy en el barco elmanjar")

    _post(_update(voice={"file_id": "AwACAgEAAx", "duration": 4, "mime_type": "audio/ogg"}))

    with Session(db.engine) as s:
        p = s.exec(select(Pescador).where(Pescador.telefono_e164 == JOSE_TEL)).one()
        bote = s.exec(select(Embarcacion).where(Embarcacion.armador_id == p.id)).one()
    assert bote.nombre == "Elmanjar"


def test_ubicacion_es_checkin_con_posicion(tg):
    _vincular_jose()
    _post(_update(text=ZARPE))
    _post(_update(location={"latitude": -36.61, "longitude": -73.30}))
    v = _viaje_jose()
    assert (v.ultima_lat, v.ultima_lon) == (-36.61, -73.30)
    assert _textos(tg)[-1] == whatsapp.TXT_ANOTADO


def test_emergencia_y_regreso(tg):
    _vincular_jose()
    _post(_update(text=ZARPE))
    _post(_update(text="auxilio nos estamos hundiendo"))
    assert _viaje_jose().estado == Estado.ALERTA_CALETA
    assert any(m == "sendMessage" and p["chat_id"] == CHAT for m, p in tg["api"][-4:])  # instrucciones
    assert ("+56991280178", "familia") in tg["llamar"]  # la esposa recibe LLAMADA (no está en Telegram)
    _post(_update(text="llegué a tierra, todo bien"))
    assert _viaje_jose().estado == Estado.REGRESADO


# ------------------------------------------------------------------ check-ins y recordatorios del scheduler
def test_checkin_y_recordatorio_salen_por_telegram(tg, monkeypatch):
    _vincular_jose()
    _post(_update(text=ZARPE))
    v = _viaje_jose()
    t = {"v": reloj.ahora()}
    monkeypatch.setattr(reloj, "ahora", lambda: t["v"])
    t["v"] += timedelta(minutes=v.intervalo_checkin_min)
    scheduler.tick()
    t["v"] += timedelta(minutes=config.GRACIA_CHECKIN_MIN)
    scheduler.tick()
    assert _viaje_jose().estado == Estado.ATRASADO
    textos = _textos(tg)
    assert any("Todo bien" in x for x in textos) and any("no hemos sabido de la Doña Rosa" in x for x in textos)
    assert tg["wa"] == []


def test_sin_chat_vinculado_queda_telegram_omitido(tg):
    with Session(db.engine, expire_on_commit=False) as s:
        v = s.get(Viaje, 1)
        v.fantasma = False
        s.add(v)
        s.commit()
    with viajes.LOCK, Session(db.engine, expire_on_commit=False) as s:
        v = s.get(Viaje, 1)
        viajes.transicionar(v, Estado.ATRASADO, "test", s)
    with Session(db.engine) as s:
        ev = s.exec(select(Evento).where(Evento.viaje_id == 1, Evento.tipo == "telegram_omitido")).all()
    assert len(ev) == 1 and ev[0].detalle_json["accion"] == "recordatorio"


def test_nota_de_voz_activa_manda_sendvoice(tg, monkeypatch):
    _vincular_jose()
    monkeypatch.setattr(config, "NOTA_DE_VOZ", True)
    assert envios.mensaje(JOSE_TEL, "hola", "https://x.ngrok.app/static/audio/a.mp3") == envios.ENVIADO
    assert tg["api"][-1] == ("sendVoice", {"chat_id": CHAT, "voice": "https://x.ngrok.app/static/audio/a.mp3"})


def test_sin_token_solo_simula(tg, monkeypatch):
    _vincular_jose()
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "")
    n = len(tg["api"])
    assert envios.mensaje(JOSE_TEL, "hola") == envios.SIMULADO and len(tg["api"]) == n


def test_canal_whatsapp_no_cambia(tg, monkeypatch):
    monkeypatch.setattr(config, "CANAL", "whatsapp")
    monkeypatch.setattr(config, "WHATSAPP_REAL", True)
    monkeypatch.setattr(config, "WHATSAPP_DESTINO_DEMO", JOSE_TEL)
    assert envios.mensaje(JOSE_TEL, "hola") == envios.ENVIADO
    assert tg["wa"] == [(JOSE_TEL, "hola", None)] and tg["api"] == []


# ------------------------------------------------------------------ seguridad e idempotencia
def test_secret_token_invalido_se_rechaza(tg):
    assert _post(_update(text="/start"), secreto="otro").status_code == 401
    assert _post(_update(text="/start"), secreto=None).status_code == 401
    assert tg["api"] == []


def test_update_duplicado_se_procesa_una_vez_y_basura_no_da_500(tg):
    u = _update(text="/start")
    _post(u)
    _post(u)
    assert len(tg["api"]) == 1
    r = TestClient(app, raise_server_exceptions=False).post(
        "/webhooks/telegram", content=b"no es json", headers={"X-Telegram-Bot-Api-Secret-Token": SECRETO})
    assert r.status_code == 200


def test_errores_de_telegram_no_filtran_el_token(monkeypatch):
    import httpx

    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", TOKEN)

    def falla(url, **k):
        raise httpx.ConnectError(f"no pude conectar a {url}")

    monkeypatch.setattr(httpx, "post", falla)
    with pytest.raises(telegram.ErrorTelegram) as e:
        telegram.enviar_texto(1, "hola")
    assert TOKEN not in str(e.value) and "<TOKEN>" in str(e.value)


# ------------------------------------------------------------------ preflight y script
class _Resp:
    def __init__(self, data):
        self._d = data

    def json(self):
        return self._d


def test_preflight_canal_telegram(tg, monkeypatch):
    webhook = {"url": telegram.url_webhook()}

    def get(url, **k):
        if url.endswith("/getMe"):
            return _Resp({"ok": True, "result": {"username": "piriguin_bot"}})
        return _Resp({"ok": True, "result": webhook})

    monkeypatch.setattr(preflight, "_http_get", get)
    c = preflight.check_canal()
    assert c["check"] == "Canal Telegram" and c["estado"] == "⚠️" and "falta /start" in c["detalle"]
    _vincular_jose()
    c = preflight.check_canal()
    assert c["estado"] == "✅" and "@piriguin_bot" in c["detalle"] and "José Contreras" in c["detalle"]
    webhook["url"] = "https://vieja.ngrok.app/webhooks/telegram"
    c = preflight.check_canal()
    assert c["estado"] == "❌" and c["bloqueante"] and "telegram_set_webhook" in c["detalle"]
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "")
    assert preflight.check_canal()["estado"] == "❌"
    assert preflight.check_twilio()["ok"]  # Twilio no se exige con CANAL=telegram


def test_script_registra_webhook_con_secret(tg, monkeypatch):
    import importlib.util
    from pathlib import Path

    monkeypatch.setattr(config, "PUBLIC_BASE_URL", "https://demo.ngrok-free.dev")
    ruta = Path(__file__).resolve().parents[2] / "scripts" / "telegram_set_webhook.py"
    spec = importlib.util.spec_from_file_location("telegram_set_webhook", ruta)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.main([]) == 0
    ((_, p),) = [x for x in tg["api"] if x[0] == "setWebhook"]
    assert p["url"] == "https://demo.ngrok-free.dev/webhooks/telegram" and p["secret_token"] == SECRETO
    monkeypatch.setattr(config, "PUBLIC_BASE_URL", "http://localhost:8000")
    assert mod.main([]) == 1  # Telegram exige https público
