# DUEÑO: Lucas — parser de mensajes del pescador (contrato 8.2)
"""parsear(texto, caleta) → dict del contrato 8.2 (más 'millas', 'rumbo' y 'fuente', solo informativos).

1. Si VELUM_API_KEY, VELUM_BASE_URL y LLM_MODEL están configuradas, se consulta el LLM
   (API compatible con OpenAI, timeout de 8 s) y se valida el JSON con pydantic.
2. Si no está configurado, falla, tarda o devuelve algo inválido → fallback con regex.
3. Las millas y el rumbo se convierten a lat/lon EN CÓDIGO (1 mn = 1,852 km) desde la caleta.
4. Por seguridad, si el regex detecta palabras de emergencia se marca emergencia aunque el LLM no lo haga.
"""
import json
import logging
import math
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Literal

import httpx
from pydantic import BaseModel, Field, ValidationError, field_validator

from backend import config, reloj

log = logging.getLogger(__name__)

MN_KM = 1.852
KM_POR_GRADO_LAT = 111.32

FALTA_ETA = "hora de regreso"
FALTA_TRIPULANTES = "número de tripulantes"
FALTA_ZONA = "zona de pesca"


# ============================================================ zona horaria
def zona_horaria():
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo(config.ZONA_HORARIA)
    except Exception:  # noqa: BLE001  (sin tzdata: diciembre en Chile continental = UTC-3)
        return timezone(timedelta(hours=-3))


def ahora_local() -> datetime:
    return reloj.ahora().astimezone(zona_horaria())


def eta_a_datetime(eta_local: str, desde: datetime | None = None) -> datetime:
    """'18:00' → próxima ocurrencia de esa hora local (hoy o mañana), con zona horaria."""
    base = (desde or reloj.ahora()).astimezone(zona_horaria())
    h, m = (int(x) for x in eta_local.split(":"))
    eta = base.replace(hour=h, minute=m, second=0, microsecond=0)
    return eta if eta > base else eta + timedelta(days=1)


# ============================================================ geografía
RUMBOS = {
    "N": 0, "NE": 45, "E": 90, "SE": 135, "S": 180, "SO": 225, "O": 270, "NO": 315,
}
_RUMBO_PALABRAS = [  # más largas primero
    ("noroeste", "NO"), ("nor oeste", "NO"), ("nor-oeste", "NO"),
    ("noreste", "NE"), ("nor este", "NE"), ("nororiente", "NE"),
    ("suroeste", "SO"), ("sur oeste", "SO"), ("sudoeste", "SO"),
    ("sureste", "SE"), ("sur este", "SE"), ("sudeste", "SE"),
    ("norponiente", "NO"), ("surponiente", "SO"), ("suroriente", "SE"),
    ("oeste", "O"), ("poniente", "O"), ("este", "E"), ("oriente", "E"),
    ("norte", "N"), ("sur", "S"),
    ("nw", "NO"), ("sw", "SO"), ("ne", "NE"), ("se", "SE"), ("no", "NO"), ("so", "SO"),
    ("w", "O"), ("o", "O"), ("e", "E"), ("n", "N"), ("s", "S"),
]


def normalizar_rumbo(r: str | None) -> str | None:
    if not r:
        return None
    t = _sin_tildes(r).strip().lower()
    for palabra, codigo in _RUMBO_PALABRAS:
        if t == palabra:
            return codigo
    return None


def desplazar(lat: float, lon: float, millas: float, rumbo: str) -> tuple[float, float]:
    """Punto a `millas` náuticas de (lat, lon) en dirección `rumbo` (N, NE, …, NO)."""
    d_km = millas * MN_KM
    ang = math.radians(RUMBOS[rumbo])
    dlat = d_km * math.cos(ang) / KM_POR_GRADO_LAT
    dlon = d_km * math.sin(ang) / (KM_POR_GRADO_LAT * math.cos(math.radians(lat)))
    return round(lat + dlat, 5), round(lon + dlon, 5)


# ============================================================ regex (fallback)
NUMEROS = {
    "un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6,
    "siete": 7, "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12, "quince": 15, "veinte": 20,
}
_NUM = r"(\d{1,2}|" + "|".join(sorted(NUMEROS, key=len, reverse=True)) + r")"

EMERGENCIA = [
    r"auxilio", r"socorro", r"mayday", r"emergencia", r"hombre al agua",
    r"necesit\w* ayuda", r"pido ayuda", r"ayuda por favor", r"\bayud[ae]n(os|nos)?\b", r"^ayuda",
    r"se (nos )?cay[oó] (uno |alguien |un cabro |el \w+ )?al agua", r"cayo al agua",
    r"volc(amos|ado|o|aron|ados)", r"dimos vuelta", r"se (nos )?dio vuelta",
    r"hund(imos|iendo|e|io)", r"naufrag", r"(entra|entrando|hace|haciendo) agua",
    r"motor (muerto|malo|en panne)", r"(se nos |se )?(paro|murio|cago) el motor", r"sin motor",
    r"incendio", r"\bfuego\b", r"herido",
]
REGRESO = [
    r"\bllegu[eé]\b(?!\s+(a las|como|tipo|pa))", r"\bllegamos\b(?!\s+(a las|como|tipo|pa))", r"en tierra", r"ya (estoy|estamos) en (la caleta|el puerto|puerto|casa)",
    r"de vuelta en", r"estamos de vuelta", r"\bvolvimos\b", r"\bregresamos\b", r"\batracamos\b",
    r"\bdesembarcamos\b", r"recalamos",
]
ZARPE = [
    r"\bsalgo\b", r"\bsalimos\b", r"\bzarp", r"voy a salir", r"vamos a salir", r"saliendo",
    r"\bvuelvo\b", r"\bvolvemos\b", r"\bregreso a las\b", r"\bmillas?\b", r"a la (jibia|merluza|reineta|congrio|sierra|pesca)",
    r"calar", r"\bmn\b",
]
CHECKIN = [
    r"\bok\b", r"\boka?y?\b", r"todo bien", r"\bbien\b", r"sin novedad", r"tranquilo", r"aca estamos",
    r"aqui estamos", r"todo ok", r"de pana", r"\bfirme\b", r"\bvivos\b", r"\bjoya\b",
]

_HORA_RE = re.compile(
    r"(?:a\s+las?\s+|tipo\s+|como\s+a\s+las?\s+|antes\s+de\s+las?\s+|pa\s+las?\s+|para\s+las?\s+)?"
    r"\b(?P<h>\d{1,2}|" + "|".join(sorted(NUMEROS, key=len, reverse=True)) + r")"
    r"(?:\s*[:.h]\s*(?P<m>\d{2}))?"
    r"(?P<media>\s+y\s+media)?(?P<cuarto>\s+y\s+cuarto)?"
    r"\s*(?P<suf>hrs?\b|horas\b|am\b|pm\b|de la manana|de la madrugada|de la tarde|de la noche)?"
)
_PALABRAS_VUELTA = re.compile(r"(vuelvo|volvemos|volver|regreso|regresamos|de vuelta|llego|llegamos|recalo|recalamos|estar(e|emos) en)\W+(\w+\W+){0,3}$")
_PALABRAS_SALIDA = re.compile(r"(salgo|salimos|zarpo|zarpamos|saldre|saldremos|salir)\W+(\w+\W+){0,1}$")


def _sin_tildes(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


def _norm(t: str) -> str:
    return re.sub(r"\s+", " ", _sin_tildes(t).lower()).strip()


def _num(tok: str) -> int | None:
    if tok.isdigit():
        return int(tok)
    return NUMEROS.get(tok)


def _algun(patrones: list[str], t: str) -> bool:
    return any(re.search(p, t) for p in patrones)


def extraer_hora(t: str, ahora: datetime | None = None) -> str | None:
    """Hora de REGRESO en 'HH:MM' (24 h). Ignora la hora de salida ('salgo a las 5')."""
    ahora = ahora or ahora_local()
    candidatas = []
    for m in _HORA_RE.finditer(t):
        texto = m.group(0)
        h = _num(m.group("h"))
        tiene_marca = bool(m.group("m") or m.group("suf") or re.match(r"(a\s+las?|tipo|como|antes|pa\s|para)", texto))
        if h is None or not tiene_marca or h > 23:
            continue
        despues = t[m.end(): m.end() + 12]
        if re.match(r"\s*(millas?|mn|km|nudos|tripulantes|personas|cabros|horas? de)", despues) and not m.group("suf"):
            continue
        antes = t[max(0, m.start() - 40): m.start()]
        vuelta = bool(_PALABRAS_VUELTA.search(antes))
        if _PALABRAS_SALIDA.search(antes) and not vuelta:
            continue  # "salgo a las 5": es la hora de salida, no la de regreso
        minuto = int(m.group("m")) if m.group("m") else (30 if m.group("media") else 15 if m.group("cuarto") else 0)
        suf = m.group("suf") or ""
        if suf in ("pm", "de la tarde", "de la noche") and h < 12:
            h += 12
        elif suf in ("am", "de la manana", "de la madrugada"):
            h = 0 if h == 12 else h
        elif h <= 12 and not m.group("m"):
            # "a las 6" sin marca: la próxima ocurrencia de 6 o 18 desde ahora
            h_am, h_pm = h % 12, h % 12 + 12
            ref = ahora.hour + ahora.minute / 60
            h = h_am if h_am + minuto / 60 > ref else h_pm if h_pm + minuto / 60 > ref else h_am
        if minuto > 59:
            continue
        candidatas.append((vuelta, m.start(), f"{h:02d}:{minuto:02d}"))
    if not candidatas:
        return None
    con_vuelta = [c for c in candidatas if c[0]]
    return (con_vuelta or candidatas)[-1][2]


_NO_PERSONAS = r"(?!\s*(millas?|mn|km|nudos|horas?|hrs?|de la|y media|:|\.\d))"


def extraer_tripulantes(t: str) -> int | None:
    if re.search(r"\b(voy|salgo|ando|vamos) solo\b|\bsolo yo\b|\bsolito\b", t):
        return 1
    m = re.search(r"\b(vamos|somos|salimos|van|iremos|estamos|zarpamos)\s+(como\s+)?" + _NUM + r"\b" + _NO_PERSONAS, t)
    if m:
        return _num(m.group(3))
    m = re.search(r"\bcon\s+(otros\s+)?" + _NUM + r"\s+(mas|companeros|cabros|gallos|tripulantes)", t)
    if m:  # "con otros 2 cabros" = él + 2
        n = _num(m.group(2))
        return n + 1 if n is not None else None
    m = re.search(r"\b" + _NUM + r"\s+(tripulantes?|personas|pescadores|hombres|companeros|a bordo|cabros|gallos|weones)", t)
    if m:
        return _num(m.group(1))
    return None


_MILLAS_RE = re.compile(
    r"\b(?P<n>\d{1,3}(?:[.,]\d+)?|" + "|".join(sorted(NUMEROS, key=len, reverse=True)) + r")\s*"
    r"(?:millas?(?:\s+nauticas?)?|mn|mi)\b"
    r"(?:\s+(?:mar\s+adentro\s+)?(?:al|hacia\s+el|hacia|rumbo(?:\s+al)?|para\s+el|pal)?\s*(?P<r>"
    + "|".join(re.escape(p) for p, _ in _RUMBO_PALABRAS if len(p) > 2)
    + r"|nw|sw|ne|se|no|so|w|o|e|n|s)\b(?!\s+mas\b))?"  # "12 millas no más" no es rumbo NO
)


def extraer_zona(t: str) -> tuple[float | None, str | None, str | None]:
    """→ (millas, rumbo, zona_desc). Sin rumbo explícito se asume oeste (mar adentro en la costa chilena)."""
    m = _MILLAS_RE.search(t)
    if not m:
        return None, None, None
    n = m.group("n").replace(",", ".")
    millas = float(n) if n[0].isdigit() else float(NUMEROS[n])
    rumbo = normalizar_rumbo(m.group("r"))
    fin = t.find(",", m.end())
    desc = t[m.start(): fin if fin != -1 else len(t)].strip()[:80]
    return millas, rumbo or "O", desc


def parsear_regex(texto: str) -> dict:
    t = _norm(texto)
    es_emergencia = _algun(EMERGENCIA, t)
    millas, rumbo, zona_desc = extraer_zona(t)
    if es_emergencia:
        intencion = "emergencia"
    elif _algun(REGRESO, t):
        intencion = "regreso"
    elif _algun(ZARPE, t):
        intencion = "zarpe"
    elif _algun(CHECKIN, t):
        intencion = "checkin"
    else:
        intencion = "otro"
    return {
        "intencion": intencion,
        "zona_desc": zona_desc,
        "millas": millas,
        "rumbo": rumbo,
        "zona_lat": None,
        "zona_lon": None,
        "tripulantes": extraer_tripulantes(t),
        "eta_local": extraer_hora(t),
        "es_emergencia": es_emergencia,
    }


# ============================================================ LLM (Velum)
PROMPT = """Extrae del mensaje de un pescador artesanal chileno los campos del JSON.
Caleta de origen: {caleta} (lat {lat}, lon {lon}). Hora local actual: {hora}.
- intencion: "zarpe" (sale a pescar), "checkin" (avisa que está bien), "regreso" (llegó a tierra),
  "emergencia" o "otro".
- zona_desc: la zona tal como la dice (ej. "12 millas al oeste de Punta Tumbes") o null.
- millas: distancia en millas náuticas desde la caleta (número) o null. NO calcules lat/lon.
- rumbo: uno de N, NE, E, SE, S, SO, O, NO, o null.
- tripulantes: número de personas a bordo (incluido él) o null.
- eta_local: hora de REGRESO en formato HH:MM de 24 h (no la hora de salida), o null.
  "vuelvo a las 6" con la hora actual de la mañana es "18:00".
- faltantes: si es un zarpe y falta la hora de regreso, incluye "hora de regreso".
- es_emergencia: true ante cualquier señal de peligro (volcamiento, hombre al agua, hundimiento,
  auxilio, motor muerto con mal tiempo).
Responde SOLO JSON, sin texto extra:
{{"intencion": "...", "zona_desc": null, "millas": null, "rumbo": null, "tripulantes": null,
 "eta_local": null, "faltantes": [], "es_emergencia": false}}"""


class SalidaLLM(BaseModel):
    intencion: Literal["zarpe", "checkin", "regreso", "emergencia", "otro"]
    zona_desc: str | None = None
    millas: float | None = Field(default=None, ge=0, le=300)
    rumbo: str | None = None
    zona_lat: float | None = Field(default=None, ge=-90, le=90)
    zona_lon: float | None = Field(default=None, ge=-180, le=180)
    tripulantes: int | None = Field(default=None, ge=1, le=40)
    eta_local: str | None = None
    faltantes: list[str] = []
    es_emergencia: bool = False

    @field_validator("eta_local")
    @classmethod
    def _hhmm(cls, v):
        if v is None or v == "":
            return None
        m = re.fullmatch(r"(\d{1,2}):(\d{2})", v.strip())
        if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
            raise ValueError(f"eta_local inválida: {v!r}")
        return f"{int(m.group(1)):02d}:{m.group(2)}"

    @field_validator("rumbo")
    @classmethod
    def _rumbo(cls, v):
        return normalizar_rumbo(v) if v else None


def llm_configurado() -> bool:
    return bool(config.VELUM_API_KEY and config.VELUM_BASE_URL and config.LLM_MODEL)


def llamar_llm(system: str, user: str) -> str:
    """ÚNICO punto que conoce la API del proveedor (hoy: chat completions compatible con OpenAI).
    Si Velum resulta tener otra API, se cambia solo esta función. Devuelve el texto de la respuesta."""
    url = config.VELUM_BASE_URL.rstrip("/") + "/chat/completions"
    r = httpx.post(
        url,
        headers={"Authorization": f"Bearer {config.VELUM_API_KEY}"},
        json={
            "model": config.LLM_MODEL,
            "temperature": 0,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        },
        timeout=config.LLM_TIMEOUT_S,
    )
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


def _extraer_json(texto: str) -> dict:
    texto = re.sub(r"^```(json)?|```$", "", texto.strip(), flags=re.MULTILINE)
    ini, fin = texto.find("{"), texto.rfind("}")
    if ini == -1 or fin == -1:
        raise ValueError("la respuesta no trae JSON")
    return json.loads(texto[ini: fin + 1])


def parsear_llm(texto: str, caleta: dict) -> dict:
    system = PROMPT.format(
        caleta=caleta.get("nombre", "desconocida"), lat=caleta.get("lat"), lon=caleta.get("lon"),
        hora=ahora_local().strftime("%H:%M"),
    )
    salida = SalidaLLM.model_validate(_extraer_json(llamar_llm(system, texto)))
    return salida.model_dump()


# ============================================================ API pública
def parsear(texto: str, caleta: dict) -> dict:
    """Contrato 8.2. caleta = {"nombre", "lat", "lon"}. Nunca lanza excepción."""
    rx = parsear_regex(texto or "")
    datos, fuente = rx, "regex"
    if llm_configurado() and (texto or "").strip():
        try:
            datos = parsear_llm(texto, caleta)
            fuente = "llm"
            for k in ("zona_desc", "millas", "rumbo", "tripulantes", "eta_local"):  # el regex rellena huecos
                if datos.get(k) is None and rx.get(k) is not None:
                    datos[k] = rx[k]
        except (httpx.HTTPError, ValidationError, ValueError, KeyError, IndexError, TypeError) as e:
            log.warning("LLM falló, uso regex: %r", e)
            print(f"[parser] LLM falló ({type(e).__name__}), uso regex")

    es_emergencia = bool(datos.get("es_emergencia")) or rx["es_emergencia"]  # seguridad: basta con uno
    intencion = "emergencia" if es_emergencia else datos["intencion"]

    # Millas y rumbo → lat/lon en código, desde la caleta
    lat, lon = datos.get("zona_lat"), datos.get("zona_lon")
    millas, rumbo = datos.get("millas"), datos.get("rumbo")
    if millas is not None and caleta.get("lat") is not None:
        rumbo = rumbo or "O"
        lat, lon = desplazar(caleta["lat"], caleta["lon"], millas, rumbo)

    faltantes: list[str] = []
    if intencion == "zarpe":
        if not datos.get("eta_local"):
            faltantes.append(FALTA_ETA)
        if lat is None or lon is None:
            faltantes.append(FALTA_ZONA)
        if not datos.get("tripulantes"):
            faltantes.append(FALTA_TRIPULANTES)

    return {
        "intencion": intencion,
        "zona_desc": datos.get("zona_desc"),
        "zona_lat": lat,
        "zona_lon": lon,
        "tripulantes": datos.get("tripulantes"),
        "eta_local": datos.get("eta_local"),
        "faltantes": faltantes,
        "es_emergencia": es_emergencia,
        # informativos (no son parte del contrato 8.2)
        "millas": millas,
        "rumbo": rumbo,
        "fuente": fuente,
    }
