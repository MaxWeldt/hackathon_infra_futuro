# DUEÑO: Lucas — contador de envíos (WhatsApp y llamadas) para vigilar la cuota de Twilio
"""Cada envío queda en una línea de config.ENVIOS_LOG (TSV):

    fecha_hora_chile  canal  estado  telefono  n_mensajes  detalle

canal: whatsapp | telegram | llamada · estado: enviado | simulado | omitido | error
Los conteos son por día REAL en hora de Chile (la cuota de Twilio corre en tiempo real, no simulado).
Ver resumen: GET /api/demo/cuota
"""
import threading
from collections import Counter
from datetime import datetime

from backend import config, reloj

_LOCK = threading.Lock()
_conteo: Counter = Counter()  # (fecha, canal, estado) → n
_cargado_de: str | None = None


def _ahora_real() -> datetime:
    return datetime.now(reloj.zona_horaria())


def _cargar() -> None:
    """Carga los conteos del log una vez (o de nuevo si cambió la ruta, p. ej. en tests)."""
    global _cargado_de
    ruta = str(config.ENVIOS_LOG)
    if _cargado_de == ruta:
        return
    _conteo.clear()
    try:
        with open(config.ENVIOS_LOG, encoding="utf-8") as f:
            for linea in f:
                partes = linea.rstrip("\n").split("\t")
                if len(partes) >= 5:
                    _conteo[(partes[0][:10], partes[1], partes[2])] += int(partes[4] or 1)
    except FileNotFoundError:
        pass
    _cargado_de = ruta


def registrar(canal: str, estado: str, telefono: str, detalle: str = "", n: int = 1) -> None:
    ahora = _ahora_real()
    linea = "\t".join([
        ahora.isoformat(timespec="seconds"), canal, estado, telefono, str(n),
        " ".join((detalle or "").split())[:80],
    ])
    with _LOCK:
        _cargar()
        config.ENVIOS_LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(config.ENVIOS_LOG, "a", encoding="utf-8") as f:
            f.write(linea + "\n")
        _conteo[(ahora.date().isoformat(), canal, estado)] += n
        hoy = _conteo[(ahora.date().isoformat(), "whatsapp", "enviado")]
    if canal == "whatsapp" and estado == "enviado":
        quedan = f" · quedan {config.WHATSAPP_CUOTA_DIARIA - hoy}" if config.WHATSAPP_CUOTA_DIARIA else ""
        print(f"[CUOTA] WhatsApp reales hoy: {hoy}{quedan}")


def resumen() -> dict:
    hoy = _ahora_real().date().isoformat()
    with _LOCK:
        _cargar()
        c = dict(_conteo)

    def n(canal, estado, fecha=hoy):
        return c.get((fecha, canal, estado), 0)

    enviados_hoy = n("whatsapp", "enviado")
    return {
        "fecha": hoy,
        "canal": config.CANAL,
        "whatsapp_real": config.WHATSAPP_REAL,
        "llamadas_reales": config.LLAMADAS_REALES,
        "whatsapp_destino_demo": config.WHATSAPP_DESTINO_DEMO or None,
        "whatsapp_enviados_hoy": enviados_hoy,
        "whatsapp_simulados_hoy": n("whatsapp", "simulado"),
        "whatsapp_omitidos_hoy": n("whatsapp", "omitido"),
        "whatsapp_errores_hoy": n("whatsapp", "error"),
        "telegram_enviados_hoy": n("telegram", "enviado"),
        "telegram_simulados_hoy": n("telegram", "simulado"),
        "telegram_omitidos_hoy": n("telegram", "omitido"),
        "telegram_errores_hoy": n("telegram", "error"),
        "llamadas_hoy": n("llamada", "enviado"),
        "llamadas_simuladas_hoy": n("llamada", "simulado"),
        "llamadas_omitidas_hoy": n("llamada", "omitido"),
        "llamadas_errores_hoy": n("llamada", "error"),
        "whatsapp_enviados_total": sum(v for (f, canal, e), v in c.items() if canal == "whatsapp" and e == "enviado"),
        "cuota_diaria": config.WHATSAPP_CUOTA_DIARIA or None,
        "whatsapp_restantes_hoy": (config.WHATSAPP_CUOTA_DIARIA - enviados_hoy) if config.WHATSAPP_CUOTA_DIARIA else None,
        "log": str(config.ENVIOS_LOG),
    }
