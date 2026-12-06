# DUEÑO: Lucas — cliente mínimo de la Bot API de Telegram (canal alternativo a WhatsApp)
"""Único punto que habla con api.telegram.org. Los tests reemplazan `api()`.

El token va en la URL de la Bot API: NINGÚN error que salga de aquí lo incluye (los mensajes de httpx
traen la URL completa), para que no termine en logs ni en eventos.
"""
import httpx

from backend import config

API = "https://api.telegram.org"
TIMEOUT_S = 10
BOTON_COMPARTIR = "📱 Compartir mi número"
TECLADO_CONTACTO = {
    "keyboard": [[{"text": BOTON_COMPARTIR, "request_contact": True}]],
    "resize_keyboard": True,
    "one_time_keyboard": True,
}
QUITAR_TECLADO = {"remove_keyboard": True}


class ErrorTelegram(RuntimeError):
    pass


def sin_token(texto: str) -> str:
    return texto.replace(config.TELEGRAM_BOT_TOKEN, "<TOKEN>") if config.TELEGRAM_BOT_TOKEN else texto


def api(metodo: str, **params) -> dict | list | bool:
    """POST a la Bot API. Devuelve `result` o lanza ErrorTelegram (sin el token en el mensaje)."""
    if not config.TELEGRAM_BOT_TOKEN:
        raise ErrorTelegram("Falta TELEGRAM_BOT_TOKEN")
    try:
        r = httpx.post(f"{API}/bot{config.TELEGRAM_BOT_TOKEN}/{metodo}", json=params, timeout=TIMEOUT_S)
        datos = r.json()
    except Exception as e:  # noqa: BLE001
        raise ErrorTelegram(f"Telegram {metodo}: {type(e).__name__}: {sin_token(str(e))[:150]}") from None
    if not datos.get("ok"):
        raise ErrorTelegram(f"Telegram {metodo}: {datos.get('error_code')} {sin_token(str(datos.get('description')))}")
    return datos["result"]


def enviar_texto(chat_id: int, texto: str, teclado: dict | None = None) -> dict:
    params = {"chat_id": chat_id, "text": texto}
    if teclado is not None:
        params["reply_markup"] = teclado
    return api("sendMessage", **params)


def enviar_voz(chat_id: int, url: str) -> dict:
    """Nota de voz desde una URL pública (OGG/OPUS, MP3 o M4A)."""
    return api("sendVoice", chat_id=chat_id, voice=url)


def url_archivo(file_id: str) -> str:
    """URL de descarga de un archivo (nota de voz). Ojo: contiene el token; no imprimirla."""
    ruta = api("getFile", file_id=file_id)["file_path"]
    return f"{API}/file/bot{config.TELEGRAM_BOT_TOKEN}/{ruta}"


def url_webhook() -> str:
    return f"{config.PUBLIC_BASE_URL.rstrip('/')}/webhooks/telegram"
