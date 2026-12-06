# DUEÑO: Lucas — máquina de estados del Viaje (PLAN.md sección 4, context.md 6.3)
"""Todas las transiciones pasan por `transicionar`, que SIEMPRE escribe un Evento y luego
ejecuta las acciones de entrada al nuevo estado (mensajes, llamadas, deriva).

Concurrencia: el scheduler (hilo de fondo) y los webhooks modifican viajes a la vez. Todo cambio
de estado se hace dentro de `LOCK`, y cada función recarga el viaje de la DB dentro del lock,
así una transición nunca se dispara dos veces.
"""
import json
import logging
import math
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime

from sqlmodel import Session, func, select

from backend import config, db, reloj
from backend.models import Caleta, Embarcacion, Estado, Evento, Pescador, Viaje
from backend.servicios import deriva, envios, externos, mensajes

log = logging.getLogger(__name__)

LOCK = threading.RLock()

ESTADOS_ALERTA = (Estado.ALERTA_CALETA, Estado.ALERTA_SAR)
ESTADOS_RESOLUBLES = (Estado.ATRASADO, Estado.LLAMANDO, *ESTADOS_ALERTA)  # el pescador confirma → EN_MAR
# Aviso a botes cercanos: viajes en el mar que no están ellos mismos en alerta.
ESTADOS_AVISO_BOTES = (Estado.EN_MAR, Estado.ATRASADO, Estado.LLAMANDO)
RADIO_TIERRA_MILLAS_NAUTICAS = 3440.065

# Los dos agentes de ElevenLabs comparten la tool "resultado_llamada"; ahora cada llamada lleva la variable
# dinámica "modo" y la tool la devuelve. Antes, las llamadas del agente FAMILIA llevaban viaje_id + este offset:
# registrar_resultado_llamada lo sigue reconociendo (llamadas viejas o reintentos de ElevenLabs).
OFFSET_VIAJE_FAMILIA = 1_000_000

TXT_RESUELTA_PESCADOR = "Recibido, quedamos tranquilos. Cuídense."
TXT_RESUELTA_CONTACTOS = ("{producto}: {nombre} (embarcación {embarcacion}) se comunicó y está bien. "
                          "La alerta quedó resuelta. Gracias.")


# ---------------------------------------------------------------- utilidades
@contextmanager
def sesion(s: Session | None = None) -> Iterator[Session]:
    """Usa la sesión dada o abre una nueva (que se cierra al salir)."""
    if s is not None:
        yield s
        return
    with Session(db.engine, expire_on_commit=False) as nueva:
        yield nueva


def _evento(s: Session, viaje_id: int, tipo: str, **detalle) -> None:
    s.add(Evento(viaje_id=viaje_id, ts=reloj.ahora(), tipo=tipo, detalle_json=_json_safe(detalle)))


def _json_safe(d: dict) -> dict:
    return json.loads(json.dumps(d, default=str))


def _estado(v: Viaje) -> Estado:
    return v.estado if isinstance(v.estado, Estado) else Estado(v.estado)


def _get(s: Session, viaje_id: int) -> Viaje:
    v = s.get(Viaje, viaje_id)
    if v is None:
        raise ValueError(f"Viaje {viaje_id} no existe")
    return v


def _accion(s: Session, v: Viaje, nombre: str, fn, *args, **kwargs):
    """Ejecuta una acción; si falla, lo registra como Evento y sigue (no rompe la máquina).
    Falla de un servicio externo → evento "error_externo"; cualquier otra → "error_accion"."""
    try:
        return fn(*args, **kwargs)
    except externos.ErrorExterno as e:
        externos.registrar(e, v.id, s=s, accion=nombre)
        return None
    except Exception as e:  # noqa: BLE001
        log.exception("Falló acción %s del viaje %s", nombre, v.id)
        _evento(s, v.id, "error_accion", accion=nombre, error=repr(e))
        return None


def _errores_de_avisos(s: Session, v: Viaje, resultados: list[dict] | None, accion: str) -> None:
    """avisar_contactos no se detiene por un contacto que falla: aquí cada falla queda como "error_externo"."""
    for r in resultados or []:
        if r.get("estado") == envios.ERROR:
            externos.registrar({k: r.get(k) for k in ("servicio", "operacion", "error")}, v.id, s=s,
                               accion=accion, telefono=r.get("telefono"), relacion=r.get("relacion"))


def _mensaje(s: Session, v: Viaje, tel: str, texto: str, accion: str) -> str | None:
    """Mensaje por el canal activo (WhatsApp o Telegram) vía envios. Si se omite, queda el evento
    '<canal>_omitido' (whatsapp_omitido: no es el destino demo; telegram_omitido: sin chat vinculado)."""
    estado = _accion(s, v, accion, lambda: envios.mensaje(tel, texto, s=s))
    if estado == envios.OMITIDO:
        _evento(s, v.id, f"{envios.canal_activo()}_omitido", to=tel, accion=accion, texto=texto)
    return estado


# ---------------------------------------------------------------- transición
def transicionar(
    viaje: Viaje, nuevo_estado: Estado, motivo: str, s: Session | None = None, **detalle
) -> bool:
    """Cambia el estado, escribe SIEMPRE un Evento 'cambio_estado' y ejecuta las acciones de entrada.

    Devuelve False (sin hacer nada) si el viaje ya está en ese estado o ya terminó (REGRESADO).
    `viaje` debe estar cargado en `s` (o en una sesión abierta) dentro de LOCK.
    """
    with LOCK, sesion(s or Session.object_session(viaje)) as s:
        anterior = _estado(viaje)
        if anterior == nuevo_estado or anterior == Estado.REGRESADO:
            return False
        ahora = reloj.ahora()
        viaje.estado = nuevo_estado
        viaje.estado_desde_ts = ahora
        s.add(viaje)
        _evento(s, viaje.id, "cambio_estado", de=anterior.value, a=nuevo_estado.value, motivo=motivo, **detalle)
        s.commit()  # primero se guarda el estado: si una acción falla o tarda, no se repite la transición
        _acciones_al_entrar(s, viaje, nuevo_estado)
        s.commit()
        return True


def _acciones_al_entrar(s: Session, v: Viaje, estado: Estado) -> None:
    pescador = s.get(Pescador, v.pescador_id)
    tel = pescador.telefono_e164 if pescador else None

    if estado == Estado.ATRASADO and tel:
        texto = mensajes.recordatorio(v, *nombres_de(s, v))
        _mensaje(s, v, tel, texto, "recordatorio")
        _evento(s, v.id, "recordatorio", texto=texto)

    elif estado == Estado.LLAMANDO and tel:
        variables = {**_variables_llamada(s, v), "motivo": "silencio"}  # check-in perdido o ETA vencida
        llamada_id = _accion(s, v, "llamar", envios.llamar_viaje, v.id, tel, "pescador", variables, "llamar")
        v.llamada_id = llamada_id
        s.add(v)
        _evento(s, v.id, "llamada", modo="pescador", llamada_id=llamada_id, estado=envios.estado_llamada(llamada_id))

    elif estado == Estado.ALERTA_CALETA:
        lat = v.ultima_lat if v.ultima_lat is not None else v.zona_lat
        lon = v.ultima_lon if v.ultima_lon is not None else v.zona_lon
        t0 = v.ultima_pos_ts or v.ultimo_contacto_ts or v.salida_ts
        res = _accion(s, v, "deriva", externos.llamar, externos.OPEN_METEO, "deriva", deriva.simular, lat, lon, t0,
                      timeout=10)  # deriva = Open-Meteo (3 s, con fixture) + Monte Carlo
        if res is not None:
            v.deriva_json = json.dumps(res, default=str)
            s.add(v)
            _evento(s, v.id, "deriva", lat=lat, lon=lon, t0=t0)
        texto = alerta_equipo(s, v) if config.MODO_PILOTO else mensajes.alerta_familia(v)
        res = _accion(s, v, "avisar_contactos", envios.avisar_contactos, v.id, texto, llamar_tambien=True)
        _evento(s, v.id, "alerta_contactos", texto=texto, resultados=res)
        _errores_de_avisos(s, v, res, "avisar_contactos")
        _accion(s, v, "aviso_botes_cercanos", avisar_botes_cercanos, s, v)  # solo con AVISO_BOTES_CERCANOS, nunca en piloto

    elif estado == Estado.ALERTA_SAR:
        sar_url = sar_url_de(v.id)  # vista del dashboard (Rafa); los datos: GET /api/viajes/{id}/sar
        texto = mensajes.alerta_sindicato(v, sar_url)
        sindicato = config.normalizar_telefono(config.TELEFONO_SINDICATO)
        if sindicato and envios.canal(sindicato, s) != "llamada":  # sandbox de WhatsApp o chat de Telegram: el link
            _mensaje(s, v, sindicato, texto, "alerta_sindicato")
            destino, via = sindicato, envios.canal_activo()
        elif sindicato:  # cualquier otro número: por llamada (no gasta cuota de WhatsApp)
            variables = {**variables_llamada_familia(v.id, texto), "sar_url": sar_url, "contacto": "Sindicato",
                         "relacion": "sindicato"}
            _accion(s, v, "alerta_sindicato", envios.llamar_viaje, v.id, sindicato, "familia", variables, "alerta_sindicato")
            destino, via = sindicato, "llamada"
        else:  # sin sindicato configurado: a los contactos de emergencia, para que el aviso no se pierda
            res = _accion(s, v, "alerta_sindicato", envios.avisar_contactos, v.id, texto)
            _errores_de_avisos(s, v, res, "alerta_sindicato")
            destino, via = "contactos (TELEFONO_SINDICATO no configurado)", "contactos"
        _evento(s, v.id, "paquete_sar", sar_url=sar_url, texto=texto, destino=destino, via=via)

    elif estado == Estado.REGRESADO and tel:
        texto = mensajes.bienvenida_regreso(v)
        _mensaje(s, v, tel, texto, "bienvenida")


def alerta_equipo(s: Session, v: Viaje) -> str:
    """Piloto: el aviso lo recibe el EQUIPO (no la familia), así que dice de quién se trata y dónde."""
    p = s.get(Pescador, v.pescador_id)
    e = s.get(Embarcacion, v.embarcacion_id)
    ultimo = v.ultimo_contacto_ts or v.salida_ts
    lat = v.ultima_lat if v.ultima_lat is not None else v.zona_lat
    lon = v.ultima_lon if v.ultima_lon is not None else v.zona_lon
    return (f"{config.NOMBRE_PRODUCTO} PILOTO · ALERTA: sin contacto con {p.nombre if p else '¿?'} "
            f"({p.telefono_e164 if p else ''}), embarcación «{e.nombre if e else '¿?'}», {v.tripulantes} a bordo, "
            f"desde las {_hhmm(ultimo)}. Zona: {v.zona_desc}. Última posición: {lat:.4f}, {lon:.4f}. "
            f"Viaje {v.id}: {config.PUBLIC_BASE_URL.rstrip('/')}/")


def contactos_piloto() -> list[dict]:
    """MODO_PILOTO: el equipo (PILOTO_CONTACTOS) en lugar de la familia; el primero hace de sindicato."""
    return [{"nombre": f"Sindicato (equipo {config.NOMBRE_PRODUCTO})" if i == 0 else f"Equipo {config.NOMBRE_PRODUCTO}",
             "telefono": tel, "relacion": "sindicato" if i == 0 else "equipo piloto"}
            for i, tel in enumerate(dict.fromkeys(config.PILOTO_CONTACTOS))]


def obtener_contactos(viaje_id: int) -> list[dict]:
    """Contactos de emergencia del pescador del viaje: [{"nombre", "telefono" (E.164), "relacion"}].

    Incluye al sindicato (relacion="sindicato") si TELEFONO_SINDICATO está configurado.
    Sin duplicados por teléfono. NO filtra por la lista blanca: eso lo hacen envios/notificaciones al enviar.
    MODO_PILOTO: SIEMPRE y solo PILOTO_CONTACTOS (los contactos reales del pescador no se usan nunca).
    """
    if config.MODO_PILOTO:
        return contactos_piloto()
    with sesion() as s:
        v = s.get(Viaje, viaje_id)
        pescador = s.get(Pescador, v.pescador_id) if v else None
        crudos = list(pescador.contactos_emergencia or []) if pescador else []
    contactos, vistos = [], set()
    for c in crudos:
        tel = config.normalizar_telefono(c.get("telefono"))
        if tel and tel not in vistos:
            vistos.add(tel)
            contactos.append({"nombre": c.get("nombre") or "", "telefono": tel, "relacion": c.get("relacion") or ""})
    sindicato = config.normalizar_telefono(config.TELEFONO_SINDICATO)
    if sindicato and sindicato not in vistos:
        contactos.append({"nombre": "Sindicato", "telefono": sindicato, "relacion": "sindicato"})
    return contactos


def sar_url_de(viaje_id: int) -> str:
    return f"{config.PUBLIC_BASE_URL.rstrip('/')}/sar/{viaje_id}"


def caleta_de(s: Session, v: Viaje) -> Caleta | None:
    """Caleta de salida del viaje; si no se registró, la del pescador."""
    if v.caleta_id:
        return s.get(Caleta, v.caleta_id)
    pescador = s.get(Pescador, v.pescador_id)
    return s.get(Caleta, pescador.caleta_id) if pescador else None


def variables_llamada_familia(viaje_id: int, mensaje: str = "") -> dict:
    """Variables del agente "familia" (PLAN.md: "No hemos podido contactar a {nombre} de la embarcación
    {embarcacion} desde las {hora}")."""
    with sesion() as s:
        v = _get(s, viaje_id)
        return {**_variables_llamada(s, v), "mensaje": mensaje}


def _variables_llamada(s: Session, v: Viaje) -> dict:
    """Variables de los agentes de voz (context.md 8.6): las de ambos agentes; "modo" lo pone envios.llamar y
    lo que falte lo completa envios.completar_variables."""
    pescador = s.get(Pescador, v.pescador_id)
    emb = s.get(Embarcacion, v.embarcacion_id)
    caleta = caleta_de(s, v)
    return {
        "viaje_id": v.id,
        "producto": config.NOMBRE_PRODUCTO,
        "nombre": pescador.nombre if pescador else "",
        "embarcacion": emb.nombre if emb else "",
        "caleta": caleta.nombre if caleta else "",
        "hora": _hhmm(v.ultimo_contacto_ts) if v.ultimo_contacto_ts else "hace un rato",
        "sar_url": sar_url_de(v.id),
        "motivo": "emergencia" if _emergencia_en_curso(s, v) else "silencio",
    }


def _distancia_millas_nauticas(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distancia de gran círculo entre dos posiciones, en millas náuticas."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = phi2 - phi1
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * RADIO_TIERRA_MILLAS_NAUTICAS * math.asin(math.sqrt(min(1.0, a)))


def _posicion(v: Viaje) -> tuple[float | None, float | None, str]:
    """Última posición informada; si no hay, la zona declarada en el zarpe."""
    if v.ultima_lat is not None and v.ultima_lon is not None:
        return v.ultima_lat, v.ultima_lon, "ultima_posicion"
    return v.zona_lat, v.zona_lon, "zona_declarada"


def avisar_botes_cercanos(s: Session, v: Viaje) -> list[dict] | None:
    """Al entrar a ALERTA_CALETA (silencio o emergencia por mensaje): MENSAJE (nunca llamada) a los pescadores
    con viaje activo a ≤ RADIO_AVISO_BOTES_MN de la última posición de `v`,
    por el canal activo (Telegram o WhatsApp, vía envios.mensaje).

    - Apagado (AVISO_BOTES_CERCANOS=false) o MODO_PILOTO → no hace nada (nunca se alerta a pescadores reales).
    - Solo números en TELEFONOS_PERMITIDOS. Los viajes fantasma se listan (para el mapa) pero nunca reciben mensaje.
    - Siempre registra el evento "aviso_botes_cercanos" (también si no hay nadie cerca), con cada bote cercano,
      si se le avisó y por qué no. Devuelve esa lista (None si está apagado o ya se avisó).
    - Una sola vez por episodio de alerta (hasta la próxima "alerta_resuelta").
    """
    if not config.AVISO_BOTES_CERCANOS or config.MODO_PILOTO or _botes_ya_avisados(s, v):
        return None
    motivo_alerta = "emergencia" if _emergencia_en_curso(s, v) else "silencio"
    radio = config.RADIO_AVISO_BOTES_MN
    lat0, lon0, fuente0 = _posicion(v)
    if lat0 is None or lon0 is None:
        _evento(s, v.id, "aviso_botes_cercanos", radio_mn=radio, motivo_alerta=motivo_alerta, cercanos=[],
                avisados=[], motivo="sin posición de la embarcación en alerta")
        return []
    pescador_alerta = s.get(Pescador, v.pescador_id)
    emb_alerta = s.get(Embarcacion, v.embarcacion_id)
    tel_alerta = config.normalizar_telefono(pescador_alerta.telefono_e164 if pescador_alerta else "")
    candidatos = s.exec(select(Viaje).where(Viaje.id != v.id, Viaje.estado.in_(ESTADOS_AVISO_BOTES))).all()

    cercanos = []
    for c in candidatos:
        lat, lon, fuente = _posicion(c)
        if lat is None or lon is None:
            continue
        distancia = _distancia_millas_nauticas(lat0, lon0, lat, lon)
        if distancia > radio:
            continue
        p = s.get(Pescador, c.pescador_id)
        e = s.get(Embarcacion, c.embarcacion_id)
        cercanos.append((distancia, c, p, e, (lat, lon, fuente)))
    cercanos.sort(key=lambda x: x[0])

    resultados, vistos = [], {tel_alerta}
    for distancia, c, p, e, (lat, lon, fuente) in cercanos:
        tel = config.normalizar_telefono(p.telefono_e164 if p else "")
        r = {"viaje_id": c.id, "pescador": p.nombre if p else "", "embarcacion": e.nombre if e else "",
             "telefono": tel, "distancia_mn": round(distancia, 2), "posicion": fuente,
             "lat": lat, "lon": lon, "fantasma": bool(c.fantasma), "avisado": False}
        if c.fantasma:
            r["motivo"] = "viaje fantasma (solo mapa)"
        elif not tel:
            r["motivo"] = "sin teléfono"
        elif tel in vistos:
            r["motivo"] = "mismo teléfono ya considerado"
        elif tel not in config.TELEFONOS_PERMITIDOS:
            r["motivo"] = "no está en TELEFONOS_PERMITIDOS"
        else:
            vistos.add(tel)
            texto = mensajes.aviso_bote_cercano(v, pescador_alerta.nombre if pescador_alerta else "",
                                                emb_alerta.nombre if emb_alerta else "", distancia, motivo_alerta)
            estado = _mensaje(s, v, tel, texto, "aviso_botes_cercanos") or envios.ERROR
            r.update(canal=envios.canal_activo(), estado=estado,
                     avisado=estado in (envios.ENVIADO, envios.SIMULADO))
            if not r["avisado"]:
                r["motivo"] = f"mensaje {estado}"
        resultados.append(r)

    _evento(s, v.id, "aviso_botes_cercanos", radio_mn=radio, motivo_alerta=motivo_alerta,
            canal=envios.canal_activo(),
            origen={"lat": lat0, "lon": lon0, "posicion": fuente0}, cercanos=resultados,
            avisados=[{"viaje_id": r["viaje_id"], "pescador": r["pescador"], "telefono": r["telefono"],
                       "canal": r["canal"], "estado": r["estado"]} for r in resultados if r["avisado"]],
            motivo=None if resultados else f"no hay botes con viaje activo a ≤ {radio:g} mn")
    return resultados


def _botes_ya_avisados(s: Session, v: Viaje) -> bool:
    """¿Ya salió el aviso a botes cercanos en este episodio (desde la última resolución)?"""
    ultima = s.exec(select(func.max(Evento.id)).where(Evento.viaje_id == v.id, Evento.tipo == "alerta_resuelta")).one()
    q = select(Evento.id).where(Evento.viaje_id == v.id, Evento.tipo == "aviso_botes_cercanos", Evento.id > (ultima or 0))
    return s.exec(q).first() is not None


def _emergencia_en_curso(s: Session, v: Viaje) -> bool:
    """¿Hubo un mensaje de emergencia en este episodio (desde la última resolución)?"""
    ultima = s.exec(select(func.max(Evento.id)).where(Evento.viaje_id == v.id, Evento.tipo == "alerta_resuelta")).one()
    q = select(Evento.id).where(Evento.viaje_id == v.id, Evento.tipo == "emergencia", Evento.id > (ultima or 0))
    return s.exec(q).first() is not None


# ---------------------------------------------------------------- API pública
def crear_viaje(
    pescador_id: int,
    embarcacion_id: int,
    tripulantes: int,
    zona_desc: str,
    zona_lat: float,
    zona_lon: float,
    eta_ts: datetime,
    intervalo_checkin_min: int | None = None,
    semaforo: str | None = None,
    semaforo_razon: str | None = None,
    caleta_id: int | None = None,
    s: Session | None = None,
) -> Viaje:
    """Zarpe: crea el viaje (PLANIFICADO) y lo pasa a EN_MAR (context.md 6.1)."""
    with LOCK, sesion(s) as s:
        ahora = reloj.ahora()
        v = Viaje(
            pescador_id=pescador_id,
            embarcacion_id=embarcacion_id,
            tripulantes=tripulantes,
            zona_desc=zona_desc,
            zona_lat=zona_lat,
            zona_lon=zona_lon,
            salida_ts=ahora,
            eta_ts=reloj.aware(eta_ts),  # sin zona → hora de Chile (nunca mezclar naive y aware)
            intervalo_checkin_min=intervalo_checkin_min or config.INTERVALO_CHECKIN_MIN_DEFAULT,
            estado=Estado.PLANIFICADO,
            estado_desde_ts=ahora,
            ultimo_contacto_ts=ahora,
            semaforo=semaforo,
            semaforo_razon=semaforo_razon,
            caleta_id=caleta_id,
        )
        s.add(v)
        s.commit()
        s.refresh(v)
        _evento(s, v.id, "zarpe", zona_desc=zona_desc, tripulantes=tripulantes, eta_ts=eta_ts)
        transicionar(v, Estado.EN_MAR, "zarpe", s)
        return v


def registrar_checkin(
    viaje_id: int, lat: float | None = None, lon: float | None = None, texto: str = "", s: Session | None = None,
    confirma: bool | None = None, canal: str | None = None,
) -> Viaje:
    """Mensaje del pescador con viaje abierto (ver mensaje_del_pescador)."""
    with LOCK, sesion(s) as s:
        mensaje_del_pescador(viaje_id, texto, lat, lon, confirma=confirma, canal=canal, s=s)
        return _get(s, viaje_id)


def mensaje_del_pescador(
    viaje_id: int, texto: str = "", lat: float | None = None, lon: float | None = None,
    confirma: bool | None = None, canal: str | None = None, s: Session | None = None,
) -> str:
    """Todo mensaje cuenta como contacto (context.md 6.2). Devuelve qué pasó con la alerta:

    - "resuelta": ATRASADO/LLAMANDO con cualquier mensaje no negativo, o ALERTA_* con confirmación
      explícita (check-in, "ok", "todo bien" o ubicación) → EN_MAR + evento alerta_resuelta + avisos.
    - "pide_confirmacion": hay alerta pero el mensaje no confirma (o es negativo: "no estamos bien").
    - "anotado": no había alerta.
    Los mensajes con es_emergencia NO pasan por aquí (marcar_emergencia): nunca resuelven.
    """
    from backend.servicios import parser_llm  # import tardío

    con_posicion = lat is not None and lon is not None
    if confirma is None:
        confirma = con_posicion or parser_llm.es_confirmacion(texto)
    negativo = parser_llm.es_negativo(texto)
    with LOCK, sesion(s) as s:
        v = _get(s, viaje_id)
        ahora = reloj.ahora()
        v.ultimo_contacto_ts = ahora
        if con_posicion:
            v.ultima_lat, v.ultima_lon, v.ultima_pos_ts = lat, lon, ahora
        s.add(v)
        _evento(s, v.id, "checkin", lat=lat, lon=lon, texto=texto)
        s.commit()
        estado = _estado(v)
        if estado not in ESTADOS_RESOLUBLES:
            return "anotado"
        resuelve = (confirma or estado in (Estado.ATRASADO, Estado.LLAMANDO)) and not negativo
        if not resuelve:
            return "pide_confirmacion"
        via = (canal or envios.canal_activo()).capitalize().replace("Whatsapp", "WhatsApp")
        solo_ubicacion = con_posicion and (texto or "").strip() in ("", "(ubicación)")
        que = "mandó su ubicación" if solo_ubicacion else "respondió OK"
        resolver_alerta(v.id, f"{_primer_nombre(s, v)} {que} por {via} {_hhmm(ahora)}", origen="mensaje", s=s)
        return "resuelta"


def _llamado_por_emergencia(s: Session, v: Viaje) -> bool:
    """Una sola llamada de emergencia al pescador por episodio (hasta que la alerta se resuelva)."""
    ultima = s.exec(select(func.max(Evento.id)).where(Evento.viaje_id == v.id, Evento.tipo == "alerta_resuelta")).one()
    for e in s.exec(select(Evento).where(Evento.viaje_id == v.id, Evento.tipo == "llamada", Evento.id > (ultima or 0))):
        if (e.detalle_json or {}).get("motivo") == "emergencia":
            return True
    return False


def nombres_de(s: Session, v: Viaje) -> tuple[str, str]:
    """(nombre del pescador, nombre de la embarcación) para los textos del bot."""
    p = s.get(Pescador, v.pescador_id)
    e = s.get(Embarcacion, v.embarcacion_id)
    return (p.nombre if p else ""), (e.nombre if e else "")


def _primer_nombre(s: Session, v: Viaje) -> str:
    p = s.get(Pescador, v.pescador_id)
    return (p.nombre.split()[0] if p and p.nombre else "El pescador")


def _hhmm(ts: datetime) -> str:
    return reloj.a_local(ts).strftime("%H:%M")


def _contactos_ya_alertados(s: Session, v: Viaje) -> bool:
    """¿Se avisó a familia/sindicato en esta alerta (desde la última resolución)?"""
    ultima = s.exec(select(func.max(Evento.id)).where(Evento.viaje_id == v.id, Evento.tipo == "alerta_resuelta")).one()
    q = select(Evento.id).where(Evento.viaje_id == v.id, Evento.tipo.in_(("alerta_contactos", "paquete_sar")),
                                Evento.id > (ultima or 0))
    return s.exec(q).first() is not None


def resolver_alerta(
    viaje_id: int, motivo: str, origen: str = "mensaje", s: Session | None = None, avisar_pescador: bool = True
) -> bool:
    """ATRASADO/LLAMANDO/ALERTA_* → EN_MAR (sigue monitoreado). Devuelve False si no había alerta.

    Reinicia los timers de check-in, limpia llamada_id, avisa al pescador por su canal y, si ya se había
    alertado a familia/sindicato, les avisa SOLO por mensaje (Telegram/WhatsApp vinculado); a quien no tenga
    canal no se le llama de nuevo: queda registrado en el evento "alerta_resuelta".
    """
    with LOCK, sesion(s) as s:
        v = _get(s, viaje_id)
        anterior = _estado(v)
        if anterior not in ESTADOS_RESOLUBLES:
            return False
        alertados = _contactos_ya_alertados(s, v)
        ahora = reloj.ahora()
        v.ultimo_contacto_ts = ahora  # el próximo check-in se pide tras el intervalo completo
        v.checkin_pedido_ts = None
        v.llamada_id = None
        s.add(v)
        s.commit()
        transicionar(v, Estado.EN_MAR, motivo, s)  # estado_desde_ts = ahora
        pescador = s.get(Pescador, v.pescador_id)
        if avisar_pescador and pescador:
            _mensaje(s, v, pescador.telefono_e164, TXT_RESUELTA_PESCADOR, "alerta_resuelta")
        avisos = []
        if alertados:
            emb = s.get(Embarcacion, v.embarcacion_id)
            texto = TXT_RESUELTA_CONTACTOS.format(producto=config.NOMBRE_PRODUCTO,
                                                  nombre=pescador.nombre if pescador else "el pescador",
                                                  embarcacion=emb.nombre if emb else "")
            for c in obtener_contactos(v.id):
                via = envios.canal(c["telefono"], s)
                aviso = {"telefono": c["telefono"], "relacion": c["relacion"]}
                if via == "llamada":  # sin canal de mensajes: no se llama de nuevo, solo queda registrado
                    aviso.update(canal="ninguno", estado="solo_registro")
                else:
                    aviso.update(canal=via, estado=_mensaje(s, v, c["telefono"], texto, "aviso_alerta_resuelta"))
                avisos.append(aviso)
        _evento(s, v.id, "alerta_resuelta", motivo=motivo, origen=origen, desde=anterior.value, avisos=avisos)
        s.commit()
        print(f"[viajes] alerta resuelta viaje {v.id} ({anterior.value} → EN_MAR): {motivo}")
        return True


def registrar_regreso(viaje_id: int, s: Session | None = None) -> Viaje:
    """Intención 'regreso' ("llegué"): cierra el viaje desde cualquier estado activo."""
    with LOCK, sesion(s) as s:
        v = _get(s, viaje_id)
        v.ultimo_contacto_ts = reloj.ahora()
        s.add(v)
        s.commit()
        transicionar(v, Estado.REGRESADO, "regreso", s)
        return v


def marcar_emergencia(
    viaje_id: int, detalle: str = "", lat: float | None = None, lon: float | None = None, s: Session | None = None
) -> Viaje:
    """Mensaje con es_emergencia=true: instrucciones + contactos + deriva → ALERTA_CALETA (desde cualquier estado)."""
    with LOCK, sesion(s) as s:
        v = _get(s, viaje_id)
        ahora = reloj.ahora()
        v.ultimo_contacto_ts = ahora
        if lat is not None and lon is not None:
            v.ultima_lat, v.ultima_lon, v.ultima_pos_ts = lat, lon, ahora
        s.add(v)
        _evento(s, v.id, "emergencia", detalle=detalle, lat=lat, lon=lon)
        s.commit()
        if _estado(v) == Estado.REGRESADO:
            return v
        pescador = s.get(Pescador, v.pescador_id)
        if pescador:
            texto = mensajes.emergencia_instrucciones()
            _mensaje(s, v, pescador.telefono_e164, texto, "emergencia_instrucciones")
            _evento(s, v.id, "instrucciones_emergencia", texto=texto)
            s.commit()
        if _estado(v) not in ESTADOS_ALERTA:  # si ya está en alerta, no se repiten contactos ni deriva
            transicionar(v, Estado.ALERTA_CALETA, "emergencia declarada", s, detalle=detalle)
        else:  # ya en alerta: aviso a botes cercanos si aún no salió en este episodio (una sola vez)
            _accion(s, v, "aviso_botes_cercanos", avisar_botes_cercanos, s, v)
            s.commit()
        if pescador and not _llamado_por_emergencia(s, v):  # además, llamar al PESCADOR (rama de emergencia)
            variables = {**_variables_llamada(s, v), "motivo": "emergencia", "detalle": detalle}
            llamada_id = _accion(s, v, "llamar_emergencia", envios.llamar_viaje, v.id, pescador.telefono_e164,
                                 "pescador", variables, "llamar_emergencia")
            v.llamada_id = llamada_id
            s.add(v)
            _evento(s, v.id, "llamada", modo="pescador", motivo="emergencia", llamada_id=llamada_id,
                    estado=envios.estado_llamada(llamada_id))
            s.commit()
        return v


def registrar_resultado_llamada(viaje_id: int, contesto: bool, estado: str, detalle: str, modo: str | None = None) -> None:
    """Webhook de los agentes de voz. estado: ok | emergencia | no_claro.

    - Agente FAMILIA (modo="familia" o viaje_id ≥ OFFSET_VIAJE_FAMILIA): solo se registra; NUNCA resuelve
      (la familia no ve al pescador).
    - Agente PESCADOR, estado "ok": resuelve la alerta desde ATRASADO, LLAMANDO o ALERTA_* (aunque llegue
      tarde, después de escalar).
    - LLAMANDO: emergencia o no contestó → ALERTA_CALETA; no_claro → sigue (el scheduler escala).
    """
    if viaje_id >= OFFSET_VIAJE_FAMILIA:
        modo, viaje_id = modo or "familia", viaje_id - OFFSET_VIAJE_FAMILIA
    modo = modo or "pescador"
    with LOCK, sesion() as s:
        v = _get(s, viaje_id)
        _evento(s, v.id, "resultado_llamada", contesto=contesto, estado=estado, detalle=detalle, modo=modo)
        s.commit()
        actual = _estado(v)
        if modo != "pescador" or actual not in ESTADOS_RESOLUBLES:
            return
        if contesto and estado == "ok":
            resolver_alerta(v.id, f"{_primer_nombre(s, v)} confirmó por llamada que está bien {_hhmm(reloj.ahora())}",
                            origen="llamada", s=s)
            return
        if actual != Estado.LLAMANDO:
            return  # resultado tardío que no confirma: queda registrado, la alerta sigue
        if estado == "emergencia" or not contesto:
            motivo = "llamada: emergencia" if estado == "emergencia" else "llamada: no contestó"
            transicionar(v, Estado.ALERTA_CALETA, motivo, s, detalle=detalle)
        # no_claro con contesto=True: sigue LLAMANDO; el scheduler escala si vence la espera.
