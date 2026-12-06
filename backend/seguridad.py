# DUEÑO: Lucas — qué se acepta solo desde el PC del servidor
"""El backend queda expuesto por ngrok (webhooks de Telegram/WhatsApp/llamadas y el link público del dashboard).
Lo que cambia datos a mano (controles de demo, "Resolver alerta") o exporta datos personales solo se acepta desde
el propio PC: cliente localhost y SIN cabeceras de proxy. ngrok entra por 127.0.0.1 pero siempre agrega
X-Forwarded-For, así que todo lo que llega por ngrok responde 403. Los webhooks no pasan por aquí.
"""
from fastapi import HTTPException, Request

LOCALES = {"127.0.0.1", "::1", "localhost"}
CABECERAS_PROXY = ("x-forwarded-for", "x-forwarded-host", "x-real-ip", "forwarded", "ngrok-trace-id")


def es_local(request: Request) -> bool:
    host = request.client.host if request.client else ""
    return host in LOCALES and not any(h in request.headers for h in CABECERAS_PROXY)


def solo_local(request: Request) -> None:
    """Dependencia de FastAPI: 403 si la petición no viene del propio PC (p. ej. llega por ngrok)."""
    if not es_local(request):
        raise HTTPException(403, "Solo desde el PC del servidor (http://localhost:8000), no por el link público")
