"""Notas de voz: SIEMPRE Groq Whisper (también en modo demo). Si Groq falla, no hay clave o la transcripción
viene vacía → "No le entendí el audio, ¿me lo puede escribir?" y no se crea nada. El mock de stt_tts no se usa."""
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from backend import config, db
from backend.main import app
from backend.models import Pescador, Viaje
from backend.seed import seed
from backend.servicios import preflight, stt_tts, telegram, transcripcion
from backend.webhooks import whatsapp

JOSE, CHAT = "+56942165088", 4242
TOKEN = "123456789:AAH-token-de-prueba-largo-xxxxxxxxxx"
ZARPE = "salgo de tongoy 8 millas al oeste, vamos 3, vuelvo a las 2"
TXT = "No le entendí el audio, ¿me lo puede escribir?"


@pytest.fixture()
def demo(monkeypatch):
    """Modo DEMO con la transcripción REAL (Groq) y sin red: se reemplazan descarga y Groq."""
    db.usar_engine("sqlite://")
    seed(reset=True)
    whatsapp.BORRADORES.clear()
    assert config.MODO_PILOTO is False
    monkeypatch.setattr(config, "GROQ_API_KEY", "gsk_prueba_123456")
    monkeypatch.setattr(transcripcion, "transcribir", transcripcion.transcribir_groq)
    monkeypatch.setattr(stt_tts, "transcribir", lambda *a: pytest.fail("el mock de stt_tts no se usa fuera de los tests"))
    reg = {"descargas": [], "groq": [], "enviados": []}
    monkeypatch.setattr(transcripcion, "descargar", lambda url: reg["descargas"].append(url) or b"OggS-audio")
    monkeypatch.setattr(transcripcion, "_groq", lambda nombre, audio: reg["groq"].append((nombre, audio)) or ZARPE)
    monkeypatch.setattr(whatsapp, "_enviar", lambda tel, texto, *a, **k: reg["enviados"].append(texto))
    return reg


def _viajes_de_jose():
    with Session(db.engine) as s:
        p = s.exec(select(Pescador).where(Pescador.telefono_e164 == JOSE)).one()
        return s.exec(select(Viaje).where(Viaje.pescador_id == p.id)).all()


def _audio(url="https://api.twilio.com/2010-04-01/Accounts/AC1/Messages/MM1/Media/ME1", ct="audio/ogg"):
    whatsapp.procesar_mensaje(f"whatsapp:{JOSE}", "", 1, url, ct)


def test_texto_exacto():
    assert whatsapp.TXT_NO_ENTENDI_AUDIO == TXT


def test_demo_usa_groq_whisper(demo):
    _audio()
    (v,) = _viajes_de_jose()
    assert v.zona_desc.startswith("8 millas") and v.tripulantes == 3
    assert demo["groq"] == [("audio.ogg", b"OggS-audio")] and len(demo["descargas"]) == 1


@pytest.mark.parametrize("falla", ["groq", "descarga", "sin_clave", "vacia"])
def test_si_groq_falla_pide_que_escriba(demo, monkeypatch, falla):
    def explota(*a):
        raise RuntimeError("503 Service Unavailable")

    if falla == "groq":
        monkeypatch.setattr(transcripcion, "_groq", explota)
    elif falla == "descarga":
        monkeypatch.setattr(transcripcion, "descargar", explota)
    elif falla == "sin_clave":
        monkeypatch.setattr(config, "GROQ_API_KEY", "")
    else:
        monkeypatch.setattr(transcripcion, "_groq", lambda *a: "   ")
    _audio()
    assert demo["enviados"] == [TXT] and _viajes_de_jose() == []


def test_audio_con_texto_escrito_sigue_con_el_texto(demo, monkeypatch):
    monkeypatch.setattr(transcripcion, "_groq", lambda *a: (_ for _ in ()).throw(RuntimeError("caído")))
    whatsapp.procesar_mensaje(f"whatsapp:{JOSE}", ZARPE, 1, "https://x/a.ogg", "audio/ogg")
    assert len(_viajes_de_jose()) == 1 and TXT not in demo["enviados"]


def test_telegram_en_demo_usa_groq(demo, monkeypatch):
    monkeypatch.setattr(config, "CANAL", "telegram")
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", TOKEN)
    monkeypatch.setattr(config, "TELEGRAM_WEBHOOK_SECRET", "s")
    monkeypatch.setattr(telegram, "api", lambda m, **p: {"file_path": "voice/f.oga"} if m == "getFile" else {"message_id": 1})
    with Session(db.engine) as s:
        p = s.exec(select(Pescador).where(Pescador.telefono_e164 == JOSE)).one()
        p.telegram_chat_id = CHAT
        s.add(p)
        s.commit()
    TestClient(app).post("/webhooks/telegram", headers={"X-Telegram-Bot-Api-Secret-Token": "s"}, json={
        "update_id": 99, "message": {"message_id": 1, "chat": {"id": CHAT}, "from": {"id": CHAT},
                                     "voice": {"file_id": "f1", "mime_type": "audio/ogg"}}})
    assert len(_viajes_de_jose()) == 1 and demo["descargas"][0].endswith("/voice/f.oga")


def test_twilio_descarga_con_auth_basica(monkeypatch):
    monkeypatch.setattr(config, "TWILIO_ACCOUNT_SID", "AC1")
    monkeypatch.setattr(config, "TWILIO_AUTH_TOKEN", "tok")
    pedidos = []

    class R:
        content = b"audio"

        def raise_for_status(self):
            pass

    monkeypatch.setattr(transcripcion.httpx, "get", lambda url, **k: pedidos.append((url, k.get("auth"))) or R())
    transcripcion.descargar("https://api.twilio.com/x/Media/ME1")
    transcripcion.descargar("https://api.telegram.org/file/botX/voice/f.oga")
    assert pedidos[0][1] == ("AC1", "tok") and pedidos[1][1] is None


def test_preflight_sin_clave_falla_tambien_en_demo(monkeypatch):
    monkeypatch.setattr(config, "GROQ_API_KEY", "")
    c = preflight.check_transcripcion()
    assert c["estado"] == preflight.FALLA and c["bloqueante"]
