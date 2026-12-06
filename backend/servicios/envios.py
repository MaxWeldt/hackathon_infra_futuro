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
import uuid

from sqlmodel import Session, select

from backend import config, db
from backend.models import Pescador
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
    """MODO_PILOTO: solo PILOTO_CONTACTOS (y en la lista blanca) o el propio pescador (agente "pescador",
    si PILOTO_LLAMAR_PESCADOR). Cualquier otro número: NUNCA."""
    if to in config.PILOTO_CONTACTOS:
        if to in config.NUMEROS_PERMITIDOS or to in config.TELEFONOS_PERMITIDOS:
            return True, ""
        return False, "está en PILOTO_CONTACTOS pero no en TELEFONOS_PERMITIDOS"
    if modo == "pescador" and es_pescador(to):
        if config.PILOTO_LLAMAR_PESCADOR:
            return True, ""
        return False, "PILOTO_LLAMAR_PESCADOR=false"
    return False, "no está en PILOTO_CONTACTOS (piloto: nunca se llama a otros números)"


def llamar(to: str, modo: str, variables: dict) -> str | None:
    """Llamada saliente (agente de ElevenLabs). Lanza si la llamada real falla.

    - MODO_PILOTO → primero permiso_piloto(); si no hay permiso, no llama (ni simulada) y devuelve None.
    - LLAMADAS_REALES=false → solo imprime; devuelve un id "simulada-…" (la máquina de estados
      asume "no contestó" cuando vence ESPERA_RESULTADO_LLAMADA_MIN).
    - LLAMADAS_REALES=true y número fuera de TELEFONOS_PERMITIDOS → no llama; devuelve None.
    """
    to = config.normalizar_telefono(to)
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
                    r["llamada_id"] = llamar(tel, "familia", {**variables, "contacto": c["nombre"], "relacion": c["relacion"]})
            elif solo_whatsapp:  # aviso informativo: solo por mensaje, nunca llamada
                r.update(canal=canal_activo(), estado=OMITIDO)
                print(f"[aviso omitido] {tel} ({c['relacion']}): aviso informativo, no amerita llamada")
            else:
                variables = variables or viajes.variables_llamada_familia(viaje_id, texto)
                llamada_id = llamar(tel, "familia", {**variables, "contacto": c["nombre"], "relacion": c["relacion"]})
                r.update(canal="llamada", estado=estado_llamada(llamada_id), llamada_id=llamada_id)
        except Exception as e:  # noqa: BLE001
            log.warning("aviso a %s falló: %r", tel, e)
            r.update(estado=ERROR, **externos.detalle_de(e, "envios", "avisar_contactos"))
        resultados.append(r)
    return resultados
