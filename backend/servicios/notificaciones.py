import logging

log = logging.getLogger(__name__)


def enviar_whatsapp(to_e164: str, texto: str, audio_url: str | None = None) -> None:
    # MOCK (Max)
    log.info("WA -> %s: %s (audio=%s)", to_e164, texto, audio_url)


def llamar(to_e164: str, modo: str, variables: dict) -> str:
    # MOCK (Max): modo = "pescador" | "familia"
    log.info("LLAMADA %s -> %s %s", modo, to_e164, variables)
    return "mock-call-id"


def avisar_contactos(viaje_id: int, texto: str, llamar_tambien: bool = False) -> None:
    # MOCK (Max)
    log.info("AVISAR contactos viaje=%s llamar=%s: %s", viaje_id, llamar_tambien, texto)
