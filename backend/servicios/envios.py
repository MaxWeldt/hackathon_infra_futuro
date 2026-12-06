# DUEÑO: Lucas — política de envíos del núcleo (cuota del sandbox de Twilio)
"""El núcleo (viajes, scheduler, webhook) envía SIEMPRE a través de este módulo.
`notificaciones` (Max) es el transporte real (Twilio / ElevenLabs) y no se modifica.

Reglas:
- WHATSAPP_REAL=false → los WhatsApp solo se imprimen ("simulado"); no se gasta cuota.
- WHATSAPP_REAL=true  → WhatsApp SOLO a WHATSAPP_DESTINO_DEMO; a cualquier otro número se omite
  (devuelve "omitido"; quien conoce el viaje registra el evento "whatsapp_omitido").
- Canal por contacto: el destino demo recibe WhatsApp; cualquier otro contacto (familia, sindicato)
  recibe LLAMADA (agente "familia" de ElevenLabs).
- Sin nota de voz (NOTA_DE_VOZ=false): al pescador solo texto → 1 mensaje en vez de 2.
- Todo envío (real, simulado, omitido o con error) queda contado en servicios/cuota.py.

Canal (config.CANAL): los mensajes AL PESCADOR (respuestas, pedidos de check-in, recordatorios, bienvenida,
instrucciones de emergencia) salen por `mensaje()`, que elige WhatsApp o Telegram. Las llamadas no cambian.
- CANAL=telegram → sendMessage (y sendVoice si NOTA_DE_VOZ) al chat vinculado al teléfono (/start).
  Sin chat vinculado → "omitido". Sin TELEGRAM_BOT_TOKEN → "simulado" (solo imprime).
- Un mensaje que ENTRÓ por Telegram se responde por Telegram aunque CANAL=whatsapp (CANAL_RESPUESTA).
"""
import contextvars
import logging
import re
import threading
import uuid
from datetime import datetime

import httpx

from sqlmodel import Session, select

from backend import config, db, reloj
from backend.models import Evento, Pescador
from backend.servicios import cuota, externos, notificaciones, telegram

log = logging.getLogger(__name__)

ENVIADO, SIMULADO, OMITIDO, ERROR = "enviado", "simulado", "omitido", "error"
PREFIJO_SIMULADA = "simulada-"


def es_simulada(llamada_id: str | None) -> bool:
    return bool(llamada_id) and str(llamada_id).startswith(PREFIJO_SIMULADA)


def estado_llamada(llamada_id: str | None) -> str:
    return OMITIDO if not llamada_id else SIMULADO if es_simulada(llamada_id) else ENVIADO


# Lo fija el webhook de Telegram mientras procesa un update: la respuesta vuelve por donde entró.
CANAL_RESPUESTA: contextvars.ContextVar[str | None] = contextvars.ContextVar("canal_respuesta", default=None)


def canal_activo() -> str:
    return CANAL_RESPUESTA.get() or config.CANAL


def chat_telegram(tel: str, s: Session | None = None) -> int | None:
    """chat_id de Telegram vinculado al teléfono (None si no hizo /start)."""
    tel = config.normalizar_telefono(tel)
    if not tel:
        return None
    q = select(Pescador.telegram_chat_id).where(Pescador.telefono_e164 == tel, Pescador.telegram_chat_id.is_not(None))
    if s is not None:
        return s.exec(q).first()
    with Session(db.engine) as s2:
        return s2.exec(q).first()


def es_destino_demo(tel: str) -> bool:
    return bool(config.WHATSAPP_DESTINO_DEMO) and config.normalizar_telefono(tel) == config.WHATSAPP_DESTINO_DEMO


def canal(tel: str, s: Session | None = None) -> str:
    """Canal para avisar a un teléfono: mensaje si se puede ('whatsapp' al celular del sandbox,
    'telegram' a un chat vinculado), si no 'llamada'."""
    if canal_activo() == "telegram":
        return "telegram" if chat_telegram(tel, s) else "llamada"
    return "whatsapp" if es_destino_demo(tel) else "llamada"


def mensaje(to: str, texto: str, audio_url: str | None = None, s: Session | None = None) -> str:
    """Mensaje al pescador por el canal activo. Devuelve enviado | simulado | omitido. Lanza si el envío falla."""
    if canal_activo() == "telegram":
        return telegram_msg(to, texto, audio_url, s)
    return whatsapp(to, texto, audio_url)


def telegram_msg(to: str, texto: str, audio_url: str | None = None, s: Session | None = None) -> str:
    to = config.normalizar_telefono(to)
    if not config.NOTA_DE_VOZ:
        audio_url = None
    n = (1 if (texto or "").strip() else 0) + (1 if audio_url else 0)
    chat = chat_telegram(to, s)
    if chat is None:
        print(f"[TG omitido] -> {to} (sin chat vinculado: falta /start en el bot): {texto}")
        cuota.registrar("telegram", OMITIDO, to, texto, n)
        return OMITIDO
    if not config.TELEGRAM_BOT_TOKEN:
        print(f"[TG simulado] -> {to} (chat {chat}): {texto}" + (f" (voz={audio_url})" if audio_url else ""))
        cuota.registrar("telegram", SIMULADO, to, texto, n)
        return SIMULADO
    try:
        if (texto or "").strip():
            externos.llamar(externos.TELEGRAM, "sendMessage", telegram.enviar_texto, chat, texto)
        if audio_url:
            externos.llamar(externos.TELEGRAM, "sendVoice", telegram.enviar_voz, chat, audio_url)
    except Exception:
        cuota.registrar("telegram", ERROR, to, texto, n)
        raise
    cuota.registrar("telegram", ENVIADO, to, texto, n)
    return ENVIADO


def whatsapp(to: str, texto: str, audio_url: str | None = None) -> str:
    """Envía (o simula u omite) un WhatsApp. Devuelve enviado | simulado | omitido. Lanza si Twilio falla."""
    to = config.normalizar_telefono(to)
    if not config.NOTA_DE_VOZ:
        audio_url = None  # nota de voz aún no integrada: solo texto (ahorra 1 mensaje por respuesta)
    n = (1 if (texto or "").strip() else 0) + (1 if audio_url else 0)
    if not config.WHATSAPP_REAL:
        print(f"[WA simulado] -> {to}: {texto}" + (f" (audio={audio_url})" if audio_url else ""))
        cuota.registrar("whatsapp", SIMULADO, to, texto, n)
        return SIMULADO
    if not es_destino_demo(to):
        print(f"[WA omitido] -> {to} (no es WHATSAPP_DESTINO_DEMO): {texto}")
        cuota.registrar("whatsapp", OMITIDO, to, texto, n)
        return OMITIDO
    try:
        externos.llamar(externos.TWILIO, "enviar_whatsapp", notificaciones.enviar_whatsapp, to, texto, audio_url)
    except Exception:
        cuota.registrar("whatsapp", ERROR, to, texto, n)
        raise
    cuota.registrar("whatsapp", ENVIADO, to, texto, n)
    return ENVIADO


def es_pescador(tel: str) -> bool:
    with Session(db.engine) as s:
        return s.exec(select(Pescador.id).where(Pescador.telefono_e164 == tel)).first() is not None


def permiso_piloto(to: str, modo: str) -> tuple[bool, str]:
    """MODO_PILOTO: solo PILOTO_CONTACTOS (y en la lista blanca), el propio pescador o, con opt-in,
    pescadores cercanos también incluidos en la lista blanca."""
    if modo == "asistencia":
        if not config.PILOTO_LLAMAR_EMBARCACIONES_CERCANAS:
            return False, "PILOTO_LLAMAR_EMBARCACIONES_CERCANAS=false"
        if to in config.NUMEROS_PERMITIDOS or to in config.TELEFONOS_PERMITIDOS:
            return True, ""
        return False, "la embarcación cercana no está en TELEFONOS_PERMITIDOS"
    if to in config.PILOTO_CONTACTOS:
        if to in config.NUMEROS_PERMITIDOS or to in config.TELEFONOS_PERMITIDOS:
            return True, ""
        return False, "está en PILOTO_CONTACTOS pero no en TELEFONOS_PERMITIDOS"
    if modo == "pescador" and es_pescador(to):
        if config.PILOTO_LLAMAR_PESCADOR:
            return True, ""
        return False, "PILOTO_LLAMAR_PESCADOR=false"
    return False, "no está en PILOTO_CONTACTOS (piloto: nunca se llama a otros números)"


# ---- variables dinámicas de los agentes de ElevenLabs ----------------------------------------------------
# Si falta UNA variable que el agente usa (prompt, primer mensaje o la tool compartida resultado_llamada),
# ElevenLabs corta la llamada apenas contestan (1008 "Missing required dynamic variables"). Las que sobran no
# rompen nada. Por eso TODA llamada, a cualquier agente, lleva el SUPERCONJUNTO con valores por defecto.
# servicios/agentes.py compara con lo que exige HOY cada agente (al iniciar y en el preflight).
SUPERCONJUNTO = ("producto", "caleta", "nombre", "embarcacion", "viaje_id", "modo", "motivo", "hora", "contacto",
                 "relacion", "sar_url", "pescador_alerta", "embarcacion_alerta", "distancia_mn", "zona")
MOTIVOS = ("silencio", "emergencia")  # silencio = check-in perdido o ETA vencida
_PREFIJO_CALETA = re.compile(r"^\s*caleta\s+", re.I)


def nombre_caleta(nombre: str) -> str:
    """'Caleta Tongoy' → 'Tongoy' (los agentes ya dicen "la caleta {{caleta}}")."""
    return _PREFIJO_CALETA.sub("", nombre or "").strip()


def completar_variables(modo: str, variables: dict | None) -> dict:
    """El SUPERCONJUNTO completo para cualquier agente (+ las extra que vengan). "modo" siempre = el agente;
    "caleta" sin la palabra "Caleta"; "motivo" por defecto "silencio"."""
    v = {k: x for k, x in (variables or {}).items() if x is not None and str(x).strip() != ""}
    viaje_id = v.get("viaje_id", 0)
    defectos = {
        "producto": config.NOMBRE_PRODUCTO, "viaje_id": viaje_id, "nombre": "el pescador",
        "embarcacion": "su embarcación", "caleta": config.CALETA_PRINCIPAL, "hora": "hace un rato", "motivo": "silencio",
        "contacto": "familiar", "relacion": "contacto de emergencia",
        "sar_url": f"{config.PUBLIC_BASE_URL.rstrip('/')}/sar/{viaje_id}",
        "pescador_alerta": "el pescador en alerta", "embarcacion_alerta": "la embarcación en alerta",
        "distancia_mn": "desconocida", "zona": "sin dato",
    }
    for k in SUPERCONJUNTO:
        if k != "modo":
            v.setdefault(k, defectos[k])
    v["modo"] = modo
    if "caleta" in v:
        v["caleta"] = nombre_caleta(str(v["caleta"])) or nombre_caleta(config.CALETA_PRINCIPAL)
    return v


def llamar(to: str, modo: str, variables: dict) -> str | None:
    """Llamada saliente (agente de ElevenLabs). Lanza si la llamada real falla.

    - MODO_PILOTO → primero permiso_piloto(); si no hay permiso, no llama (ni simulada) y devuelve None.
    - LLAMADAS_REALES=false → solo imprime; devuelve un id "simulada-…" (la máquina de estados
      asume "no contestó" cuando vence ESPERA_RESULTADO_LLAMADA_MIN).
    - LLAMADAS_REALES=true y número fuera de TELEFONOS_PERMITIDOS → no llama; devuelve None.
    Las variables se completan siempre (completar_variables): ninguna llamada sale sin "modo", "sar_url", etc.
    """
    to = config.normalizar_telefono(to)
    variables = completar_variables(modo, variables)
    if config.MODO_PILOTO:
        permitido, motivo = permiso_piloto(to, modo)
        if not permitido:
            print(f"[LLAMADA omitida] {modo} -> {to}: {motivo}")
            cuota.registrar("llamada", OMITIDO, to, f"{modo} piloto: {motivo}")
            return None
        if config.LLAMADAS_REALES and to not in config.TELEFONOS_PERMITIDOS:
            # el pescador del piloto (se inscribió por Telegram): el transporte de Max exige la lista blanca
            config.TELEFONOS_PERMITIDOS.append(to)
            config.NUMEROS_PERMITIDOS.add(to)
    if not config.LLAMADAS_REALES:
        llamada_id = f"{PREFIJO_SIMULADA}{uuid.uuid4().hex[:8]}"
        print(f"[LLAMADA simulada] {modo} -> {to} {variables}")
        cuota.registrar("llamada", SIMULADO, to, f"{modo} {llamada_id}")
        return llamada_id
    if to not in config.NUMEROS_PERMITIDOS and to not in config.TELEFONOS_PERMITIDOS:
        print(f"[LLAMADA omitida] {modo} -> {to}: no está en TELEFONOS_PERMITIDOS")
        cuota.registrar("llamada", OMITIDO, to, modo)
        return None
    try:
        llamada_id = externos.llamar(externos.ELEVENLABS, f"llamar_{modo}", notificaciones.llamar, to, modo, variables)
    except Exception:
        cuota.registrar("llamada", ERROR, to, modo)
        raise
    cuota.registrar("llamada", ENVIADO, to, f"{modo} {llamada_id}")
    return llamada_id


def avisar_contactos(viaje_id: int, texto: str, llamar_tambien: bool = False, solo_whatsapp: bool = False) -> list[dict]:
    """Avisa a los contactos del viaje (incluye al sindicato si está configurado).

    - Destino demo (WhatsApp) o chat vinculado (Telegram) → mensaje (y además llamada si llamar_tambien).
    - Otros contactos → LLAMADA "familia" (salvo solo_whatsapp=True: avisos informativos, como el plan
      de zarpe, que no justifican llamar → se omiten).
    Un contacto que falla no detiene a los demás. Devuelve [{telefono, relacion, canal, estado}]; los que
    fallaron traen además {servicio, operacion, error} (el llamador registra el evento "error_externo").
    """
    from backend.servicios import viajes  # import tardío: viajes también importa este módulo

    resultados = []
    variables = None
    for c in viajes.obtener_contactos(viaje_id):
        tel, r = c["telefono"], {"telefono": c["telefono"], "relacion": c["relacion"]}
        try:
            via = canal(tel)
            if via != "llamada":  # celular del sandbox (WhatsApp) o chat vinculado (Telegram)
                r.update(canal=via, estado=mensaje(tel, texto))
                if llamar_tambien:
                    variables = variables or viajes.variables_llamada_familia(viaje_id, texto)
                    r["llamada_id"] = llamar_viaje(viaje_id, tel, "familia",
                                                   {**variables, "contacto": c["nombre"], "relacion": c["relacion"]},
                                                   "avisar_contactos")
            elif solo_whatsapp:  # aviso informativo: solo por mensaje, nunca llamada
                r.update(canal=canal_activo(), estado=OMITIDO)
                print(f"[aviso omitido] {tel} ({c['relacion']}): aviso informativo, no amerita llamada")
            else:
                variables = variables or viajes.variables_llamada_familia(viaje_id, texto)
                llamada_id = llamar_viaje(viaje_id, tel, "familia",
                                          {**variables, "contacto": c["nombre"], "relacion": c["relacion"]},
                                          "avisar_contactos")
                r.update(canal="llamada", estado=estado_llamada(llamada_id), llamada_id=llamada_id)
        except Exception as e:  # noqa: BLE001
            log.warning("aviso a %s falló: %r", tel, e)
            r.update(estado=ERROR, **externos.detalle_de(e, "envios", "avisar_contactos"))
        resultados.append(r)
    return resultados


# ---- seguimiento y reintento de llamadas reales -----------------------------------------------------------
# Una llamada que falla al iniciar, o que termina en menos de DURACION_MINIMA_S sin resultado_llamada (cortada,
# no contestada, agente mal configurado), se reintenta UNA vez a los REINTENTO_S segundos reales.
# Todo queda como evento: "llamada_terminada" (estado, duración y motivo según ElevenLabs) y "llamada_reintento".
REINTENTO_S = 60
DURACION_MINIMA_S = 10
SONDEO_S = 15  # si a los 60 s la llamada sigue en curso, se vuelve a mirar cada 15 s
MAX_SONDEOS = 40  # ~10 min
EN_CURSO = ("initiated", "in-progress", "processing")
# Una llamada no contestada / ocupada queda en "initiated" para siempre: el call_result dice que terminó.
CALL_RESULT_FINAL = ("no_answer", "busy", "failed", "canceled", "cancelled", "voicemail")
ERROR_CONFIGURACION = "agent_configuration_error"  # falta una variable, tool mal hecha...: reintentar no sirve
CONVERSACION_URL = "https://api.elevenlabs.io/v1/convai/conversations/{}"


def programar(segundos: float, fn) -> None:
    """Corre fn en un hilo a los `segundos` reales (los tests lo reemplazan)."""
    def seguro():
        try:
            fn()
        except Exception:  # noqa: BLE001
            log.exception("seguimiento de llamada falló")

    t = threading.Timer(segundos, seguro)
    t.daemon = True
    t.start()


def conversacion(conversation_id: str) -> dict:
    """Estado de una conversación en ElevenLabs (solo lectura)."""
    r = httpx.get(CONVERSACION_URL.format(conversation_id), headers={"xi-api-key": config.ELEVENLABS_API_KEY},
                  timeout=10)
    r.raise_for_status()
    c = r.json()
    m = c.get("metadata") or {}
    return {"estado": c.get("status"), "duracion_s": m.get("call_duration_secs"),
            "motivo": m.get("termination_reason"), "error": m.get("error"),
            "call_result": (m.get("phone_call") or {}).get("call_result")}


def llamar_viaje(viaje_id: int, to: str, modo: str, variables: dict, accion: str = "llamada",
                 intento: int = 1) -> str | None:
    """llamar() con seguimiento: si falla al iniciar (intento 1) se programa el reintento y se relanza el error
    (con extra "reintento_en_s"); si es una llamada real, se revisa en ElevenLabs a los REINTENTO_S segundos."""
    to = config.normalizar_telefono(to)
    try:
        llamada_id = llamar(to, modo, variables)
    except Exception as e:
        if intento == 1:
            motivo = f"falló al iniciar: {externos.detalle_de(e).get('error')}"
            programar(REINTENTO_S, lambda: _reintentar(viaje_id, to, modo, variables, accion, motivo))
            if isinstance(e, externos.ErrorExterno):
                e.extra["reintento_en_s"] = REINTENTO_S
        raise
    if llamada_id and not es_simulada(llamada_id):
        desde = reloj.ahora()
        programar(REINTENTO_S, lambda: _revisar(viaje_id, to, modo, variables, accion, llamada_id, desde, intento, 0))
    return llamada_id


def _hubo_resultado(viaje_id: int, modo: str, desde: datetime) -> bool:
    with Session(db.engine) as s:
        eventos = s.exec(select(Evento).where(Evento.viaje_id == viaje_id, Evento.tipo == "resultado_llamada")).all()
    return any(reloj.aware(e.ts) >= desde and (e.detalle_json or {}).get("modo", "pescador") == modo for e in eventos)


def _revisar(viaje_id, to, modo, variables, accion, llamada_id, desde, intento, sondeos) -> None:
    from backend.servicios import viajes

    try:
        info = externos.llamar(externos.ELEVENLABS, "conversacion", conversacion, llamada_id)
    except Exception as e:  # noqa: BLE001
        externos.registrar(e, viaje_id, accion=f"{accion}_seguimiento", llamada_id=llamada_id)
        return
    terminada = info["estado"] not in EN_CURSO or info.get("call_result") in CALL_RESULT_FINAL
    if not terminada and sondeos < MAX_SONDEOS:
        programar(SONDEO_S, lambda: _revisar(viaje_id, to, modo, variables, accion, llamada_id, desde, intento,
                                             sondeos + 1))
        return
    duracion = info.get("duracion_s") or 0
    corta = duracion < DURACION_MINIMA_S and not _hubo_resultado(viaje_id, modo, desde)
    error = info.get("error") if isinstance(info.get("error"), dict) else {}
    de_configuracion = error.get("error_type") == ERROR_CONFIGURACION
    with viajes.LOCK, viajes.sesion() as s:
        viajes._evento(s, viaje_id, "llamada_terminada", llamada_id=llamada_id, modo=modo, telefono=to,
                       intento=intento, corta_sin_resultado=corta, error_de_configuracion=de_configuracion,
                       reintento=bool(corta and intento == 1 and not de_configuracion), **info)
        if info["estado"] == "failed" or info.get("error"):
            externos.registrar({"servicio": externos.ELEVENLABS, "operacion": f"llamada_{modo}",
                                "error": info.get("motivo") or info["estado"], "respuesta": info.get("error")},
                               viaje_id, s=s, accion=accion, llamada_id=llamada_id, telefono=to)
        s.commit()
    if de_configuracion:  # el agente está mal configurado: otra llamada cortaría igual (y molestaría de nuevo)
        print(f"[LLAMADA] {modo} -> {to}: error de configuración del agente, NO se reintenta ({info.get('motivo')})")
        return
    if corta and intento == 1:
        _reintentar(viaje_id, to, modo, variables, accion,
                    f"terminó en {duracion} s sin resultado ({info.get('motivo') or info['estado']})")


def _reintentar(viaje_id, to, modo, variables, accion, motivo) -> None:
    """Segundo y último intento, solo si el viaje sigue en alerta (si ya se resolvió, no se molesta a nadie)."""
    from backend.models import Estado, Viaje
    from backend.servicios import viajes

    with viajes.LOCK, viajes.sesion() as s:
        v = s.get(Viaje, viaje_id)
        estado = viajes._estado(v) if v else None
        base = dict(intento=2, telefono=to, modo=modo, accion=accion, motivo=motivo)
        if estado not in viajes.ESTADOS_RESOLUBLES:
            viajes._evento(s, viaje_id, "llamada_reintento", **base, estado="cancelado",
                           razon=f"el viaje ya está {estado.value if estado else 'borrado'}")
            s.commit()
            return
        try:
            llamada_id = llamar_viaje(viaje_id, to, modo, variables, accion, intento=2)
            resultado = estado_llamada(llamada_id)
        except Exception as e:  # noqa: BLE001
            externos.registrar(e, viaje_id, s=s, accion=f"{accion}_reintento", telefono=to)
            llamada_id, resultado = None, ERROR
        if modo == "pescador" and llamada_id and estado == Estado.LLAMANDO:
            v.llamada_id = llamada_id
            s.add(v)
        viajes._evento(s, viaje_id, "llamada_reintento", **base, llamada_id=llamada_id, estado=resultado)
        s.commit()
    print(f"[LLAMADA reintento] {modo} -> {to} viaje {viaje_id}: {resultado} ({motivo})")
