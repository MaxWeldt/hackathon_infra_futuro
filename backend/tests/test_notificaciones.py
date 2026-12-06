from unittest.mock import Mock

import pytest

from backend import config
from backend.servicios import notificaciones

RECIPIENT = "+56912345678"


def test_enviar_whatsapp_envia_audio_antes_del_texto(monkeypatch):
    calls = []

    class Messages:
        def create(self, **kwargs):
            calls.append(kwargs)

    class TwilioClient:
        messages = Messages()

    monkeypatch.setattr(config, "TELEFONOS_PERMITIDOS", [RECIPIENT])
    monkeypatch.setattr(config, "TWILIO_WHATSAPP_FROM", "whatsapp:+14155238886")
    monkeypatch.setattr(notificaciones, "_twilio_client", lambda: TwilioClient())

    notificaciones.enviar_whatsapp(
        RECIPIENT,
        "Hola",
        "https://example.test/audio.mp3",
    )

    assert calls == [
        {
            "from_": "whatsapp:+14155238886",
            "to": f"whatsapp:{RECIPIENT}",
            "media_url": ["https://example.test/audio.mp3"],
        },
        {
            "from_": "whatsapp:+14155238886",
            "to": f"whatsapp:{RECIPIENT}",
            "body": "Hola",
        },
    ]


def test_enviar_whatsapp_rechaza_destinatario_fuera_de_lista(monkeypatch):
    monkeypatch.setattr(config, "TELEFONOS_PERMITIDOS", [])

    with pytest.raises(PermissionError, match="TELEFONOS_PERMITIDOS"):
        notificaciones.enviar_whatsapp(RECIPIENT, "Hola")


def test_llamar_envia_solicitud_al_agente_pescador(monkeypatch):
    response = Mock()
    response.json.return_value = {"conversation_id": "conv-123"}
    post = Mock(return_value=response)

    monkeypatch.setattr(config, "TELEFONOS_PERMITIDOS", [RECIPIENT])
    monkeypatch.setattr(config, "ELEVENLABS_API_KEY", "test-api-key")
    monkeypatch.setattr(config, "ELEVENLABS_AGENT_ID", "fisher-agent")
    monkeypatch.setattr(config, "ELEVENLABS_PHONE_NUMBER_ID", "twilio-number-id")
    monkeypatch.setattr(notificaciones.httpx, "post", post)

    call_id = notificaciones.llamar(
        RECIPIENT,
        "pescador",
        {"nombre": "Max", "viaje_id": 1},
    )

    assert call_id == "conv-123"
    assert post.call_args.kwargs["headers"] == {"xi-api-key": "test-api-key"}
    assert post.call_args.kwargs["json"] == {
        "agent_id": "fisher-agent",
        "agent_phone_number_id": "twilio-number-id",
        "to_number": RECIPIENT,
        "conversation_initiation_client_data": {
            "dynamic_variables": {
                "nombre": "Max",
                "producto": config.NOMBRE_PRODUCTO,
                "viaje_id": "1",
            },
        },
    }


def test_llamar_familia_falla_si_no_hay_agente_configurado(monkeypatch):
    monkeypatch.setattr(config, "TELEFONOS_PERMITIDOS", [RECIPIENT])
    monkeypatch.delenv("ELEVENLABS_FAMILY_AGENT_ID", raising=False)

    with pytest.raises(RuntimeError, match="agente de ElevenLabs"):
        notificaciones.llamar(RECIPIENT, "familia", {})


def test_llamar_asistencia_usa_su_agente_dedicado(monkeypatch):
    response = Mock()
    response.json.return_value = {"conversation_id": "c1"}
    post = Mock(return_value=response)
    monkeypatch.setattr(config, "TELEFONOS_PERMITIDOS", [RECIPIENT])
    monkeypatch.setattr(config, "ELEVENLABS_ASSISTANCE_AGENT_ID", "assistance-agent")
    monkeypatch.setattr(config, "ELEVENLABS_API_KEY", "test-api-key")
    monkeypatch.setattr(config, "ELEVENLABS_PHONE_NUMBER_ID", "twilio-number-id")
    monkeypatch.setattr(notificaciones.httpx, "post", post)

    call_id = notificaciones.llamar(RECIPIENT, "asistencia", {"viaje_id": 12, "modo": "asistencia"})
    assert call_id == "c1"
    assert post.call_args.kwargs["json"]["agent_id"] == "assistance-agent"
    variables = post.call_args.kwargs["json"]["conversation_initiation_client_data"]["dynamic_variables"]
    assert variables["modo"] == "asistencia"


def test_llamar_asistencia_falla_si_no_hay_agente_configurado(monkeypatch):
    monkeypatch.setattr(config, "TELEFONOS_PERMITIDOS", [RECIPIENT])
    monkeypatch.setattr(config, "ELEVENLABS_ASSISTANCE_AGENT_ID", "")

    with pytest.raises(RuntimeError, match="agente de ElevenLabs"):
        notificaciones.llamar(RECIPIENT, "asistencia", {})


def test_avisar_contactos_llama_a_familia_pero_no_al_sindicato(monkeypatch):
    from backend.servicios import viajes

    contacts = [
        {"nombre": "María", "telefono": RECIPIENT, "relacion": "esposa"},
        {"nombre": "Sindicato", "telefono": "+56911111111", "relacion": "sindicato"},
    ]
    send = Mock()
    call = Mock()
    monkeypatch.setattr(viajes, "obtener_contactos", lambda _: contacts)
    monkeypatch.setattr(config, "TELEFONOS_PERMITIDOS", [RECIPIENT, "+56911111111"])
    monkeypatch.setattr(config, "ELEVENLABS_API_KEY", "test-api-key")
    monkeypatch.setattr(config, "ELEVENLABS_PHONE_NUMBER_ID", "twilio-number-id")
    monkeypatch.setattr(notificaciones, "enviar_whatsapp", send)
    monkeypatch.setattr(notificaciones, "llamar", call)
    monkeypatch.setenv("ELEVENLABS_FAMILY_AGENT_ID", "family-agent")

    notificaciones.avisar_contactos(7, "Alerta", llamar_tambien=True)

    assert send.call_count == 2
    call.assert_called_once_with(
        RECIPIENT,
        "familia",
        {"nombre": "María", "viaje_id": 7, "producto": config.NOMBRE_PRODUCTO},
    )


def test_avisar_contactos_valida_toda_la_lista_antes_de_enviar(monkeypatch):
    from backend.servicios import viajes

    contacts = [
        {"nombre": "María", "telefono": RECIPIENT, "relacion": "esposa"},
        {"nombre": "Sindicato", "telefono": "+56911111111", "relacion": "sindicato"},
    ]
    send = Mock()
    monkeypatch.setattr(viajes, "obtener_contactos", lambda _: contacts)
    monkeypatch.setattr(config, "TELEFONOS_PERMITIDOS", [RECIPIENT])
    monkeypatch.setattr(notificaciones, "enviar_whatsapp", send)

    with pytest.raises(PermissionError, match="TELEFONOS_PERMITIDOS"):
        notificaciones.avisar_contactos(7, "Alerta")

    send.assert_not_called()
