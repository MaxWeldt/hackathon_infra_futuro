# DUEÑO: Lucas — webhook del bot de Telegram (canal alternativo a WhatsApp)
"""POST /webhooks/telegram. Responde 200 al instante y procesa en background.

- "/start" → pide el teléfono con el botón "Compartir mi número" (request_contact).
- Contacto compartido (el PROPIO del usuario) → teléfono a E.164 y se guarda chat_id en el Pescador
  (en DEMO_MODE un número desconocido se inscribe solo, igual que por WhatsApp).
- Texto, nota de voz (getFile → mismo STT) y ubicación de un chat vinculado → EXACTAMENTE el mismo
  pipeline que WhatsApp (whatsapp.procesar_mensaje: parser, zarpe, check-in, emergencia, regreso).
  La respuesta vuelve por Telegram (envios.CANAL_RESPUESTA).

Seguridad: se exige el header X-Telegram-Bot-Api-Secret-Token (lo registra scripts/telegram_set_webhook.py).
Idempotencia por update_id. Nunca responde 500.
"""
import hmac
import logging

from fastapi import APIRouter, BackgroundTasks, Request
from fastapi.responses import JSONResponse
from sqlmodel import Session, select

from backend import config, db
from backend.models import Pescador
from backend.servicios import cuota, envios, externos, telegram, viajes
from backend.webhooks import whatsapp

router = APIRouter(prefix="/webhooks")
log = logging.getLogger(__name__)

TXT_START = ("Hola, soy {producto}, el vigía de su caleta. Para cuidarlo en el mar necesito su número: "
             "toque el botón «" + telegram.BOTON_COMPARTIR + "».")
TXT_PEDIR_START = "Antes de empezar necesito su número: toque /start y luego «" + telegram.BOTON_COMPARTIR + "»."
TXT_VINCULADO = "Listo, {nombre}. Su número {tel} quedó vinculado. " + whatsapp.TXT_AYUDA
TXT_CONTACTO_AJENO = "Por seguridad, comparta SU propio número con el botón «" + telegram.BOTON_COMPARTIR + "»."


@router.post("/telegram")
async def telegram_webhook(request: Request, background: BackgroundTasks):
    try:
        secreto = config.TELEGRAM_WEBHOOK_SECRET
        recibido = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if secreto and not hmac.compare_digest(recibido, secreto):
            print("[TG] update rechazado: secret token inválido")
            return JSONResponse({"ok": False}, status_code=401)
        update = await request.json()
        if not isinstance(update, dict):
            return {"ok": True}
        if whatsapp._primera_vez(f"tg:{update.get('update_id')}"):
            background.add_task(procesar_update, update)
        else:
            print(f"[TG] update {update.get('update_id')} duplicado: ignorado")
    except Exception:  # noqa: BLE001
        log.exception("webhook de Telegram falló (se responde 200 igual)")
    return {"ok": True}


# ------------------------------------------------------------------ procesamiento
def _responder(chat_id: int, texto: str, teclado: dict | None = None) -> None:
    """Respuesta directa a un chat (sin teléfono vinculado todavía: /start, contacto)."""
    destino = f"chat:{chat_id}"
    if not config.TELEGRAM_BOT_TOKEN:
        print(f"[TG simulado] -> {destino}: {texto}")
        cuota.registrar("telegram", envios.SIMULADO, destino, texto)
        return
    try:
        externos.llamar(externos.TELEGRAM, "sendMessage", telegram.enviar_texto, chat_id, texto, teclado)
        cuota.registrar("telegram", envios.ENVIADO, destino, texto)
    except Exception as e:  # noqa: BLE001
        cuota.registrar("telegram", envios.ERROR, destino, texto)
        externos.registrar(e, servicio=externos.TELEGRAM, operacion="sendMessage")


def _telefono_de_chat(chat_id: int) -> str | None:
    with Session(db.engine) as s:
        return s.exec(select(Pescador.telefono_e164).where(Pescador.telegram_chat_id == chat_id)).first()


def _vincular(chat_id: int, msg: dict) -> None:
    contacto = msg["contact"]
    if not contacto.get("user_id") or contacto.get("user_id") != (msg.get("from") or {}).get("id"):
        _responder(chat_id, TXT_CONTACTO_AJENO, telegram.TECLADO_CONTACTO)
        return
    tel = config.normalizar_telefono(contacto.get("phone_number"))
    with viajes.LOCK, Session(db.engine) as s:
        p = whatsapp._pescador_por_telefono(s, tel)  # en DEMO_MODE inscribe un número nuevo
        if p is None:
            nombre = None
        else:
            for otro in s.exec(select(Pescador).where(Pescador.telegram_chat_id == chat_id, Pescador.id != p.id)).all():
                otro.telegram_chat_id = None  # un chat = un pescador
                s.add(otro)
            p.telegram_chat_id = chat_id
            s.add(p)
            s.commit()
            nombre = p.nombre
    if nombre is None:
        _responder(chat_id, whatsapp.TXT_NO_REGISTRADO.format(producto=config.NOMBRE_PRODUCTO), telegram.QUITAR_TECLADO)
        return
    print(f"[TG] chat {chat_id} vinculado a {nombre} ({tel})")
    _responder(chat_id, TXT_VINCULADO.format(nombre=nombre, tel=tel), telegram.QUITAR_TECLADO)


def procesar_update(update: dict) -> None:
    msg = update.get("message")
    if not isinstance(msg, dict) or "chat" not in msg:
        return  # ediciones, botones, etc.: no se usan
    chat_id = msg["chat"]["id"]
    try:
        texto = (msg.get("text") or msg.get("caption") or "").strip()
        print(f"[TG] chat={chat_id} texto={texto!r} voz={'voice' in msg or 'audio' in msg} ubicacion={'location' in msg}"
              f" contacto={'contact' in msg} update={update.get('update_id')}")
        if texto.startswith("/start"):
            _responder(chat_id, TXT_START.format(producto=config.NOMBRE_PRODUCTO), telegram.TECLADO_CONTACTO)
            return
        if "contact" in msg:
            _vincular(chat_id, msg)
            return
        tel = _telefono_de_chat(chat_id)
        if not tel:
            _responder(chat_id, TXT_PEDIR_START, telegram.TECLADO_CONTACTO)
            return

        num_media, media_url, content_type = 0, None, None
        voz = msg.get("voice") or msg.get("audio")
        if voz:
            try:
                media_url = externos.llamar(externos.TELEGRAM, "getFile", telegram.url_archivo, voz["file_id"])
                num_media, content_type = 1, voz.get("mime_type") or "audio/ogg"
            except Exception as e:  # noqa: BLE001
                externos.registrar(e, servicio=externos.TELEGRAM, operacion="getFile")
                if not texto:
                    _responder(chat_id, whatsapp.TXT_NO_ENTENDI_AUDIO)
                    return
        ubicacion = msg.get("location") or {}
        lat, lon = ubicacion.get("latitude"), ubicacion.get("longitude")

        marca = envios.CANAL_RESPUESTA.set("telegram")  # todo lo que responda este pipeline sale por Telegram
        try:
            whatsapp.procesar_mensaje(tel, texto, num_media, media_url, content_type, lat, lon)
        finally:
            envios.CANAL_RESPUESTA.reset(marca)
    except Exception:  # noqa: BLE001
        log.exception("procesar_update falló")
        _responder(chat_id, whatsapp.TXT_ERROR)
