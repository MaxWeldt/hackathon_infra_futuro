# DUEÑO: Lucas — qué se acepta solo desde el PC del servidor
"""El backend queda expuesto por ngrok (webhooks de Telegram/WhatsApp/llamadas y el link público del dashboard).
Lo que cambia datos a mano (controles de demo, "Resolver alerta"), gasta servicios (transcripción, deriva) o
muestra configuración y datos personales (preflight, export) solo se acepta desde
el propio PC: cliente localhost y SIN cabeceras de proxy. ngrok entra por 127.0.0.1 pero siempre agrega
X-Forwarded-For, así que todo lo que llega por ngrok responde 403. Los webhooks no pasan por aquí.
Las lecturas del dashboard siguen públicas, pero con los teléfonos enmascarados (para_publico).
"""
import re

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


# ---- datos personales en las lecturas públicas (dashboard por ngrok) -------------------------------------------
# Teléfonos con "+" (E.164) o chilenos sin "+" (56 + 9 dígitos), también dentro de textos (guion SAR, eventos).
_TELEFONO = re.compile(r"\+\d{8,15}(?!\d)|(?<![\d+])56\d{9}(?!\d)")
CAMPOS_OCULTOS = ("telegram_chat_id",)  # identificador del chat del pescador: no se muestra por el link público


def _mascara(m: re.Match) -> str:
    t = m.group()
    digitos = t.lstrip("+")
    return f"{'+' if t.startswith('+') else ''}{digitos[:3]}****{digitos[-4:]}"  # +56942165088 → +569****5088


def enmascarar(datos):
    """Copia de `datos` (dict/list/str anidados) con los teléfonos enmascarados y sin CAMPOS_OCULTOS."""
    if isinstance(datos, str):
        return _TELEFONO.sub(_mascara, datos)
    if isinstance(datos, dict):
        return {k: (None if k in CAMPOS_OCULTOS else enmascarar(v)) for k, v in datos.items()}
    if isinstance(datos, (list, tuple)):
        return [enmascarar(x) for x in datos]
    return datos


def para_publico(request: Request, datos):
    """Desde el propio PC, los datos completos; por ngrok u otro equipo, con los teléfonos enmascarados."""
    return datos if es_local(request) else enmascarar(datos)
