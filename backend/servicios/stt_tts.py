# DUEÑO: Max — reemplazar mock por implementación real sin cambiar la firma
from backend import config


def transcribir(media_url: str, content_type: str) -> str:
    # MOCK (Max): descargar con auth básica de Twilio y usar ElevenLabs STT (es)
    return "zarpo con cuatro tripulantes a doce millas al oeste, vuelvo a las seis"


def sintetizar(texto: str) -> str:
    # MOCK (Max): TTS a backend/static/audio/<uuid>.mp3
    return f"{config.PUBLIC_BASE_URL}/static/audio/mock.mp3"
