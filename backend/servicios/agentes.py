# DUEÑO: Lucas — qué variables dinámicas exige HOY cada agente de ElevenLabs (solo lectura)
"""Si un agente (prompt, primer mensaje o una tool, como la compartida resultado_llamada) usa una variable que
no enviamos, ElevenLabs corta la llamada apenas contestan (1008, agent_configuration_error). Este módulo lee
la configuración real de los agentes (GET, nunca modifica nada) y la compara con envios.SUPERCONJUNTO.
Se usa al iniciar el servidor (aviso en el log) y en el preflight (❌ si falta alguna)."""
import json
import os
import re

import httpx

from backend import config
from backend.servicios import envios

API = "https://api.elevenlabs.io"
TIMEOUT_S = 8
_LLAVES = re.compile(r"\{\{\s*([A-Za-z0-9_]+)\s*\}\}")
_PARAMETRO = re.compile(r'"dynamic_variable"\s*:\s*"([A-Za-z0-9_]+)"')


def _get(ruta: str) -> dict:  # punto único de red (los tests lo reemplazan)
    r = httpx.get(f"{API}{ruta}", headers={"xi-api-key": config.ELEVENLABS_API_KEY}, timeout=TIMEOUT_S)
    r.raise_for_status()
    return r.json()


def agentes() -> dict[str, str]:
    return {
        "pescador": config.ELEVENLABS_AGENT_ID,
        "familia": os.getenv("ELEVENLABS_FAMILY_AGENT_ID", ""),
        "asistencia": config.ELEVENLABS_ASSISTANCE_AGENT_ID,
    }


def variables_en(obj) -> set[str]:
    """{{variable}} en textos y parámetros de tools que salen de una variable dinámica (sin las system__)."""
    texto = json.dumps(obj, ensure_ascii=False)
    return {v for v in (*_LLAVES.findall(texto), *_PARAMETRO.findall(texto)) if not v.startswith("system__")}


def exigidas(agent_id: str) -> set[str]:
    """Variables que usa el agente: toda su conversation_config (prompt, primer mensaje, tools en línea...) y las
    tools referenciadas por id (p. ej. resultado_llamada, compartida por los dos agentes)."""
    a = _get(f"/v1/convai/agents/{agent_id}")
    cc = a.get("conversation_config") or {}
    partes = [cc]
    for tid in ((cc.get("agent") or {}).get("prompt") or {}).get("tool_ids") or []:
        partes.append(_get(f"/v1/convai/tools/{tid}").get("tool_config") or {})
    return variables_en(partes)


def revisar() -> dict:
    """{"ok", "agentes": {modo: {"agent_id", "exigidas", "faltan"}}, "error"}. Nunca lanza."""
    resultado = {"ok": True, "agentes": {}, "error": None}
    if not config.ELEVENLABS_API_KEY:
        return {**resultado, "ok": None, "error": "falta ELEVENLABS_API_KEY"}
    try:
        for modo, agent_id in agentes().items():
            if not agent_id:
                resultado["agentes"][modo] = {"agent_id": "", "exigidas": [], "faltan": [], "error": "sin agent_id"}
                continue
            usa = exigidas(agent_id)
            faltan = sorted(usa - set(envios.SUPERCONJUNTO))
            resultado["agentes"][modo] = {"agent_id": agent_id, "exigidas": sorted(usa), "faltan": faltan}
            if faltan:
                resultado["ok"] = False
    except Exception as e:  # noqa: BLE001
        return {**resultado, "ok": None, "error": f"{type(e).__name__}: {str(e)[:200]}"}
    return resultado


def resumen(r: dict) -> str:
    if r["ok"] is None:
        return f"No se pudo leer la configuración de los agentes ({r['error']})"
    partes = []
    for modo, a in r["agentes"].items():
        if a["faltan"]:
            partes.append(f"agente {modo} exige {', '.join(a['faltan'])} y NO lo enviamos")
        else:
            partes.append(f"{modo}: {len(a['exigidas'])} variables, todas cubiertas")
    return " · ".join(partes)


def revisar_al_iniciar() -> None:
    r = revisar()
    marca = "✅" if r["ok"] else ("❌" if r["ok"] is False else "⚠️")
    print(f"[{config.NOMBRE_PRODUCTO}] {marca} variables de los agentes de voz: {resumen(r)}")
