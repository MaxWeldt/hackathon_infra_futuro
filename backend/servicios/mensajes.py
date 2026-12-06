# DUEÑO: Benja — reemplazar mock por implementación real sin cambiar la firma
"""Textos del bot (Benja): cortos, chilenos, de 'usted', aptos para voz. Placeholders."""
# NOTA PARA BENJA (Lucas, rama fix/mensajes-semaforo): zarpe_confirmado era el placeholder y NO usaba el riesgo:
# el pescador recibía "Zarpe registrado..." sin semáforo (aunque se calculaba y se veía en el mapa). Ahora arma
# el texto real (semáforo 🟢🟡🔴, nombre, embarcación, tripulantes, vuelta, cada cuánto se le escribe), y
# pedir_checkin / recordatorio usan nombre y embarcación. Las firmas originales siguen sirviendo: se agregaron
# solo parámetros opcionales (nombre, embarcacion) que el núcleo pasa; sin ellos se buscan en la DB.
# Nunca se menciona si el pronóstico vino de un fixture. Cambia los textos a gusto, manteniendo esa info.
from backend import reloj

EMOJI = {"verde": "🟢", "amarillo": "🟡", "rojo": "🔴"}


def _num(x) -> str:
    """1.4 → '1,4'; 20.0 → '20' (se lee bien en voz alta)."""
    t = f"{float(x):.1f}".replace(".", ",")
    return t[:-2] if t.endswith(",0") else t


def _hhmm(ts) -> str:
    return reloj.a_local(ts).strftime("%H:%M") if ts else ""


def _cada(minutos: int | None) -> str:
    m = int(minutos or 120)
    if m % 60 == 0:
        return "cada hora" if m == 60 else f"cada {m // 60} horas"
    return f"cada {m} minutos"


def _nombres(viaje, nombre: str | None, embarcacion: str | None) -> tuple[str, str]:
    """Primer nombre del pescador y nombre de la embarcación (si no vienen, se buscan en la DB)."""
    if nombre is None or embarcacion is None:
        try:
            from sqlmodel import Session

            from backend import db
            from backend.models import Embarcacion, Pescador

            with Session(db.engine) as s:
                p = s.get(Pescador, viaje.pescador_id)
                e = s.get(Embarcacion, viaje.embarcacion_id)
                nombre = nombre if nombre is not None else (p.nombre if p else "")
                embarcacion = embarcacion if embarcacion is not None else (e.nombre if e else "")
        except Exception:  # noqa: BLE001
            nombre, embarcacion = nombre or "", embarcacion or ""
    return (nombre or "").split(" ")[0], (embarcacion or "").strip()


def _momento_peor(riesgo: dict) -> str | None:
    """'a las 12:00 sube el viento a 20 nudos y la ola a 1,4 metros' (valores de la hora peor)."""
    hora = riesgo.get("hora_peor")
    punto = next((p for p in riesgo.get("serie") or [] if str(p.get("ts", ""))[11:16] == hora), None) if hora else None
    rafaga = (punto or {}).get("rafaga_kn", riesgo.get("max_rafaga_kn"))
    ola = (punto or {}).get("ola_m", riesgo.get("max_ola_m"))
    if hora is None or rafaga is None or ola is None:
        return None
    return f"a las {hora} sube el viento a {round(float(rafaga))} nudos y la ola a {_num(ola)} metros"


def _razon(riesgo: dict) -> str:
    """Razón del servicio de riesgo sin su prefijo ("Ojo: ", "No salga: ") ni el punto final."""
    r = (riesgo.get("razon") or "").strip()
    for prefijo in ("Ojo: ", "No salga: "):
        if r.startswith(prefijo):
            r = r[len(prefijo):]
    return r.rstrip(".")


def linea_semaforo(riesgo: dict | None, eta: str) -> str:
    color = (riesgo or {}).get("semaforo")
    if not riesgo or color not in EMOJI or (riesgo.get("max_ola_m") is None and riesgo.get("max_rafaga_kn") is None):
        return "No tengo el pronóstico de su zona: salga con precaución."
    if color == "verde":
        return f"Condiciones buenas en su zona hasta las {eta}."
    momento = _momento_peor(riesgo) or _razon(riesgo)
    if color == "amarillo":
        hora = riesgo.get("hora_peor")
        cierre = "Si pueden, vuelvan antes." if not hora or hora in momento else f"Si pueden, vuelvan antes de las {hora}."
        return f"Ojo: {momento}. {cierre}"
    return (f"⚠️ Condiciones peligrosas en su zona: {momento}. Le recomendamos no salir o volver lo antes posible. "
            "La decisión es suya; vamos a estar atentos.")


def zarpe_confirmado(viaje, riesgo, nombre: str | None = None, embarcacion: str | None = None) -> str:
    """🟡 Zarpe registrado, José. Doña Rosa, 3 a bordo, vuelta a las 14:00.
    Ojo: a las 12:00 sube el viento a 20 nudos y la ola a 1,4 metros. Si pueden, vuelvan antes.
    Le escribiré cada 2 horas: responda OK."""
    nombre, embarcacion = _nombres(viaje, nombre, embarcacion)
    eta = _hhmm(viaje.eta_ts)
    emoji = EMOJI.get((riesgo or {}).get("semaforo"), "")
    saludo = f"Zarpe registrado, {nombre}." if nombre else "Zarpe registrado."
    datos = ", ".join(x for x in (embarcacion, f"{viaje.tripulantes} a bordo", f"vuelta a las {eta}" if eta else "") if x)
    return (f"{emoji} {saludo} {datos[0].upper() + datos[1:]}.".strip() + "\n"
            + linea_semaforo(riesgo, eta) + "\n"
            + f"Le escribiré {_cada(viaje.intervalo_checkin_min)}: responda OK.")


def pedir_dato_faltante(campo: str) -> str:
    return f"Me falta un dato: {campo}. ¿Me lo puede decir?"


def pedir_checkin(viaje, nombre: str | None = None, embarcacion: str | None = None) -> str:
    """¿Todo bien en la Doña Rosa, José? Responda OK o mande su ubicación."""
    nombre, embarcacion = _nombres(viaje, nombre, embarcacion)
    donde = f" en la {embarcacion}" if embarcacion else " por allá"
    return f"¿Todo bien{donde}{', ' + nombre if nombre else ''}? Responda OK o mande su ubicación."


def recordatorio(viaje, nombre: str | None = None, embarcacion: str | None = None) -> str:
    """José, no hemos sabido de la Doña Rosa. ¿Están bien? Responda OK o mande su ubicación."""
    nombre, embarcacion = _nombres(viaje, nombre, embarcacion)
    quien = f"de la {embarcacion}" if embarcacion else "de ustedes"
    return f"{nombre + ', no' if nombre else 'No'} hemos sabido {quien}. ¿Están bien? Responda OK o mande su ubicación."


def emergencia_instrucciones() -> str:
    return "Calma. Póngase el chaleco, manténganse juntos y junto al bote, y mande su ubicación."


def alerta_familia(viaje) -> str:
    return "No hemos podido contactar a su familiar en el mar. Ya avisamos a la caleta."


def alerta_sindicato(viaje, sar_url: str) -> str:
    return f"Alerta: embarcación sin contacto. Datos para búsqueda: {sar_url}"


def aviso_bote_cercano(viaje, pescador_alerta: str, embarcacion_alerta: str, distancia_mn: float,
                       motivo: str = "silencio") -> str:
    """Aviso (solo mensaje) a un pescador cercano cuando otra embarcación entra en alerta (ALERTA_CALETA).
    motivo: "emergencia" (la declararon por mensaje) o "silencio" (sin contacto)."""
    que = "declaró una emergencia" if motivo == "emergencia" else "está en alerta, sin contacto"
    emb = f"«{embarcacion_alerta}»" if embarcacion_alerta else "una embarcación"
    de = f" de {pescador_alerta}" if pescador_alerta else ""
    return (f"Aviso Pirigüín: la embarcación {emb}{de} {que}, cerca de "
            f"{viaje.zona_desc} (a unas {_num(distancia_mn)} millas de ustedes). Si la ven o saben algo, "
            "avisen por radio (canal 16) o a la Armada (137). No se expongan si las condiciones no son seguras.")


def bienvenida_regreso(viaje) -> str:
    return "Bienvenido de vuelta. Viaje cerrado."
