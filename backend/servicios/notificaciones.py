import os
import re
from urllib.parse import urlparse

import httpx
from twilio.rest import Client

from backend import config

_E164_PATTERN = re.compile(r"^\+[1-9]\d{7,14}$")
_ELEVENLABS_OUTBOUND_CALL_URL = "https://api.elevenlabs.io/v1/convai/twilio/outbound-call"


def _validate_recipient(to_e164: str) -> None:
    if not _E164_PATTERN.fullmatch(to_e164):
        raise ValueError("El destinatario debe estar en formato E.164, por ejemplo +569XXXXXXXX")
    if to_e164 not in config.TELEFONOS_PERMITIDOS:
        raise PermissionError(f"El número {to_e164} no está en TELEFONOS_PERMITIDOS")


def _twilio_client() -> Client:
    if not config.TWILIO_ACCOUNT_SID or not config.TWILIO_AUTH_TOKEN:
        raise RuntimeError("Faltan TWILIO_ACCOUNT_SID o TWILIO_AUTH_TOKEN en la configuración")
    return Client(config.TWILIO_ACCOUNT_SID, config.TWILIO_AUTH_TOKEN)


def _agent_id(modo: str) -> str:
    if modo == "pescador":
        agent_id = config.ELEVENLABS_AGENT_ID
    elif modo == "familia":
        agent_id = os.getenv("ELEVENLABS_FAMILY_AGENT_ID", "")
    elif modo == "asistencia":
        agent_id = config.ELEVENLABS_ASSISTANCE_AGENT_ID
    else:
        raise ValueError("modo debe ser 'pescador', 'familia' o 'asistencia'")

    if not agent_id:
        raise RuntimeError(f"Falta configurar el agente de ElevenLabs para modo={modo}")
    return agent_id


def enviar_whatsapp(to_e164: str, texto: str, audio_url: str | None = None) -> None:
    _validate_recipient(to_e164)
    if not texto.strip() and not audio_url:
        raise ValueError("Se requiere texto o audio para enviar un WhatsApp")
    if audio_url and (
        urlparse(audio_url).scheme not in {"http", "https"} or not urlparse(audio_url).netloc
    ):
        raise ValueError("audio_url debe ser una URL HTTP o HTTPS pública")

    if not config.TWILIO_WHATSAPP_FROM.startswith("whatsapp:+"):
        raise RuntimeError("TWILIO_WHATSAPP_FROM debe tener formato whatsapp:+E164")

    client = _twilio_client()
    to_whatsapp = f"whatsapp:{to_e164}"
    if audio_url:
        client.messages.create(
            from_=config.TWILIO_WHATSAPP_FROM,
            to=to_whatsapp,
            media_url=[audio_url],
        )
    if texto.strip():
        client.messages.create(
            from_=config.TWILIO_WHATSAPP_FROM,
            to=to_whatsapp,
            body=texto,
        )


def llamar(to_e164: str, modo: str, variables: dict[str, str | int | float | bool]) -> str:
    _validate_recipient(to_e164)
    agent_id = _agent_id(modo)

    if not config.ELEVENLABS_API_KEY:
        raise RuntimeError("Falta ELEVENLABS_API_KEY en la configuración")
    if not config.ELEVENLABS_PHONE_NUMBER_ID:
        raise RuntimeError("Falta ELEVENLABS_PHONE_NUMBER_ID en la configuración")

    dynamic_variables = {key: str(value) for key, value in variables.items()}
    dynamic_variables["producto"] = config.NOMBRE_PRODUCTO
    response = httpx.post(
        _ELEVENLABS_OUTBOUND_CALL_URL,
        headers={"xi-api-key": config.ELEVENLABS_API_KEY},
        json={
            "agent_id": agent_id,
            "agent_phone_number_id": config.ELEVENLABS_PHONE_NUMBER_ID,
            "to_number": to_e164,
            "conversation_initiation_client_data": {
                "dynamic_variables": dynamic_variables,
            },
        },
        timeout=30.0,
    )
    response.raise_for_status()
    result = response.json()
    for key in ("conversation_id", "call_sid", "callSid"):
        call_id = result.get(key)
        if call_id:
            return str(call_id)
    raise RuntimeError("ElevenLabs aceptó la solicitud sin devolver un ID de llamada")


def avisar_contactos(viaje_id: int, texto: str, llamar_tambien: bool = False) -> None:
    from backend.servicios import viajes

    if not texto.strip():
        raise ValueError("El texto de aviso no puede estar vacío")
    contactos = viajes.obtener_contactos(viaje_id)
    if not contactos:
        raise ValueError(f"El viaje {viaje_id} no tiene contactos para notificar")

    contactos_a_llamar = [
        contacto for contacto in contactos if contacto.get("relacion") != "sindicato"
    ]
    for contacto in contactos:
        _validate_recipient(contacto["telefono"])

    if llamar_tambien and contactos_a_llamar:
        _agent_id("familia")
        if not config.ELEVENLABS_API_KEY or not config.ELEVENLABS_PHONE_NUMBER_ID:
            raise RuntimeError("Falta configurar ElevenLabs para realizar llamadas a los contactos")

    for contacto in contactos:
        enviar_whatsapp(contacto["telefono"], texto)
        if llamar_tambien and contacto.get("relacion") != "sindicato":
            llamar(
                contacto["telefono"],
                "familia",
                {
                    "nombre": contacto["nombre"],
                    "viaje_id": viaje_id,
                    "producto": config.NOMBRE_PRODUCTO,
                },
            )
