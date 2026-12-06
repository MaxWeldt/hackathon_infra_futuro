# DUEÑO: Lucas — datos del piloto real (Tongoy)
"""GET /api/piloto/export → JSON con caletas, pescadores, embarcaciones, viajes y eventos.

- Sin secretos: se borran de todo el JSON los tokens y claves de config (el token del bot puede aparecer
  dentro de un error guardado en un evento) y cualquier "bot<id>:<token>" de Telegram.
- Sin chat_id de Telegram (solo si está vinculado).
- Solo desde el PC del servidor (localhost sin proxy): son datos personales de pescadores reales y el
  backend está expuesto por ngrok. Desde otro equipo responde 403.
"""
import json
import re

from fastapi import APIRouter, HTTPException, Request
from sqlmodel import Session, select

from backend import config, db, reloj
from backend.models import Caleta, Embarcacion, Evento, Pescador, Viaje

router = APIRouter(prefix="/api/piloto")

LOCALES = {"127.0.0.1", "::1", "localhost"}
CABECERAS_PROXY = ("x-forwarded-for", "x-forwarded-host", "x-real-ip", "forwarded", "ngrok-trace-id")
_TOKEN_BOT = re.compile(r"bot\d{5,}:[A-Za-z0-9_-]{20,}")
SECRETOS = ("TELEGRAM_BOT_TOKEN", "TELEGRAM_WEBHOOK_SECRET", "TWILIO_AUTH_TOKEN", "TWILIO_ACCOUNT_SID",
            "ELEVENLABS_API_KEY", "VELUM_API_KEY", "GROQ_API_KEY", "FIRECRAWL_API_KEY")


def es_local(request: Request) -> bool:
    host = request.client.host if request.client else ""
    return host in LOCALES and not any(h in request.headers for h in CABECERAS_PROXY)


def sin_secretos(datos):
    """Borra secretos de cualquier estructura JSON (devuelve una copia)."""
    texto = json.dumps(datos, ensure_ascii=False, default=str)
    for nombre in SECRETOS:
        valor = str(getattr(config, nombre, "") or "")
        if len(valor) >= 8:
            texto = texto.replace(json.dumps(valor)[1:-1], "<SECRETO>")
    texto = _TOKEN_BOT.sub("bot<TOKEN>", texto)
    return json.loads(texto)


def exportar() -> dict:
    with Session(db.engine) as s:
        pescadores = []
        for p in s.exec(select(Pescador).order_by(Pescador.id)).all():
            d = p.model_dump(exclude={"telegram_chat_id"})
            d["telegram_vinculado"] = p.telegram_chat_id is not None
            pescadores.append(d)
        viajes = []
        for v in s.exec(select(Viaje).order_by(Viaje.id)).all():
            d = v.model_dump(exclude={"deriva_json"})
            d["deriva"] = json.loads(v.deriva_json) if v.deriva_json else None
            viajes.append(d)
        datos = {
            "modo": config.MODO,
            "generado": reloj.a_local(reloj.ahora()).isoformat(timespec="seconds"),
            "caletas": [c.model_dump() for c in s.exec(select(Caleta).order_by(Caleta.id)).all()],
            "pescadores": pescadores,
            "embarcaciones": [e.model_dump() for e in s.exec(select(Embarcacion).order_by(Embarcacion.id)).all()],
            "viajes": viajes,
            "eventos": [e.model_dump() for e in s.exec(select(Evento).order_by(Evento.ts, Evento.id)).all()],
        }
    datos["totales"] = {k: len(datos[k]) for k in ("pescadores", "embarcaciones", "viajes", "eventos")}
    return sin_secretos(datos)


@router.get("/export")
def export(request: Request):
    if not es_local(request):
        raise HTTPException(403, "Solo desde el PC del servidor: curl http://localhost:8000/api/piloto/export")
    return exportar()
