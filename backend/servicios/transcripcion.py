# DUEÑO: Lucas — transcripción real de notas de voz (Groq Whisper) para el núcleo
"""TODA nota de voz (demo y piloto, WhatsApp y Telegram) se transcribe aquí: se descarga el audio
(Telegram: URL del getFile; Twilio: auth básica) y va a Groq (whisper-large-v3-turbo, español), igual que
POST /transcribir de Benja. stt_tts.transcribir (mock de Max) ya no se usa en el núcleo: solo en los tests
(conftest reemplaza `transcribir` por el mock para que no salgan a la red).

Los errores nunca incluyen el token del bot (la URL de Telegram lo trae).
"""
from urllib.parse import urlparse

import httpx

from backend import config
from backend.servicios import telegram

MODELO = "whisper-large-v3-turbo"
TIMEOUT_DESCARGA_S = 10
TIMEOUT_GROQ_S = 20
EXTENSIONES = {"ogg": "ogg", "oga": "ogg", "opus": "ogg", "mpeg": "mp3", "mp3": "mp3", "mp4": "m4a", "m4a": "m4a",
               "x-m4a": "m4a", "aac": "m4a", "wav": "wav", "x-wav": "wav", "webm": "webm", "amr": "amr"}


def _nombre_archivo(content_type: str | None) -> str:
    sub = (content_type or "audio/ogg").split("/")[-1].split(";")[0].strip().lower()
    return f"audio.{EXTENSIONES.get(sub, 'ogg')}"


def descargar(media_url: str) -> bytes:
    host = urlparse(media_url).netloc
    auth = (config.TWILIO_ACCOUNT_SID, config.TWILIO_AUTH_TOKEN) if host.endswith("twilio.com") else None
    r = httpx.get(media_url, auth=auth, timeout=TIMEOUT_DESCARGA_S, follow_redirects=True)
    r.raise_for_status()
    if not r.content:
        raise ValueError("audio vacío")
    return r.content


def _groq(nombre: str, audio: bytes) -> str:
    from groq import Groq

    cliente = Groq(api_key=config.GROQ_API_KEY, timeout=TIMEOUT_GROQ_S, max_retries=1)
    t = cliente.audio.transcriptions.create(file=(nombre, audio), model=MODELO, language="es",
                                            response_format="json")
    return (t.text or "").strip()


def transcribir_groq(media_url: str, content_type: str | None = None) -> str:
    """Misma firma que stt_tts.transcribir. Lanza RuntimeError (sin secretos) si no se puede."""
    if not config.GROQ_API_KEY:
        raise RuntimeError("Falta GROQ_API_KEY: no se pueden transcribir notas de voz")
    try:
        return _groq(_nombre_archivo(content_type), descargar(media_url))
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"{type(e).__name__}: {telegram.sin_token(str(e))[:200]}") from None


transcribir = transcribir_groq  # punto de uso del núcleo (los tests lo reemplazan)
