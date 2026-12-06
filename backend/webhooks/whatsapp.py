# DUEÑO: Lucas — webhook de WhatsApp (Twilio) + enrutamiento (PLAN.md T-L5)
"""Responde a Twilio al instante (TwiML vacío) y procesa en background:

audio → transcripcion.transcribir (Groq Whisper) → parser_llm.parsear → según la intención:
- emergencia → viajes.marcar_emergencia (si no hay viaje abierto, se crea uno para poder alertar)
- regreso    → viajes.registrar_regreso
- zarpe      → si faltan datos: borrador por teléfono + mensajes.pedir_dato_faltante
               completo: crear_viaje → riesgo.evaluar → zarpe_confirmado → sintetizar → enviar_whatsapp
               → avisar_contactos(plan)
- checkin / otro con viaje abierto → viajes.registrar_checkin (cualquier mensaje cuenta, context.md 6.2)

Idempotencia: Twilio reintenta si no respondemos a tiempo; cada MessageSid se procesa una sola vez.
Bloqueo por teléfono: los mensajes de un mismo número se procesan de a uno (dos "salgo..." seguidos
no crean dos viajes). El webhook SIEMPRE responde 200 con TwiML, pase lo que pase.
Servicios externos (Twilio, ElevenLabs, Open-Meteo, Velum) vía servicios/externos.py: timeout + "error_externo".
"""
import logging
import threading
import time
from collections import OrderedDict
from datetime import timedelta
from typing import Callable

from fastapi import APIRouter, BackgroundTasks, Request
from fastapi.responses import Response
from sqlmodel import Session, select

from backend import config, db, reloj
from backend.models import ESTADOS_ACTIVOS, Caleta, Embarcacion, Estado, Pescador, Viaje
from backend.servicios import envios, externos, mensajes, parser_llm, stt_tts, transcripcion, viajes

router = APIRouter(prefix="/webhooks")
log = logging.getLogger(__name__)

TWIML_VACIO = "<Response></Response>"

# Textos propios del enrutamiento (Benja puede moverlos a mensajes.py)
TXT_AYUDA = "Para registrar su salida, cuénteme a dónde va, cuántos van y a qué hora vuelve."
TXT_ANOTADO = "Anotado. Gracias por avisar."
TXT_SIN_VIAJE_REGRESO = "No tengo un viaje abierto a su nombre. ¡Que esté bien!"
TXT_YA_EN_MAR = "Ya tiene un viaje abierto. Cuando vuelva a tierra, avíseme con un 'llegué'."
TXT_NO_ENTENDI_AUDIO = "No le entendí el audio, ¿me lo puede escribir?"
TXT_ERROR = "Tuve un problema procesando su mensaje. ¿Me lo puede repetir?"
TXT_CONFIRMAR = ("Recibimos su mensaje y la caleta está atenta. ¿Están bien? Responda OK o mande su ubicación; "
                 "si necesitan ayuda, escriba AUXILIO.")
TXT_NO_REGISTRADO = "Su número no está registrado en {producto}. Pida que lo inscriban en la caleta."

# ------------------------------------------------------------------ idempotencia y borradores
_LOCK = threading.Lock()
_SIDS: "OrderedDict[str, float]" = OrderedDict()
_MAX_SIDS = 2000
BORRADORES: dict[str, dict] = {}  # teléfono → parseo parcial de un zarpe
_LOCKS_TEL: dict[str, threading.Lock] = {}  # teléfono → lock (mensajes del mismo número, de a uno)
BORRADOR_TTL_S = 15 * 60  # segundos reales


def _primera_vez(sid: str) -> bool:
    if not sid:
        return True
    with _LOCK:
        if sid in _SIDS:
            return False
        _SIDS[sid] = time.time()
        while len(_SIDS) > _MAX_SIDS:
            _SIDS.popitem(last=False)
        return True


def _lock_de(tel: str) -> threading.Lock:
    with _LOCK:
        return _LOCKS_TEL.setdefault(tel, threading.Lock())


def _borrador(tel: str) -> dict | None:
    b = BORRADORES.get(tel)
    if b and time.time() - b["_t"] > BORRADOR_TTL_S:
        BORRADORES.pop(tel, None)
        return None
    return b


# ------------------------------------------------------------------ webhook
def _num(valor, tipo, defecto=None):
    try:
        return tipo(valor) if valor not in (None, "") else defecto
    except (TypeError, ValueError):
        return defecto


@router.post("/whatsapp")
async def whatsapp(request: Request, background: BackgroundTasks):
    """Nunca responde 500 ni 422: un formulario raro o un error interno igual devuelven TwiML vacío
    (si no, Twilio reintenta y el pescador no recibe nada)."""
    try:
        f = await request.form()
        From, Body, sid = str(f.get("From") or ""), str(f.get("Body") or ""), str(f.get("MessageSid") or "")
        num_media = _num(f.get("NumMedia"), int, 0)
        media_url, content_type = f.get("MediaUrl0"), f.get("MediaContentType0")
        lat, lon = _num(f.get("Latitude"), float), _num(f.get("Longitude"), float)
        print(f"[WA] de={From} body={Body!r} media={num_media} {media_url} {content_type} pos=({lat},{lon}) sid={sid}")
        if not From:
            print("[WA] mensaje sin remitente: ignorado")
        elif _primera_vez(sid):
            background.add_task(procesar_mensaje, From, Body, num_media, media_url, content_type, lat, lon)
        else:
            print(f"[WA] {sid} duplicado: ignorado")
    except Exception:  # noqa: BLE001
        log.exception("webhook de WhatsApp falló (se responde 200 igual)")
    return Response(content=TWIML_VACIO, media_type="application/xml; charset=utf-8")


# ------------------------------------------------------------------ procesamiento
def _enviar(tel: str, texto: str, audio_url: str | None = None, viaje_id: int | None = None) -> None:
    """Respuesta al pescador por el canal activo (envios.mensaje: WhatsApp o Telegram).
    Si se omite y hay viaje, queda el evento '<canal>_omitido'."""
    try:
        estado = envios.mensaje(tel, texto, audio_url)
    except Exception as e:  # noqa: BLE001
        externos.registrar(e, viaje_id, servicio=envios.canal_activo(), operacion="respuesta", accion="respuesta")
        return
    if estado == envios.OMITIDO and viaje_id:
        with viajes.LOCK, viajes.sesion() as s:
            viajes._evento(s, viaje_id, f"{envios.canal_activo()}_omitido", to=tel, accion="respuesta", texto=texto)
            s.commit()


def _pescador_por_telefono(s: Session, tel: str) -> Pescador | None:
    p = s.exec(select(Pescador).where(Pescador.telefono_e164 == tel)).first()
    if p is not None or not config.DEMO_MODE:
        return p
    # DEMO_MODE: un número desconocido se registra solo en la caleta principal (para probar con cualquier celular)
    caleta = caleta_principal(s)
    if caleta is None:
        return None
    p = Pescador(nombre=f"Pescador {tel[-4:]}", telefono_e164=tel, caleta_id=caleta.id, contactos_emergencia=[])
    s.add(p)
    s.commit()
    s.refresh(p)
    print(f"[WA] DEMO_MODE: pescador nuevo registrado {tel}")
    return p


def caleta_principal(s: Session) -> Caleta | None:
    """config.CALETA_PRINCIPAL (Tongoy); si no existe en la DB, la primera."""
    return (s.exec(select(Caleta).where(Caleta.nombre == config.CALETA_PRINCIPAL)).first()
            or s.exec(select(Caleta).order_by(Caleta.id)).first())


def _viaje_activo(s: Session, pescador_id: int) -> Viaje | None:
    return s.exec(
        select(Viaje)
        .where(Viaje.pescador_id == pescador_id, Viaje.estado.in_(ESTADOS_ACTIVOS))
        .order_by(Viaje.salida_ts.desc())
    ).first()


def _embarcacion_de(s: Session, p: Pescador) -> Embarcacion:
    e = s.exec(select(Embarcacion).where(Embarcacion.armador_id == p.id)).first()
    if e is None:
        e = Embarcacion(nombre=f"Bote de {p.nombre}", matricula="S/M", eslora_m=0, color="desconocido", armador_id=p.id)
        s.add(e)
        s.commit()
        s.refresh(e)
    return e


def _caleta_dict(s: Session, caleta_id: int | None) -> dict:
    c = s.get(Caleta, caleta_id) if caleta_id else None
    return {"id": c.id, "nombre": c.nombre, "lat": c.lat, "lon": c.lon} if c else {}


def _texto_de(body: str, num_media: int, media_url: str | None, content_type: str | None,
              viaje_id: int | None = None) -> str | None:
    """Texto del mensaje; si trae audio, lo transcribe con Groq Whisper (siempre, demo y piloto).
    None si el audio no se pudo transcribir (falla o transcripción vacía) y no hay texto escrito."""
    texto = (body or "").strip()
    if num_media and media_url and (content_type or "").startswith("audio"):
        try:
            transcrito = externos.llamar(externos.STT_TTS, "transcribir", transcripcion.transcribir,
                                         media_url, content_type)
            print(f"[WA] transcripción: {transcrito!r}")
        except Exception as e:  # noqa: BLE001
            externos.registrar(e, viaje_id, servicio=externos.STT_TTS, operacion="transcribir")
            return texto or None
        if not (transcrito or "").strip():
            print("[WA] transcripción vacía")
            return texto or None
        texto = f"{texto} {transcrito.strip()}".strip()
    return texto


def procesar_mensaje(
    from_: str,
    body: str,
    num_media: int = 0,
    media_url: str | None = None,
    content_type: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
    al_obtener_texto: Callable[[str], bool] | None = None,
) -> None:
    tel = config.normalizar_telefono(from_)
    try:
        with _lock_de(tel):  # dos mensajes seguidos del mismo número: el segundo espera al primero
            _procesar(tel, body, num_media, media_url, content_type, lat, lon, al_obtener_texto)
    except Exception:  # noqa: BLE001
        log.exception("procesar_mensaje falló")
        print(f"[WA] error procesando mensaje de {tel}")
        _enviar(tel, TXT_ERROR)


def _procesar(
    tel, body, num_media, media_url, content_type, lat, lon,
    al_obtener_texto: Callable[[str], bool] | None = None,
) -> None:
    with Session(db.engine, expire_on_commit=False) as s:
        p = _pescador_por_telefono(s, tel)
        if p is None:
            _enviar(tel, TXT_NO_REGISTRADO.format(producto=config.NOMBRE_PRODUCTO))
            return
        activo = _viaje_activo(s, p.id)
        caleta = _caleta_dict(s, p.caleta_id)  # caleta del pescador (origen por defecto)
        pescador_id, activo_id = p.id, (activo.id if activo else None)

    texto = _texto_de(body, num_media, media_url, content_type, activo_id)
    if texto is None:
        _enviar(tel, TXT_NO_ENTENDI_AUDIO)
        return
    if al_obtener_texto is not None:
        al_obtener_texto(texto)

    # Solo ubicación (sin texto): check-in con posición
    if not texto and lat is not None and lon is not None:
        if activo_id:
            r = viajes.mensaje_del_pescador(activo_id, "(ubicación)", lat, lon, confirma=True)
            if r != "resuelta":  # resuelta: resolver_alerta ya le avisó "Recibido, quedamos tranquilos"
                _enviar(tel, TXT_ANOTADO, viaje_id=activo_id)
        else:
            _enviar(tel, TXT_AYUDA)
        return

    borrador = _borrador(tel)
    # Si hay un zarpe a medio completar, las respuestas se miden desde la caleta de origen ya detectada
    base = borrador["_caleta"] if borrador and borrador.get("_caleta") else caleta
    parseo = parser_llm.parsear(texto, base)
    print(f"[WA] parseo ({parseo['fuente']}): {parseo}")
    intencion = parseo["intencion"]

    # 1) Emergencia: siempre primero
    if parseo["es_emergencia"]:
        BORRADORES.pop(tel, None)
        if activo_id is None:  # sin viaje abierto igual hay que poder alertar y calcular deriva
            activo_id = _crear_viaje(tel, pescador_id, caleta, parseo, emergencia=True).id
        viajes.marcar_emergencia(activo_id, detalle=texto, lat=lat, lon=lon)
        return

    # 2) Regreso
    if intencion == "regreso":
        BORRADORES.pop(tel, None)
        if activo_id:
            viajes.registrar_regreso(activo_id)  # la bienvenida la envía la máquina de estados
        else:
            _enviar(tel, TXT_SIN_VIAJE_REGRESO)
        return

    # 3) Viaje abierto: cualquier otro mensaje es check-in. Con alerta, una confirmación ("ok", "todo bien",
    #    intención checkin o ubicación) la resuelve; si no confirma, se le pide que confirme.
    if activo_id:
        confirma = intencion == "checkin" or parser_llm.es_confirmacion(texto) or (lat is not None and lon is not None)
        r = viajes.mensaje_del_pescador(activo_id, texto, lat, lon, confirma=confirma)
        if r == "pide_confirmacion":
            _enviar(tel, TXT_CONFIRMAR, viaje_id=activo_id)
        elif r == "anotado":
            _enviar(tel, TXT_YA_EN_MAR if intencion == "zarpe" else TXT_ANOTADO, viaje_id=activo_id)
        return

    # 4) Zarpe (o respuesta a un dato faltante de un borrador)
    if intencion == "zarpe" or borrador:
        if borrador:
            for k, val in parseo.items():
                if val not in (None, [], "") and k not in ("intencion", "faltantes", "fuente"):
                    borrador[k] = val
            parseo = {**borrador, "faltantes": _faltantes(borrador)}
        if parseo["faltantes"]:
            with Session(db.engine) as s:
                origen = _caleta_dict(s, parseo.get("caleta_origen_id")) or caleta
            BORRADORES[tel] = {**parseo, "_t": time.time(), "_caleta": origen}
            _enviar(tel, mensajes.pedir_dato_faltante(parseo["faltantes"][0]))
            return
        BORRADORES.pop(tel, None)
        _zarpe(tel, pescador_id, caleta, parseo)
        return

    _enviar(tel, TXT_AYUDA)


def _faltantes(d: dict) -> list[str]:
    f = []
    if not d.get("eta_local"):
        f.append(parser_llm.FALTA_ETA)
    if d.get("zona_lat") is None or d.get("zona_lon") is None:
        f.append(parser_llm.FALTA_ZONA)
    if not d.get("tripulantes"):
        f.append(parser_llm.FALTA_TRIPULANTES)
    return f


def _crear_viaje(tel: str, pescador_id: int, caleta: dict, parseo: dict, emergencia: bool = False,
                 semaforo: dict | None = None) -> Viaje:
    with Session(db.engine, expire_on_commit=False) as s:
        p = s.get(Pescador, pescador_id)
        emb_id = _embarcacion_de(s, p).id
    ahora = reloj.ahora()
    eta = parser_llm.eta_a_datetime(parseo["eta_local"]) if parseo.get("eta_local") else ahora + timedelta(hours=8)
    if parseo.get("caleta_origen_id"):
        with Session(db.engine) as s:
            caleta = _caleta_dict(s, parseo["caleta_origen_id"]) or caleta
    lat = parseo.get("zona_lat") if parseo.get("zona_lat") is not None else caleta.get("lat")
    lon = parseo.get("zona_lon") if parseo.get("zona_lon") is not None else caleta.get("lon")
    zona = parseo.get("zona_desc") or ("(emergencia sin zona declarada)" if emergencia else "sin zona declarada")
    return viajes.crear_viaje(
        pescador_id=pescador_id,
        embarcacion_id=emb_id,
        tripulantes=parseo.get("tripulantes") or 1,
        zona_desc=zona,
        zona_lat=lat,
        zona_lon=lon,
        eta_ts=eta,
        semaforo=(semaforo or {}).get("semaforo"),
        semaforo_razon=(semaforo or {}).get("razon"),
        caleta_id=caleta.get("id"),
    )


def _zarpe(tel: str, pescador_id: int, caleta: dict, parseo: dict) -> None:
    ahora = reloj.ahora()
    eta = parser_llm.eta_a_datetime(parseo["eta_local"])
    r, error_riesgo = externos.evaluar_riesgo(parseo["zona_lat"], parseo["zona_lon"], ahora, eta)  # ≤ 5 s
    v = _crear_viaje(tel, pescador_id, caleta, parseo, semaforo=r)
    if error_riesgo:
        externos.registrar(error_riesgo, v.id)
    with Session(db.engine) as s:
        texto = mensajes.zarpe_confirmado(v, r, *viajes.nombres_de(s, v))  # semáforo + datos reales del viaje
    audio_url = None
    if config.NOTA_DE_VOZ:  # mientras no esté integrada: solo texto (1 mensaje en vez de 2)
        try:
            audio_url = externos.llamar(externos.STT_TTS, "sintetizar", stt_tts.sintetizar, texto)
        except Exception as e:  # noqa: BLE001
            externos.registrar(e, v.id, servicio=externos.STT_TTS, operacion="sintetizar")
    _enviar(tel, texto, audio_url, viaje_id=v.id)
    with Session(db.engine) as s:
        p = s.get(Pescador, pescador_id)
        nombre = p.nombre if p else tel
    plan = (
        f"{config.NOMBRE_PRODUCTO}: {nombre} zarpó desde {parseo.get('caleta_origen') or caleta.get('nombre', 'la caleta')} con "
        f"{v.tripulantes} a bordo hacia {v.zona_desc}. Regreso estimado: {parseo['eta_local']}. "
        f"Le avisaremos si no responde."
    )
    try:  # aviso informativo: solo WhatsApp (al destino demo); no amerita llamar a la familia
        for res in envios.avisar_contactos(v.id, plan, solo_whatsapp=True):
            if res.get("estado") == envios.ERROR:
                externos.registrar({k: res.get(k) for k in ("servicio", "operacion", "error")}, v.id,
                                   accion="aviso_plan", telefono=res.get("telefono"))
    except Exception as e:  # noqa: BLE001
        externos.registrar(e, v.id, servicio="envios", operacion="aviso_plan")
    print(f"[WA] zarpe registrado: viaje {v.id} semáforo={r.get('semaforo')}")
