# DUEÑO: Lucas — máquina de estados del Viaje (PLAN.md sección 4, context.md 6.3)
"""Todas las transiciones pasan por `transicionar`, que SIEMPRE escribe un Evento y luego
ejecuta las acciones de entrada al nuevo estado (mensajes, llamadas, deriva).

Concurrencia: el scheduler (hilo de fondo) y los webhooks modifican viajes a la vez. Todo cambio
de estado se hace dentro de `LOCK`, y cada función recarga el viaje de la DB dentro del lock,
así una transición nunca se dispara dos veces.
"""
import json
import logging
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime

from sqlmodel import Session

from backend import config, db, reloj
from backend.models import Caleta, Embarcacion, Estado, Evento, Pescador, Viaje
from backend.servicios import deriva, envios, externos, mensajes

log = logging.getLogger(__name__)

LOCK = threading.RLock()

ESTADOS_ALERTA = (Estado.ALERTA_CALETA, Estado.ALERTA_SAR)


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
        texto = mensajes.recordatorio(v)
        _mensaje(s, v, tel, texto, "recordatorio")
        _evento(s, v.id, "recordatorio", texto=texto)

    elif estado == Estado.LLAMANDO and tel:
        llamada_id = _accion(s, v, "llamar", envios.llamar, tel, "pescador", _variables_llamada(s, v))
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
        texto = mensajes.alerta_familia(v)
        res = _accion(s, v, "avisar_contactos", envios.avisar_contactos, v.id, texto, llamar_tambien=True)
        _evento(s, v.id, "alerta_contactos", texto=texto, resultados=res)
        _errores_de_avisos(s, v, res, "avisar_contactos")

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
            _accion(s, v, "alerta_sindicato", envios.llamar, sindicato, "familia", variables)
            destino, via = sindicato, "llamada"
        else:  # sin sindicato configurado: a los contactos de emergencia, para que el aviso no se pierda
            res = _accion(s, v, "alerta_sindicato", envios.avisar_contactos, v.id, texto)
            _errores_de_avisos(s, v, res, "alerta_sindicato")
            destino, via = "contactos (TELEFONO_SINDICATO no configurado)", "contactos"
        _evento(s, v.id, "paquete_sar", sar_url=sar_url, texto=texto, destino=destino, via=via)

    elif estado == Estado.REGRESADO and tel:
        texto = mensajes.bienvenida_regreso(v)
        _mensaje(s, v, tel, texto, "bienvenida")


def obtener_contactos(viaje_id: int) -> list[dict]:
    """Contactos de emergencia del pescador del viaje: [{"nombre", "telefono" (E.164), "relacion"}].

    Incluye al sindicato (relacion="sindicato") si TELEFONO_SINDICATO está configurado.
    Sin duplicados por teléfono. NO filtra por la lista blanca: eso lo hacen envios/notificaciones al enviar.
    """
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
        ultimo = v.ultimo_contacto_ts or v.salida_ts
        return {**_variables_llamada(s, v), "hora": reloj.a_local(ultimo).strftime("%H:%M"), "mensaje": mensaje}


def _variables_llamada(s: Session, v: Viaje) -> dict:
    """Variables del agente de voz (context.md 8.6)."""
    pescador = s.get(Pescador, v.pescador_id)
    emb = s.get(Embarcacion, v.embarcacion_id)
    caleta = caleta_de(s, v)
    return {
        "viaje_id": v.id,
        "producto": config.NOMBRE_PRODUCTO,
        "nombre": pescador.nombre if pescador else "",
        "embarcacion": emb.nombre if emb else "",
        "caleta": caleta.nombre if caleta else "",
    }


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
    viaje_id: int, lat: float | None = None, lon: float | None = None, texto: str = "", s: Session | None = None
) -> Viaje:
    """Cualquier mensaje del pescador cuenta como check-in (context.md 6.2). Desde ATRASADO o LLAMANDO vuelve a EN_MAR."""
    with LOCK, sesion(s) as s:
        v = _get(s, viaje_id)
        ahora = reloj.ahora()
        v.ultimo_contacto_ts = ahora
        if lat is not None and lon is not None:
            v.ultima_lat, v.ultima_lon, v.ultima_pos_ts = lat, lon, ahora
        s.add(v)
        _evento(s, v.id, "checkin", lat=lat, lon=lon, texto=texto)
        s.commit()
        if _estado(v) in (Estado.ATRASADO, Estado.LLAMANDO):
            transicionar(v, Estado.EN_MAR, "check-in recibido", s)
        # En ALERTA_* el contacto queda registrado, pero el estado lo decide un humano (escalar o regreso).
        return v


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
        return v


def registrar_resultado_llamada(viaje_id: int, contesto: bool, estado: str, detalle: str) -> None:
    """Webhook del agente de voz. estado: ok | emergencia | no_claro.

    Solo actúa si el viaje está LLAMANDO (un resultado tardío o duplicado solo queda en el log).
    """
    with LOCK, sesion() as s:
        v = _get(s, viaje_id)
        _evento(s, v.id, "resultado_llamada", contesto=contesto, estado=estado, detalle=detalle)
        s.commit()
        if _estado(v) != Estado.LLAMANDO:
            return
        if contesto and estado == "ok":
            v.ultimo_contacto_ts = reloj.ahora()
            s.add(v)
            s.commit()
            transicionar(v, Estado.EN_MAR, "llamada: está bien", s)
        elif estado == "emergencia" or not contesto:
            motivo = "llamada: emergencia" if estado == "emergencia" else "llamada: no contestó"
            transicionar(v, Estado.ALERTA_CALETA, motivo, s, detalle=detalle)
        # no_claro con contesto=True: sigue LLAMANDO; el scheduler escala si vence la espera.
