"""Lectura (solo GET) de las variables que exige cada agente de ElevenLabs, comparada con el superconjunto."""
import pytest

from backend import config
from backend.servicios import agentes, envios, preflight

PESCADOR, FAMILIA, ASISTENCIA, TOOL = "agent_p", "agent_f", "agent_a", "tool_compartida"


def _agente(prompt, primero, extra_tools=()):
    return {"name": "x", "conversation_config": {"agent": {"first_message": primero, "prompt": {
        "prompt": prompt, "tool_ids": [TOOL], "tools": list(extra_tools)}}}}


@pytest.fixture()
def api(monkeypatch):
    monkeypatch.setattr(config, "ELEVENLABS_API_KEY", "sk_x")
    monkeypatch.setattr(config, "ELEVENLABS_AGENT_ID", PESCADOR)
    monkeypatch.setattr(config, "ELEVENLABS_ASSISTANCE_AGENT_ID", ASISTENCIA)
    monkeypatch.setenv("ELEVENLABS_FAMILY_AGENT_ID", FAMILIA)
    datos = {
        f"/v1/convai/agents/{PESCADOR}": _agente("Hola {{nombre}} de {{ caleta }} por {{motivo}} {{system__time}}",
                                                 "Soy {{producto}}"),
        f"/v1/convai/agents/{FAMILIA}": _agente("Hola {{contacto}} ({{relacion}}), {{sar_url}} {{hora}}", "{{caleta}}"),
        f"/v1/convai/agents/{ASISTENCIA}": _agente(
            "Ayuda a {{embarcacion_alerta}} a {{distancia_mn}} millas en {{zona}}", "{{pescador_alerta}}"
        ),
        f"/v1/convai/tools/{TOOL}": {"tool_config": {"name": "resultado_llamada", "api_schema": {"request_body_schema": {
            "properties": {"viaje_id": {"dynamic_variable": "viaje_id"}, "modo": {"dynamic_variable": "modo"},
                           "motivo": {"dynamic_variable": "motivo"}, "estado": {"dynamic_variable": ""}}}}}},
    }
    pedidos = []
    monkeypatch.setattr(agentes, "_get", lambda ruta: pedidos.append(ruta) or datos[ruta])
    return datos, pedidos


def test_variables_en_texto_y_parametros_sin_system():
    assert agentes.variables_en(["{{a}} {{ b }} {{system__x}}", {"p": {"dynamic_variable": "c"}},
                                 {"q": {"dynamic_variable": ""}}]) == {"a", "b", "c"}


def test_todo_cubierto(api):
    r = agentes.revisar()
    assert r["ok"] is True
    assert {"viaje_id", "modo", "motivo", "nombre", "caleta", "producto"} <= set(r["agentes"]["pescador"]["exigidas"])
    assert "motivo" in r["agentes"]["familia"]["exigidas"]  # por la tool compartida
    assert all(ruta.startswith("/v1/convai/") for ruta in api[1])  # solo lectura
    c = preflight.check_variables_agentes()
    assert c["estado"] == preflight.OK and "todas cubiertas" in c["detalle"]


def test_variable_nueva_que_no_enviamos_es_falla_bloqueante(api):
    datos, _ = api
    datos[f"/v1/convai/tools/{TOOL}"]["tool_config"]["api_schema"]["request_body_schema"]["properties"]["zona"] = {
        "dynamic_variable": "zona_rescate"}
    r = agentes.revisar()
    assert r["ok"] is False and r["agentes"]["familia"]["faltan"] == ["zona_rescate"]
    c = preflight.check_variables_agentes()
    assert c["estado"] == preflight.FALLA and c["bloqueante"] and "zona_rescate" in c["detalle"]


def test_sin_clave_o_sin_red_es_aviso(api, monkeypatch):
    monkeypatch.setattr(agentes, "_get", lambda ruta: (_ for _ in ()).throw(RuntimeError("timeout")))
    c = preflight.check_variables_agentes()
    assert c["estado"] == preflight.AVISO and not c["bloqueante"]
    monkeypatch.setattr(config, "ELEVENLABS_API_KEY", "")
    assert agentes.revisar()["ok"] is None


def test_al_iniciar_avisa_en_el_log(api, capsys):
    datos, _ = api
    datos[f"/v1/convai/agents/{FAMILIA}"]["conversation_config"]["agent"]["first_message"] = "{{apodo}}"
    agentes.revisar_al_iniciar()
    assert "❌" in capsys.readouterr().out


def test_el_superconjunto_cubre_lo_que_enviamos():
    assert set(envios.completar_variables("pescador", {})) >= set(envios.SUPERCONJUNTO)
