# DUEÑO: Lucas — webhook del bot de Telegram (canal alternativo a WhatsApp)
"""POST /webhooks/telegram. Responde 200 al instante y procesa en background.

- "/start" → pide el teléfono con el botón "Compartir mi número" (request_contact).
- Contacto compartido (el PROPIO del usuario) → teléfono a E.164 y se guarda chat_id en el Pescador
  (en DEMO_MODE un número desconocido se inscribe solo, igual que por WhatsApp).
- MODO_PILOTO: un número nuevo se inscribe con su nombre de perfil de Telegram en la caleta principal
  (Tongoy) y se le pregunta "¿Cómo se llama su embarcación?"; la respuesta crea la Embarcación y llega la
  bienvenida del piloto (cómo usarlo + "Es una prueba"). Si ya existía, se lo saluda por su nombre.
- Texto, nota de voz (getFile → mismo STT) y ubicación de un chat vinculado → EXACTAMENTE el mismo
  pipeline que WhatsApp (whatsapp.procesar_mensaje: parser, zarpe, check-in, emergencia, regreso).
  La respuesta vuelve por Telegram (envios.CANAL_RESPUESTA).

Seguridad: se exige el header X-Telegram-Bot-Api-Secret-Token (lo registra scripts/telegram_set_webhook.py).
Idempotencia por update_id. Nunca responde 500.
"""
import hmac
import logging
import re

from fastapi import APIRouter, BackgroundTasks, Request
from fastapi.responses import JSONResponse
from sqlmodel import Session, select

from backend import config, db
from backend.models import Embarcacion, Pescador
from backend.servicios import cuota, envios, externos, parser_llm, telegram, viajes
from backend.webhooks import whatsapp

router = APIRouter(prefix="/webhooks")
log = logging.getLogger(__name__)

TXT_START = ("Hola, soy {producto}, el vigía de su caleta. Para cuidarlo en el mar necesito su número: "
             "toque el botón «" + telegram.BOTON_COMPARTIR + "».")
TXT_PEDIR_START = "Antes de empezar necesito su número: toque /start y luego «" + telegram.BOTON_COMPARTIR + "»."
TXT_VINCULADO = "Listo, {nombre}. Su número {tel} quedó vinculado. " + whatsapp.TXT_AYUDA
TXT_CONTACTO_AJENO = "Por seguridad, comparta SU propio número con el botón «" + telegram.BOTON_COMPARTIR + "»."

# ---- piloto
TXT_PILOTO_NUEVO = "Hola, {nombre}. Quedó inscrito en {producto} ({caleta}). ¿Cómo se llama su embarcación?"
TXT_PILOTO_PEDIR_BOTE = "Hola, {nombre}. Antes de empezar: ¿cómo se llama su embarcación?"
TXT_PILOTO_HOLA = "Hola de nuevo, {nombre}. Su número {tel} quedó vinculado."
TXT_BOTE_ANOTADO = "Anotado: su embarcación es «{bote}»."
TXT_PILOTO_EQUIPO = ("Listo, {nombre}. Este chat es del equipo del piloto: aquí le llegarán las alertas de los "
                     "pescadores (en vez de a sus familias).")
TXT_BIENVENIDA_PILOTO = (
    "Así funciona:\n"
    "1. Antes de zarpar, mándeme un audio o un texto: a dónde va, cuántos van y a qué hora vuelve.\n"
    "2. Cuando le pregunte cómo va, respóndame «ok».\n"
    "3. Al volver, escríbame «llegamos».\n"
    "Es una prueba: no reemplaza sus medidas de seguridad habituales."
)
# Respuestas que NO son un nombre de embarcación aunque lleguen cuando se pregunta por ella
_NO_ES_BOTE = {"ok", "okay", "oki", "bien", "todo bien", "estamos bien", "sin novedad", "si", "sí", "no", "hola",
               "gracias", "listo", "dale", "ya"}
_PREFIJO_BOTE = re.compile(r"^((mi|la|el)\s+(bote|barco|lancha|embarcaci[oó]n|nave)\s+)?(se\s+llama|es)\s+", re.I)
_NOMBRE_BOTE_EN_MENSAJE = re.compile(
    r"(?:\b(?:(?:mi|el|la)\s+)?(?:bote|barco|lancha|embarcaci[oó]n|nave)"
    r"(?:\s+(?:se\s+llama|es|llamad[oa])|\s*:)"
    r"|\bse\s+llama"
    r"|\b(?:voy|vamos)\s+en\s+(?:(?:mi|el|la)\s+)?(?:bote|barco|lancha|embarcaci[oó]n|nave))"
    r"\s+([^,.;!?]+)",
    re.I,
)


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


def nombre_de_perfil(msg: dict) -> str:
    """Nombre de perfil de Telegram (from); si no viene, el de la tarjeta de contacto."""
    for fuente in (msg.get("from") or {}, msg.get("contact") or {}):
        nombre = " ".join(x.strip() for x in (fuente.get("first_name") or "", fuente.get("last_name") or "") if x.strip())
        if nombre:
            return nombre[:60]
    return ""


def nombre_embarcacion(texto: str) -> str | None:
    """'se llama Doña Rosa' → 'Doña Rosa'. None si el texto es otra cosa (zarpe, regreso, emergencia, "ok")."""
    t = _PREFIJO_BOTE.sub("", (texto or "").strip()).strip(" \"'«»“”.!¡¿?").strip()
    if not t or len(t) > 40 or len(t.split()) > 6 or t.lower() in _NO_ES_BOTE or t.startswith("/"):
        return None
    r = parser_llm.parsear_regex(texto)
    if r["es_emergencia"] or r["intencion"] in ("zarpe", "regreso", "emergencia"):
        return None
    return t[0].upper() + t[1:]


def _bote_de(s: Session, pescador_id: int) -> Embarcacion | None:
    return s.exec(select(Embarcacion).where(Embarcacion.armador_id == pescador_id)).first()


def _vincular_piloto(chat_id: int, msg: dict, tel: str) -> None:
    with viajes.LOCK, Session(db.engine) as s:
        p = s.exec(select(Pescador).where(Pescador.telefono_e164 == tel)).first()
        nuevo = p is None
        if nuevo:
            caleta = whatsapp.caleta_principal(s)
            if caleta is None:
                _responder(chat_id, whatsapp.TXT_ERROR, telegram.QUITAR_TECLADO)
                return
            p = Pescador(nombre=nombre_de_perfil(msg) or f"Pescador {tel[-4:]}", telefono_e164=tel,
                         caleta_id=caleta.id, contactos_emergencia=[])
            s.add(p)
            s.flush()
        for otro in s.exec(select(Pescador).where(Pescador.telegram_chat_id == chat_id, Pescador.id != p.id)).all():
            otro.telegram_chat_id = None  # un chat = un pescador
            s.add(otro)
        p.telegram_chat_id = chat_id
        s.add(p)
        s.commit()
        nombre, caleta_nombre, bote = p.nombre, whatsapp._caleta_dict(s, p.caleta_id).get("nombre", ""), _bote_de(s, p.id)
    print(f"[TG] piloto: chat {chat_id} {'INSCRITO' if nuevo else 'vinculado'}: {nombre} ({tel})")
    if tel in config.PILOTO_CONTACTOS:  # integrante del equipo: recibe las alertas, no se le pide embarcación
        texto = TXT_PILOTO_EQUIPO.format(nombre=nombre)
    elif nuevo:
        texto = TXT_PILOTO_NUEVO.format(nombre=nombre, producto=config.NOMBRE_PRODUCTO, caleta=caleta_nombre)
    elif bote is None:
        texto = TXT_PILOTO_PEDIR_BOTE.format(nombre=nombre)
    else:
        texto = TXT_PILOTO_HOLA.format(nombre=nombre, tel=tel) + "\n\n" + TXT_BIENVENIDA_PILOTO
    _responder(chat_id, texto, telegram.QUITAR_TECLADO)


def _guardar_embarcacion(chat_id: int, tel: str, texto: str) -> bool:
    """Piloto: si el pescador aún no tiene embarcación y el texto parece su nombre, la crea y da la
    bienvenida. False si no corresponde (el mensaje sigue por el pipeline normal)."""
    nombre = nombre_embarcacion(texto)
    if nombre is None:
        return False
    with viajes.LOCK, Session(db.engine) as s:
        p = s.exec(select(Pescador).where(Pescador.telefono_e164 == tel)).first()
        if p is None or _bote_de(s, p.id) is not None or tel in config.PILOTO_CONTACTOS:
            return False
        s.add(Embarcacion(nombre=nombre, matricula="S/M", eslora_m=0, color="desconocido", armador_id=p.id))
        s.commit()
    print(f"[TG] piloto: embarcación «{nombre}» para {tel}")
    _responder(chat_id, TXT_BOTE_ANOTADO.format(bote=nombre) + "\n\n" + TXT_BIENVENIDA_PILOTO)
    return True


def _actualizar_embarcacion_desde_mensaje(tel: str, texto: str) -> bool:
    """Actualiza el nombre solo cuando el mensaje identifica explícitamente la embarcación."""
    m = _NOMBRE_BOTE_EN_MENSAJE.search(texto)
    if not m:
        return False
    nombre = nombre_embarcacion(f"se llama {m.group(1)}")
    if nombre is None:
        return False
    with viajes.LOCK, Session(db.engine) as s:
        p = s.exec(select(Pescador).where(Pescador.telefono_e164 == tel)).first()
        if p is None or (config.MODO_PILOTO and tel in config.PILOTO_CONTACTOS):
            return False
        bote = _bote_de(s, p.id)
        if bote is None:
            bote = Embarcacion(nombre=nombre, matricula="S/M", eslora_m=0, color="desconocido", armador_id=p.id)
        elif bote.nombre == nombre:
            return False
        else:
            bote.nombre = nombre
        s.add(bote)
        s.commit()
    print(f"[TG] embarcación actualizada a «{nombre}» para {tel}")
    return True


def _vincular(chat_id: int, msg: dict) -> None:
    contacto = msg["contact"]
    if not contacto.get("user_id") or contacto.get("user_id") != (msg.get("from") or {}).get("id"):
        _responder(chat_id, TXT_CONTACTO_AJENO, telegram.TECLADO_CONTACTO)
        return
    tel = config.normalizar_telefono(contacto.get("phone_number"))
    if config.MODO_PILOTO:
        _vincular_piloto(chat_id, msg, tel)
        return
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

        voz = msg.get("voice") or msg.get("audio")
        if config.MODO_PILOTO and texto and not voz and "location" not in msg and _guardar_embarcacion(chat_id, tel, texto):
            return

        num_media, media_url, content_type = 0, None, None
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
            whatsapp.procesar_mensaje(
                tel, texto, num_media, media_url, content_type, lat, lon,
                al_obtener_texto=lambda texto_obtenido: _actualizar_embarcacion_desde_mensaje(
                    tel, texto_obtenido
                ),
            )
        finally:
            envios.CANAL_RESPUESTA.reset(marca)
    except Exception:  # noqa: BLE001
        log.exception("procesar_update falló")
        _responder(chat_id, whatsapp.TXT_ERROR)
