# DUEÑO: Lucas — Paquete SAR (context.md 6.4, PLAN.md T-L7)
"""paquete_sar(viaje_id) → dict con todo lo que necesita quien llama al 137, más "texto" para leerlo por teléfono.

Todas las horas van en hora de Chile (config.ZONA_HORARIA). Coordenadas en grados decimales [lat, lon]
y, en el texto, en grados y minutos (como se dictan por radio/teléfono).
"""
import json
from datetime import datetime

from sqlmodel import Session, select

from backend import config, reloj
from backend.models import Embarcacion, Estado, Evento, Pescador, Viaje
from backend.servicios import viajes

_DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


# ------------------------------------------------------------------ formato
def _iso(dt: datetime | None) -> str | None:
    return reloj.a_local(dt).isoformat(timespec="minutes") if dt else None


def _hora(dt: datetime | None) -> str:
    """'las 18:05 del sábado 05/12'"""
    if dt is None:
        return "sin dato"
    d = reloj.a_local(dt)
    return f"las {d:%H:%M} del {_DIAS[d.weekday()]} {d:%d/%m}"


def _gm(valor: float, pos: str, neg: str) -> str:
    """-36.6402 → 36° 38,4' S"""
    g = int(abs(valor))
    m = (abs(valor) - g) * 60
    return f"{g}° {m:.1f}'".replace(".", ",") + f" {neg if valor < 0 else pos}"


def coord_texto(lat: float | None, lon: float | None) -> str:
    if lat is None or lon is None:
        return "sin dato"
    return f"{_gm(lat, 'N', 'S')}, {_gm(lon, 'E', 'O')}"


def _parse_ts(v) -> datetime | None:
    if isinstance(v, datetime):
        return v
    try:
        return datetime.fromisoformat(str(v))
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------ paquete
def paquete_sar(viaje_id: int, s: Session) -> dict | None:
    v = s.get(Viaje, viaje_id)
    if v is None:
        return None
    emb = s.get(Embarcacion, v.embarcacion_id)
    pes = s.get(Pescador, v.pescador_id)
    caleta = viajes.caleta_de(s, v)
    eventos = s.exec(select(Evento).where(Evento.viaje_id == viaje_id).order_by(Evento.ts, Evento.id)).all()

    checkins = [
        {
            "ts": _iso(e.ts),
            "lat": e.detalle_json.get("lat"),
            "lon": e.detalle_json.get("lon"),
            "texto": e.detalle_json.get("texto") or "",
        }
        for e in eventos
        if e.tipo == "checkin"
    ]

    deriva = None
    if v.deriva_json:
        d = json.loads(v.deriva_json)
        deriva = {
            "t0": _iso(reloj.aware(_parse_ts(d.get("t0")))) if d.get("t0") else None,
            "resultados": [
                {
                    "horas": r["horas"],
                    "centro": r["centro"],
                    "poligono_50": r.get("poligono_50", []),
                    "poligono_90": r.get("poligono_90", []),
                }
                for r in d.get("resultados", [])
            ],
        }

    if v.ultima_lat is not None and v.ultima_lon is not None:
        ultima = {"lat": v.ultima_lat, "lon": v.ultima_lon, "ts": _iso(v.ultima_pos_ts), "fuente": "informada"}
    else:
        ultima = {"lat": v.zona_lat, "lon": v.zona_lon, "ts": None, "fuente": "zona declarada (sin posición informada)"}

    estado = v.estado.value if isinstance(v.estado, Estado) else v.estado
    p = {
        "producto": config.NOMBRE_PRODUCTO,
        "viaje_id": v.id,
        "estado": estado,
        "generado": _iso(reloj.ahora()),
        "zona_horaria": config.ZONA_HORARIA,
        "sar_url": viajes.sar_url_de(v.id),
        "embarcacion": {
            "nombre": emb.nombre if emb else None,
            "matricula": emb.matricula if emb else None,
            "eslora_m": emb.eslora_m if emb else None,
            "color": emb.color if emb else None,
        },
        "tripulantes": v.tripulantes,
        "patron": {"nombre": pes.nombre, "telefono": pes.telefono_e164} if pes else None,
        "caleta": {
            "nombre": caleta.nombre, "capitania": caleta.capitania, "lat": caleta.lat, "lon": caleta.lon,
        } if caleta else None,
        "zarpe": _iso(v.salida_ts),
        "eta": _iso(v.eta_ts),
        "zona_declarada": {"descripcion": v.zona_desc, "lat": v.zona_lat, "lon": v.zona_lon},
        "ultima_posicion": ultima,
        "ultimo_contacto": _iso(v.ultimo_contacto_ts),
        "checkins": checkins,
        "riesgo": {"semaforo": v.semaforo, "razon": v.semaforo_razon},
        "deriva": deriva,
        "contactos": (pes.contactos_emergencia or []) if pes else [],
    }
    p["texto"] = texto_sar(p, v, caleta)
    return p


def texto_sar(p: dict, v: Viaje, caleta) -> str:
    """Texto corto, para leerlo en voz alta por teléfono."""
    e = p["embarcacion"]
    lineas = [f"PAQUETE SAR — {config.NOMBRE_PRODUCTO}. Viaje {p['viaje_id']}, estado {p['estado']}."]
    detalles = ", ".join(
        x for x in [
            f"matrícula {e['matricula']}" if e["matricula"] else "",
            f"eslora {e['eslora_m']:g} metros".replace(".", ",") if e["eslora_m"] else "",
            f"color {e['color']}" if e["color"] else "",
        ] if x
    )
    lineas.append(f"Embarcación «{e['nombre']}»" + (f", {detalles}." if detalles else "."))
    patron = p["patron"]
    lineas.append(
        f"A bordo: {p['tripulantes']} persona{'s' if p['tripulantes'] != 1 else ''}."
        + (f" Patrón: {patron['nombre']}, teléfono {patron['telefono']}." if patron else "")
    )
    if caleta:
        lineas.append(f"Zarpó de {caleta.nombre} (Capitanía de {caleta.capitania}) a {_hora(v.salida_ts)}.")
    lineas.append(f"Zona declarada: {v.zona_desc} ({coord_texto(v.zona_lat, v.zona_lon)}).")
    lineas.append(f"Regreso estimado: {_hora(v.eta_ts)}.")
    u = p["ultima_posicion"]
    if u["ts"]:
        lineas.append(f"Última posición: {coord_texto(u['lat'], u['lon'])}, a {_hora(v.ultima_pos_ts)}.")
    else:
        lineas.append("Sin posición informada: usar la zona declarada.")
    lineas.append(f"Último contacto: {_hora(v.ultimo_contacto_ts)}.")
    if p["checkins"]:
        horas = ", ".join(reloj.a_local(datetime.fromisoformat(c["ts"])).strftime("%H:%M") for c in p["checkins"])
        lineas.append(f"Check-ins: {horas}.")
    if v.semaforo:
        lineas.append(f"Riesgo al zarpar: {v.semaforo}. {v.semaforo_razon or ''}".strip())
    if p["deriva"]:
        partes = [
            f"a {r['horas']} hora{'s' if r['horas'] != 1 else ''}, centro {coord_texto(*r['centro'])}"
            for r in p["deriva"]["resultados"]
        ]
        lineas.append("Zona de búsqueda estimada por deriva: " + "; ".join(partes) + ".")
    for c in p["contactos"]:
        lineas.append(f"Contacto: {c.get('nombre')} ({c.get('relacion', '')}), {c.get('telefono')}.")
    lineas.append(f"Generado a {_hora(reloj.ahora())}, hora de Chile.")
    return "\n".join(lineas)
