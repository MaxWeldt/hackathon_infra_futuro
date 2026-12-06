# DUEÑO: Lucas — checklist antes de la demo (GET /api/demo/preflight)
"""Revisa que todo esté listo SIN enviar mensajes ni hacer llamadas.

Cada check: {"check", "estado": ✅|❌|⚠️, "ok", "bloqueante", "detalle"}.
- ❌ en un check bloqueante → "listo": false (la demo va a fallar).
- ⚠️ = funciona, pero en modo degradado (simulado, fixture, regex...).
Los checks de red (Open-Meteo, PUBLIC_BASE_URL y ElevenLabs, este último solo GET) corren en paralelo,
con 5 s de timeout por pedido.
"""
import os
import time
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

import httpx
from sqlalchemy import func
from sqlmodel import Session, select

from backend import config, db, reloj
from backend.models import ESTADOS_ACTIVOS, Caleta, Pescador, Viaje
from backend.servicios import agentes, cuota, externos, parser_llm, scheduler, telegram, transcripcion

OK, FALLA, AVISO = "✅", "❌", "⚠️"
TIMEOUT_RED_S = 5
FIXTURES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fixtures")
GROQ_MODELOS_URL = "https://api.groq.com/openai/v1/models"
MARINE_URL = "https://marine-api.open-meteo.com/v1/marine"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"


def _http_get(url: str, **kwargs) -> httpx.Response:  # punto único de red (los tests lo reemplazan)
    return httpx.get(url, timeout=TIMEOUT_RED_S, **kwargs)


def _check(nombre: str, estado: str, detalle: str, bloqueante: bool = True) -> dict:
    return {"check": nombre, "estado": estado, "ok": estado != FALLA, "bloqueante": bloqueante, "detalle": detalle}


def _faltan(*nombres_valores) -> list[str]:
    return [n for n, v in nombres_valores if not v]


# ------------------------------------------------------------------ checks
def check_db() -> dict:
    try:
        with Session(db.engine) as s:
            caletas = s.exec(select(func.count()).select_from(Caleta)).one()
            viajes = s.exec(select(func.count()).select_from(Viaje)).one()
            activos = s.exec(select(func.count()).select_from(Viaje).where(Viaje.estado.in_(ESTADOS_ACTIVOS))).one()
            pescadores = s.exec(select(func.count()).select_from(Pescador)).one()
        if not caletas:
            arreglo = "reinicie el servidor (siembra las caletas)" if config.MODO_PILOTO else "haga POST /api/demo/reset"
            return _check("Base de datos", FALLA, f"Sin caletas: {arreglo}")
        return _check("Base de datos", OK, f"{db.engine.url.database or db.engine.url} · {caletas} caletas, "
                                           f"{pescadores} pescadores, {viajes} viajes ({activos} activos)")
    except Exception as e:  # noqa: BLE001
        return _check("Base de datos", FALLA, f"No responde: {e!r}")


def check_scheduler() -> dict:
    if not config.SCHEDULER_ACTIVO:
        return _check("Scheduler", FALLA, "SCHEDULER_ACTIVO=false: nadie escala los viajes")
    est = scheduler.ESTADO
    if not est["corriendo"] or est["ultimo_tick"] is None:
        return _check("Scheduler", FALLA, "La tarea de fondo no está corriendo")
    hace = time.time() - est["ultimo_tick"]
    limite = max(3 * config.TICK_SEGUNDOS, 10)
    if hace > limite:
        return _check("Scheduler", FALLA, f"Último tick hace {hace:.0f} s (¿colgado?)")
    if est["ultimo_error"]:
        return _check("Scheduler", AVISO, f"Corre, pero el último tick falló: {est['ultimo_error']}", bloqueante=False)
    return _check("Scheduler", OK, f"Corriendo: {est['ticks']} ticks, último hace {hace:.1f} s")


def check_modo() -> dict:
    """DEMO o PILOTO. En piloto el canal tiene que ser Telegram (los pescadores reales están ahí)."""
    if not config.MODO_PILOTO:
        return _check("Modo", OK, "DEMO (reloj simulado, datos de demo). Piloto: MODO_PILOTO=true", bloqueante=False)
    detalle = (f"PILOTO (Tongoy) · check-in cada {config.INTERVALO_CHECKIN_MIN_DEFAULT} min, gracia "
               f"{config.GRACIA_CHECKIN_MIN} min, ETA + {config.GRACIA_ETA_MIN} min · controles de demo deshabilitados")
    if config.CANAL != "telegram":
        return _check("Modo", FALLA, detalle + f" · CANAL={config.CANAL}: en el piloto debe ser telegram")
    return _check("Modo", OK, detalle)


def check_piloto_contactos() -> dict:
    """Piloto: PILOTO_CONTACTOS definido y TODO en la lista blanca (si no, nadie recibe la alerta)."""
    if not config.MODO_PILOTO:
        return _check("Contactos del piloto", OK, "No aplica (modo demo)", bloqueante=False)
    if not config.PILOTO_CONTACTOS:
        return _check("Contactos del piloto", FALLA, "PILOTO_CONTACTOS vacío: las alertas no llegarían a nadie")
    fuera = [t for t in config.PILOTO_CONTACTOS if t not in config.TELEFONOS_PERMITIDOS]
    if fuera:
        return _check("Contactos del piloto", FALLA, f"No están en TELEFONOS_PERMITIDOS: {', '.join(fuera)}")
    pescador = "se llama al pescador" if config.PILOTO_LLAMAR_PESCADOR else "NO se llama al pescador"
    return _check("Contactos del piloto", OK,
                  f"{len(config.PILOTO_CONTACTOS)} del equipo, todos en la lista blanca: {', '.join(config.PILOTO_CONTACTOS)}"
                  f" · sindicato = {config.TELEFONO_SINDICATO} · {pescador} (PILOTO_LLAMAR_PESCADOR)")


def check_transcripcion() -> dict:
    """Notas de voz: siempre Groq Whisper (demo y piloto). Valida la clave (solo GET)."""
    if not config.GROQ_API_KEY:
        return _check("Transcripción de audio", FALLA, "Falta GROQ_API_KEY: las notas de voz no se pueden transcribir")
    try:
        r = _http_get(GROQ_MODELOS_URL, headers={"Authorization": f"Bearer {config.GROQ_API_KEY}"})
    except Exception as e:  # noqa: BLE001
        return _check("Transcripción de audio", AVISO, f"Groq no responde ({type(e).__name__})", bloqueante=False)
    if r.status_code in (401, 403):
        return _check("Transcripción de audio", FALLA, f"GROQ_API_KEY rechazada ({r.status_code})")
    if r.status_code != 200:
        return _check("Transcripción de audio", AVISO, f"Groq respondió {r.status_code}", bloqueante=False)
    modelos = {m.get("id") for m in (r.json().get("data") or [])}
    if transcripcion.MODELO not in modelos:
        return _check("Transcripción de audio", AVISO, f"Groq sin {transcripcion.MODELO}", bloqueante=False)
    return _check("Transcripción de audio", OK, f"Groq {transcripcion.MODELO} (español)")


def check_reloj() -> dict:
    ahora = reloj.a_local(reloj.ahora())
    if config.MODO_PILOTO:
        desfase = abs((reloj.ahora() - datetime.now(timezone.utc)).total_seconds())
        if config.DEMO_SPEED != 1 or desfase > 60:
            return _check("Reloj", FALLA, f"Piloto con reloj NO real: DEMO_SPEED={config.DEMO_SPEED:g}, "
                                          f"desfase {desfase:.0f} s. Reinicie el servidor")
        return _check("Reloj", OK, f"Hora real: {ahora:%H:%M:%S del %d/%m} (hora de Chile)")
    return _check(
        "Reloj simulado", OK,
        f"{ahora:%H:%M del %d/%m} (hora de Chile) · DEMO_SPEED={config.DEMO_SPEED:g} "
        f"(1 min real = {config.DEMO_SPEED:g} min simulados)",
    )


def check_whatsapp() -> dict:
    if not config.WHATSAPP_REAL:
        return _check("WhatsApp", AVISO, "WHATSAPP_REAL=false: los mensajes solo se imprimen", bloqueante=False)
    if not config.WHATSAPP_DESTINO_DEMO:
        return _check("WhatsApp", FALLA, "WHATSAPP_REAL=true pero falta WHATSAPP_DESTINO_DEMO")
    return _check("WhatsApp", OK, f"Real, solo a {config.WHATSAPP_DESTINO_DEMO}")


def check_canal() -> dict:
    """Canal activo con el pescador: WhatsApp (config y destino) o Telegram (getMe + webhook, solo lectura)."""
    if config.CANAL == "telegram":
        return check_telegram()
    if config.CANAL != "whatsapp":
        return _check("Canal", FALLA, f"CANAL={config.CANAL!r} no existe (whatsapp | telegram)")
    return check_whatsapp()


def check_telegram() -> dict:
    nombre = "Canal Telegram"
    if not config.TELEGRAM_BOT_TOKEN:
        return _check(nombre, FALLA, "CANAL=telegram pero falta TELEGRAM_BOT_TOKEN (créelo con @BotFather)")
    base = f"{telegram.API}/bot{config.TELEGRAM_BOT_TOKEN}"
    try:
        me = _http_get(f"{base}/getMe").json()
        if not me.get("ok"):
            return _check(nombre, FALLA, f"getMe falló: {me.get('error_code')} {me.get('description')} (¿token correcto?)")
        info = (_http_get(f"{base}/getWebhookInfo").json() or {}).get("result") or {}
    except Exception as e:  # noqa: BLE001
        return _check(nombre, FALLA, f"Telegram no responde: {telegram.sin_token(repr(e))[:160]}")
    bot = f"@{me['result'].get('username')}"
    esperado = telegram.url_webhook()
    if info.get("url") != esperado:
        return _check(nombre, FALLA, f"{bot}: el webhook apunta a {info.get('url') or '(ninguno)'} y debe ser {esperado}"
                                     " → python scripts/telegram_set_webhook.py")
    with Session(db.engine) as s:
        vinculados = s.exec(select(Pescador.nombre).where(Pescador.telegram_chat_id.is_not(None))).all()
    detalle = f"{bot} · webhook ok · pescadores vinculados: {', '.join(vinculados) or 'ninguno (falta /start)'}"
    if info.get("last_error_message"):
        detalle += f" · último error de entrega: {info['last_error_message']}"
    if vinculados and not info.get("last_error_message"):
        return _check(nombre, OK, detalle)
    return _check(nombre, AVISO, detalle, bloqueante=False)  # funciona, pero nadie hizo /start o hubo errores


def check_llamadas() -> dict:
    if not config.LLAMADAS_REALES:
        return _check("Llamadas", AVISO, "LLAMADAS_REALES=false: se imprimen y se asume 'no contestó'", bloqueante=False)
    if not config.TELEFONOS_PERMITIDOS:
        return _check("Llamadas", FALLA, "LLAMADAS_REALES=true pero TELEFONOS_PERMITIDOS está vacío")
    return _check("Llamadas", OK, f"Reales, a {len(config.TELEFONOS_PERMITIDOS)} números permitidos")


def check_aviso_botes() -> dict:
    """Aviso a botes cercanos (al entrar a ALERTA_CALETA): solo mensaje, solo lista blanca, nunca en piloto. No bloquea."""
    nombre = "Aviso a botes cercanos"
    if config.MODO_PILOTO:
        extra = " (el .env pide true: se ignora)" if config.AVISO_BOTES_CERCANOS_PEDIDO else ""
        return _check(nombre, OK, f"DESACTIVADO siempre en MODO_PILOTO: nunca se alerta a pescadores reales{extra}",
                      bloqueante=False)
    if not config.AVISO_BOTES_CERCANOS:
        return _check(nombre, OK, "Desactivado (AVISO_BOTES_CERCANOS=false)", bloqueante=False)
    detalle = (f"ACTIVO · al entrar a ALERTA_CALETA (una vez por alerta), mensaje por {config.CANAL} (sin llamadas) "
               f"a viajes activos a "
               f"≤ {config.RADIO_AVISO_BOTES_MN:g} mn de la última posición, solo TELEFONOS_PERMITIDOS "
               f"({len(config.TELEFONOS_PERMITIDOS)}); los viajes fantasma nunca reciben mensajes")
    if not config.TELEFONOS_PERMITIDOS:
        return _check(nombre, AVISO, detalle + " · TELEFONOS_PERMITIDOS vacío: no se avisará a nadie", bloqueante=False)
    return _check(nombre, OK, detalle, bloqueante=False)


def check_twilio() -> dict:
    if config.CANAL != "whatsapp":
        return _check("Credenciales Twilio", OK, f"No se usan para mensajes (CANAL={config.CANAL})", bloqueante=False)
    faltan = _faltan(("TWILIO_ACCOUNT_SID", config.TWILIO_ACCOUNT_SID), ("TWILIO_AUTH_TOKEN", config.TWILIO_AUTH_TOKEN))
    if not config.TWILIO_WHATSAPP_FROM.startswith("whatsapp:+"):
        faltan.append("TWILIO_WHATSAPP_FROM (formato whatsapp:+E164)")
    if not faltan:
        return _check("Credenciales Twilio", OK, "SID, token y número de WhatsApp presentes")
    return _check("Credenciales Twilio", FALLA if config.WHATSAPP_REAL else AVISO, "Faltan: " + ", ".join(faltan),
                  bloqueante=config.WHATSAPP_REAL)


ELEVENLABS_API = "https://api.elevenlabs.io"


def check_elevenlabs() -> dict:
    """Credenciales presentes y, en modo lectura (solo GET), que funcionen: permiso de convai en la clave,
    phone number existente (Twilio, outbound, con agente asignado) y los dos agentes."""
    faltan = _faltan(
        ("ELEVENLABS_API_KEY", config.ELEVENLABS_API_KEY),
        ("ELEVENLABS_AGENT_ID", config.ELEVENLABS_AGENT_ID),
        ("ELEVENLABS_PHONE_NUMBER_ID", config.ELEVENLABS_PHONE_NUMBER_ID),
        ("ELEVENLABS_FAMILY_AGENT_ID", os.getenv("ELEVENLABS_FAMILY_AGENT_ID", "")),
    )
    nombre = "Credenciales ElevenLabs"
    if faltan:
        return _check(nombre, FALLA if config.LLAMADAS_REALES else AVISO, "Faltan: " + ", ".join(faltan),
                      bloqueante=config.LLAMADAS_REALES)
    problemas, info = _validar_elevenlabs()
    if problemas:
        return _check(nombre, FALLA if config.LLAMADAS_REALES else AVISO, " · ".join(problemas)[:400],
                      bloqueante=config.LLAMADAS_REALES)
    return _check(nombre, OK, info)


def _validar_elevenlabs() -> tuple[list[str], str]:
    """Solo GET (no llama a nadie). Devuelve (problemas, resumen)."""
    h = {"xi-api-key": config.ELEVENLABS_API_KEY}
    familia = os.getenv("ELEVENLABS_FAMILY_AGENT_ID", "")

    def get(ruta):
        r = _http_get(f"{ELEVENLABS_API}{ruta}", headers=h)
        try:
            cuerpo = r.json()
        except Exception:  # noqa: BLE001
            cuerpo = {}
        return r.status_code, cuerpo

    def motivo(cuerpo) -> str:
        d = cuerpo.get("detail") if isinstance(cuerpo, dict) else None
        return (d.get("message") if isinstance(d, dict) else str(d or cuerpo))[:160]

    try:
        status, numeros = get("/v1/convai/phone-numbers")
        if status != 200:
            return [f"La clave no puede leer los agentes de voz (HTTP {status}: {motivo(numeros)})"], ""
        lista = numeros if isinstance(numeros, list) else numeros.get("phone_numbers", [])
        numero = next((n for n in lista if n.get("phone_number_id") == config.ELEVENLABS_PHONE_NUMBER_ID), None)
        problemas = []
        if numero is None:
            problemas.append(f"ELEVENLABS_PHONE_NUMBER_ID no existe en la cuenta ({len(lista)} números)")
        else:
            if (numero.get("provider") or "").lower() != "twilio":
                problemas.append(f"El número es '{numero.get('provider')}', no Twilio (la llamada usa /twilio/outbound-call)")
            if numero.get("supports_outbound") is False:
                problemas.append("El número no admite llamadas salientes")
            if not numero.get("assigned_agent"):
                problemas.append("El número no tiene agente asignado")
        nombres = {}
        for var, agente in (("ELEVENLABS_AGENT_ID", config.ELEVENLABS_AGENT_ID), ("ELEVENLABS_FAMILY_AGENT_ID", familia)):
            st, a = get(f"/v1/convai/agents/{agente}")
            if st == 200:
                nombres[var] = a.get("name") or agente
            else:
                problemas.append(f"{var} no existe o no se puede leer (HTTP {st}: {motivo(a)})")
    except Exception as e:  # noqa: BLE001
        return [f"ElevenLabs no responde: {e!r}"[:200]], ""
    asignado = (numero or {}).get("assigned_agent") or {}
    info = (f"Número {numero.get('phone_number')} ({numero.get('provider')}, outbound) con agente "
            f"'{asignado.get('agent_name') or asignado.get('agent_id')}' · pescador '{nombres.get('ELEVENLABS_AGENT_ID')}'"
            f" · familia '{nombres.get('ELEVENLABS_FAMILY_AGENT_ID')}'") if numero else ""
    return problemas, info


def check_variables_agentes() -> dict:
    """Lee de ElevenLabs las variables que exige HOY cada agente (incluida la tool compartida) y verifica que
    todas estén en el superconjunto que enviamos. Una que falte = la llamada se corta al contestar."""
    nombre = "Variables de los agentes"
    r = agentes.revisar()
    if r["ok"] is None:
        return _check(nombre, AVISO, agentes.resumen(r), bloqueante=False)
    if r["ok"] is False:
        return _check(nombre, FALLA, agentes.resumen(r) + ": agregarla a envios.SUPERCONJUNTO")
    return _check(nombre, OK, agentes.resumen(r))


def check_velum() -> dict:
    if parser_llm.llm_configurado():
        return _check("LLM (Velum)", OK, f"Configurado: modelo {config.LLM_MODEL}", bloqueante=False)
    return _check("LLM (Velum)", AVISO, "No configurado: el parser usa regex (funciona igual)", bloqueante=False)


def check_open_meteo() -> dict:
    lat, lon = -36.70, -73.25  # frente a Talcahuano
    comun = {"latitude": lat, "longitude": lon, "forecast_days": 1}
    try:
        t = time.time()
        m = _http_get(MARINE_URL, params={**comun, "hourly": "wave_height"})
        f = _http_get(FORECAST_URL, params={**comun, "hourly": "wind_speed_10m"})
        if m.status_code == 200 and f.status_code == 200 and "hourly" in m.json() and "hourly" in f.json():
            return _check("Open-Meteo", OK, f"Responde ({(time.time() - t) * 1000:.0f} ms)", bloqueante=False)
        error = f"HTTP {m.status_code}/{f.status_code}"
    except Exception as e:  # noqa: BLE001
        error = repr(e)
    hay_fixtures = os.path.isdir(FIXTURES) and any(n.endswith(".json") for n in os.listdir(FIXTURES))
    if hay_fixtures:
        return _check("Open-Meteo", AVISO, f"No responde ({error}): se usan los fixtures guardados", bloqueante=False)
    return _check("Open-Meteo", FALLA, f"No responde ({error}) y no hay fixtures en backend/fixtures/")


def check_public_url() -> dict:
    url = config.PUBLIC_BASE_URL.rstrip("/")
    host = urlparse(url).hostname or ""
    if host in ("localhost", "127.0.0.1", "0.0.0.0") or not url.startswith("https://"):
        return _check("PUBLIC_BASE_URL", FALLA, f"{url}: Twilio no puede llegar (use la URL https de ngrok)")
    try:
        r = _http_get(f"{url}/health", headers={"ngrok-skip-browser-warning": "1"})
        if r.status_code == 200 and r.json().get("ok") is True:
            return _check("PUBLIC_BASE_URL", OK, f"{url}/health responde")
        return _check("PUBLIC_BASE_URL", FALLA, f"{url}/health respondió HTTP {r.status_code}")
    except Exception as e:  # noqa: BLE001
        return _check("PUBLIC_BASE_URL", FALLA, f"{url} no responde: {e!r} (¿ngrok corriendo?)")


def check_cuota() -> dict:
    r = cuota.resumen()
    detalle = (f"Hoy: {r['whatsapp_enviados_hoy']} WhatsApp reales, {r['llamadas_hoy']} llamadas reales"
               f" ({r['whatsapp_simulados_hoy']} WhatsApp y {r['llamadas_simuladas_hoy']} llamadas simuladas)")
    quedan = r["whatsapp_restantes_hoy"]
    if quedan is None:
        return _check("Cuota", OK, detalle + " · cuota diaria no configurada", bloqueante=False)
    if quedan <= 0:
        return _check("Cuota", FALLA, detalle + f" · cuota AGOTADA ({r['cuota_diaria']}/día)")
    estado = AVISO if quedan <= 5 else OK
    return _check("Cuota", estado, detalle + f" · quedan {quedan} de {r['cuota_diaria']}", bloqueante=False)


def check_sindicato() -> dict:
    if config.MODO_PILOTO:
        if config.TELEFONO_SINDICATO:
            return _check("Sindicato (ALERTA_SAR)", OK, f"{config.TELEFONO_SINDICATO} (primero de PILOTO_CONTACTOS)",
                          bloqueante=False)
        return _check("Sindicato (ALERTA_SAR)", FALLA, "Piloto sin PILOTO_CONTACTOS: nadie recibe el Paquete SAR")
    if config.TELEFONO_SINDICATO:
        return _check("Sindicato (ALERTA_SAR)", OK, f"{config.TELEFONO_SINDICATO}", bloqueante=False)
    return _check("Sindicato (ALERTA_SAR)", AVISO, "TELEFONO_SINDICATO vacío: el Paquete SAR va a los contactos",
                  bloqueante=False)


def check_dashboard() -> dict:
    index = config.DASHBOARD_DIST / "index.html"
    if not index.is_file():
        return _check("Dashboard compilado", AVISO,
                      f"Falta {config.DASHBOARD_DIST}: compile con npm run build (ver README)", bloqueante=False)
    build = reloj.a_local(datetime.fromtimestamp(index.stat().st_mtime, timezone.utc))
    n = len(list((config.DASHBOARD_DIST / "assets").glob("*"))) if (config.DASHBOARD_DIST / "assets").is_dir() else 0
    return _check("Dashboard compilado", OK, f"Build del {build:%d/%m %H:%M} (hora de Chile), {n} assets", bloqueante=False)


def check_errores_externos() -> dict:
    errores = list(externos.ULTIMOS_ERRORES)
    if not errores:
        return _check("Errores externos", OK, "Ninguno desde que partió el servidor", bloqueante=False)
    u = errores[-1]
    return _check("Errores externos", AVISO,
                  f"{len(errores)} desde que partió el servidor; último: {u['servicio']}.{u['operacion']} → {u['error']}"[:300],
                  bloqueante=False)


# ------------------------------------------------------------------ resultado
def preflight() -> dict:
    with ThreadPoolExecutor(max_workers=6) as pool:  # los checks de red en paralelo
        red = {"open_meteo": pool.submit(check_open_meteo), "public_url": pool.submit(check_public_url),
               "elevenlabs": pool.submit(check_elevenlabs), "canal": pool.submit(check_canal),
               "transcripcion": pool.submit(check_transcripcion), "variables": pool.submit(check_variables_agentes)}
        checks = [
            check_modo(), check_db(), check_scheduler(), check_reloj(), red["canal"].result(),
            check_piloto_contactos(), check_llamadas(), check_aviso_botes(), check_twilio(), red["elevenlabs"].result(),
            red["variables"].result(),
            red["transcripcion"].result(), check_velum(),
            red["open_meteo"].result(), red["public_url"].result(),
            check_cuota(), check_sindicato(), check_dashboard(), check_errores_externos(),
        ]
    bloqueantes = [c for c in checks if c["bloqueante"] and not c["ok"]]
    return {
        "modo": config.MODO,
        "hora_real": datetime.now(reloj.zona_horaria()).isoformat(timespec="seconds"),
        "listo": not bloqueantes,
        "resumen": (f"{sum(c['estado'] == OK for c in checks)} {OK} · {sum(c['estado'] == AVISO for c in checks)} {AVISO}"
                    f" · {sum(c['estado'] == FALLA for c in checks)} {FALLA}"),
        "bloqueantes": [c["check"] for c in bloqueantes],
        "generado": reloj.a_local(reloj.ahora()).isoformat(timespec="seconds"),
        "checks": checks,
    }
