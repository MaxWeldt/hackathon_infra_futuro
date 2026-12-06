# DUEÑO: Lucas — configuración central (cargada desde .env)
import hashlib
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# Nombre visible del producto. Solo en textos visibles; los identificadores de código van en ASCII.
NOMBRE_PRODUCTO = "Pirigüín"

RAIZ = Path(__file__).resolve().parent.parent

# MODO_PILOTO=true → piloto real en Tongoy: reloj real, pescadores reales por Telegram, contactos de
# emergencia reemplazados por PILOTO_CONTACTOS (ver bloque "MODO PILOTO" al final y docs/piloto.md).
MODO_PILOTO = os.getenv("MODO_PILOTO", "false").strip().lower() == "true"
MODO = "piloto" if MODO_PILOTO else "demo"

DEMO_MODE = os.getenv("DEMO_MODE", "true").lower() == "true"
DEMO_SPEED = float(os.getenv("DEMO_SPEED", "60"))
# Cada modo tiene su base por defecto: el piloto nunca pisa la demo (ni la demo al piloto).
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    f"sqlite:///{(RAIZ / ('piriguin_piloto.db' if MODO_PILOTO else 'piriguin.db')).as_posix()}",
)
BACKUPS_DIR = Path(os.getenv("BACKUPS_DIR", str(RAIZ / "backups")))
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "http://localhost:8000")
# Dashboard compilado (npm run build en dashboard/): el backend lo sirve en "/" si existe
DASHBOARD_DIST = Path(os.getenv("DASHBOARD_DIST", str(Path(__file__).resolve().parent.parent / "dashboard" / "dist")))

# Canal de mensajes con el pescador: "whatsapp" (Twilio) o "telegram" (bot). Las llamadas no cambian.
CANAL = os.getenv("CANAL", "whatsapp").strip().lower()
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
# Secreto que Telegram manda en cada update (X-Telegram-Bot-Api-Secret-Token). Si no se define,
# se deriva del token (el mismo en el script que registra el webhook y en el servidor).
TELEGRAM_WEBHOOK_SECRET = os.getenv("TELEGRAM_WEBHOOK_SECRET", "") or (
    hashlib.sha256(TELEGRAM_BOT_TOKEN.encode()).hexdigest()[:32] if TELEGRAM_BOT_TOKEN else ""
)

TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID", "")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "")
TWILIO_WHATSAPP_FROM = os.getenv("TWILIO_WHATSAPP_FROM", "whatsapp:+14155238886")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")

ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY", "")
ELEVENLABS_AGENT_ID = os.getenv("ELEVENLABS_AGENT_ID", "")
ELEVENLABS_PHONE_NUMBER_ID = os.getenv("ELEVENLABS_PHONE_NUMBER_ID", "")
ELEVENLABS_VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID", "")

VELUM_API_KEY = os.getenv("VELUM_API_KEY", "")
VELUM_BASE_URL = os.getenv("VELUM_BASE_URL", "")
LLM_MODEL = os.getenv("LLM_MODEL", "")
LLM_TIMEOUT_S = 8

# Caleta principal (por nombre, como en el seed): ahí se inscriben los pescadores nuevos y es el origen
# por defecto del parser cuando el pescador no tiene caleta.
CALETA_PRINCIPAL = os.getenv("CALETA_PRINCIPAL", "Caleta Tongoy")

# Zona horaria para interpretar horas dichas por el pescador ("vuelvo a las 6")
ZONA_HORARIA = os.getenv("ZONA_HORARIA", "America/Santiago")

FIRECRAWL_API_KEY = os.getenv("FIRECRAWL_API_KEY", "")

# Sindicato / caleta que recibe el Paquete SAR al pasar a ALERTA_SAR (E.164, ej. +569XXXXXXXX).
# En la demo es el teléfono de un integrante del equipo. NUNCA un número de emergencia real (137, 133...).
TELEFONO_SINDICATO = os.getenv("TELEFONO_SINDICATO", "")

# Tiempos de escalamiento, en MINUTOS SIMULADOS (PLAN.md sección 4)
INTERVALO_CHECKIN_MIN_DEFAULT = 120  # EN_MAR: cada cuánto se pide check-in
GRACIA_CHECKIN_MIN = 20  # EN_MAR: check-in pedido sin respuesta → ATRASADO
GRACIA_ETA_MIN = 30  # EN_MAR: eta + esto vencida → ATRASADO
ATRASADO_A_LLAMADA_MIN = 15  # ATRASADO sin respuesta → LLAMANDO
ESPERA_RESULTADO_LLAMADA_MIN = 10  # LLAMANDO sin resultado → ALERTA_CALETA
ALERTA_CALETA_A_SAR_MIN = 30  # ALERTA_CALETA → ALERTA_SAR

# Scheduler
TICK_SEGUNDOS = 2  # segundos REALES entre ticks
SCHEDULER_ACTIVO = os.getenv("SCHEDULER_ACTIVO", "true").lower() == "true"

# Umbrales de riesgo PROVISORIOS (calibrables por Capitanía)
OLA_ROJO_M = 3.0
RAFAGA_ROJO_KN = 30
OLA_AMARILLO_M = 2.0
RAFAGA_AMARILLO_KN = 20

def normalizar_telefono(tel: str | None) -> str:
    """Siempre E.164 con "+": 'whatsapp:+56 9 1234 5678', 'whatsapp: 56912345678', ' 56912345678' → '+56912345678'.

    Un "+" perdido es común: en un formulario sin codificar (curl -d "From=whatsapp:+569...") el "+" llega
    como espacio. Sin dígitos → "" (teléfono vacío)."""
    t = (tel or "").strip()
    if t.lower().startswith("whatsapp:"):
        t = t[len("whatsapp:"):]
    digitos = "".join(c for c in t if c.isdigit())
    return f"+{digitos}" if digitos else ""


# Lista blanca: fuera de ella no se envía nada (E.164). En .env: TELEFONOS_PERMITIDOS=+569...,+569...
TELEFONOS_PERMITIDOS: list[str] = [
    n for n in (normalizar_telefono(x) for x in os.getenv("TELEFONOS_PERMITIDOS", "").split(",")) if n
]

# ---- Cuota de WhatsApp (sandbox "Try out WhatsApp" de Twilio: un solo celular conectado) ----
# WHATSAPP_REAL=false → los WhatsApp solo se imprimen (desarrollo, no gasta cuota).
# WHATSAPP_REAL=true  → se envían SOLO a WHATSAPP_DESTINO_DEMO; a otros números se omiten (evento "whatsapp_omitido").
# Los contactos que no son el destino demo reciben LLAMADA en vez de WhatsApp (ver servicios/envios.py).
WHATSAPP_REAL = os.getenv("WHATSAPP_REAL", "false").lower() == "true"
WHATSAPP_DESTINO_DEMO = normalizar_telefono(os.getenv("WHATSAPP_DESTINO_DEMO", ""))
WHATSAPP_CUOTA_DIARIA = int(os.getenv("WHATSAPP_CUOTA_DIARIA", "0") or 0)  # 0 = desconocida (no calcula "quedan")
# LLAMADAS_REALES=false → las llamadas solo se imprimen (y la máquina asume "no contestó" al vencer la espera).
# LLAMADAS_REALES=true  → llamadas reales, solo a TELEFONOS_PERMITIDOS.
LLAMADAS_REALES = os.getenv("LLAMADAS_REALES", "false").lower() == "true"
NOTA_DE_VOZ = os.getenv("NOTA_DE_VOZ", "false").lower() == "true"  # false: al pescador solo texto (1 mensaje, no 2)
ENVIOS_LOG = Path(os.getenv("ENVIOS_LOG", str(Path(__file__).resolve().parent.parent / "logs" / "envios.log")))

if WHATSAPP_DESTINO_DEMO and WHATSAPP_DESTINO_DEMO not in TELEFONOS_PERMITIDOS:
    TELEFONOS_PERMITIDOS.append(WHATSAPP_DESTINO_DEMO)  # el destino demo está permitido por definición
NUMEROS_PERMITIDOS: set[str] = set(TELEFONOS_PERMITIDOS)  # alias (set) para chequear con `in`

# ---- MODO PILOTO -------------------------------------------------------------------------------------
# PILOTO_CONTACTOS: celulares DEL EQUIPO (E.164, separados por comas). En piloto reemplazan a los contactos
# de emergencia de TODOS los pescadores al alertar, y el primero es el sindicato. Nunca se molesta a una
# familia real. Las llamadas solo van a esta lista o al propio pescador (si PILOTO_LLAMAR_PESCADOR=true).
PILOTO_CONTACTOS: list[str] = [
    n for n in (normalizar_telefono(x) for x in os.getenv("PILOTO_CONTACTOS", "").split(",")) if n
]
PILOTO_LLAMAR_PESCADOR = os.getenv("PILOTO_LLAMAR_PESCADOR", "true").strip().lower() == "true"
if MODO_PILOTO:
    DEMO_SPEED = 1.0  # reloj real (hora de Chile)
    INTERVALO_CHECKIN_MIN_DEFAULT = 120  # minutos reales
    GRACIA_CHECKIN_MIN = 45
    GRACIA_ETA_MIN = 60
    TELEFONO_SINDICATO = PILOTO_CONTACTOS[0] if PILOTO_CONTACTOS else ""

# ---- Aviso a botes cercanos (al pasar a ALERTA_SAR) -------------------------------------------------
# Solo MENSAJE (nunca llamada), por el canal activo, a pescadores con viaje activo a ≤ RADIO_AVISO_BOTES_MN
# millas náuticas de la última posición de la embarcación en alerta y que estén en TELEFONOS_PERMITIDOS.
# Los viajes fantasma se listan (mapa) pero nunca reciben mensajes. En MODO_PILOTO queda SIEMPRE apagado
# (nunca se alerta a pescadores reales), aunque el .env diga true (viajes.py lo vuelve a revisar al enviar).
AVISO_BOTES_CERCANOS_PEDIDO = os.getenv("AVISO_BOTES_CERCANOS", "false").strip().lower() == "true"
AVISO_BOTES_CERCANOS = AVISO_BOTES_CERCANOS_PEDIDO and not MODO_PILOTO
RADIO_AVISO_BOTES_MN = float(os.getenv("RADIO_AVISO_BOTES_MN", "10") or 10)

# Coeficientes de abatimiento "leeway" (fracción de la velocidad del viento a 10 m).
# PLACEHOLDERS: validar con IAMSAR / OpenDrift Leeway (Rafa).
LEEWAY_ALPHA = {
    "persona": 0.011,
    "bote_volcado": 0.020,
    "bote": 0.035,
}
