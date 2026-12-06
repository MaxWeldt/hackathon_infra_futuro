"""Llamadas reales: todas las variables dinámicas que exige cada agente (incluida "modo"), llamada al
pescador en una emergencia, reintento único (falla al iniciar o < 10 s sin resultado) y body de error completo."""
import httpx
import pytest
from sqlmodel import Session, select

from backend import config, db
from backend.models import Estado, Evento, Pescador, Viaje
from backend.seed import seed
from backend.servicios import envios, notificaciones, viajes
from backend.webhooks import whatsapp

JOSE, ROSA, SINDICATO = "+56942165088", "+56991280178", "+56977777777"
ZARPE = "salgo de tongoy 8 millas al oeste, vamos 3, vuelvo a las 2"
CUERPO_ERROR = '{"detail":{"status":"invalid_request","message":"Missing required dynamic variables: modo"}}'


@pytest.fixture()
def ll(monkeypatch):
    db.usar_engine("sqlite://")
    seed(reset=True)
    whatsapp.BORRADORES.clear()
    for k, v in {"LLAMADAS_REALES": True, "TELEFONO_SINDICATO": SINDICATO, "TELEFONOS_PERMITIDOS": [JOSE, ROSA, SINDICATO],
                 "NUMEROS_PERMITIDOS": {JOSE, ROSA, SINDICATO}, "PUBLIC_BASE_URL": "https://x.ngrok.app"}.items():
        monkeypatch.setattr(config, k, v)
    reg = {"llamar": [], "programados": [], "fallar": 0, "conv": {}}

    def llamar(to, modo, variables):
        reg["llamar"].append((to, modo, variables))
        if reg["fallar"]:
            reg["fallar"] -= 1
            req = httpx.Request("POST", notificaciones._ELEVENLABS_OUTBOUND_CALL_URL)
            raise httpx.HTTPStatusError("422", request=req, response=httpx.Response(422, text=CUERPO_ERROR, request=req))
        return f"conv_{len(reg['llamar'])}"

    monkeypatch.setattr(notificaciones, "llamar", llamar)
    monkeypatch.setattr(notificaciones, "enviar_whatsapp", lambda *a, **k: None)
    monkeypatch.setattr(envios, "programar", lambda segundos, fn: reg["programados"].append((segundos, fn)))
    monkeypatch.setattr(envios, "conversacion", lambda cid: reg["conv"].get(cid, {"estado": "done", "duracion_s": 45,
                                                                                    "motivo": "fin", "error": None}))
    return reg


def _vid():
    with Session(db.engine) as s:
        p = s.exec(select(Pescador).where(Pescador.telefono_e164 == JOSE)).one()
        return s.exec(select(Viaje).where(Viaje.pescador_id == p.id)).one().id


def _zarpe():
    whatsapp.procesar_mensaje(JOSE, ZARPE)
    return _vid()


def _a(vid, *estados):
    for e in estados:
        with viajes.LOCK, Session(db.engine, expire_on_commit=False) as s:
            viajes.transicionar(s.get(Viaje, vid), e, "test", s)


def _ev(vid, tipo):
    with Session(db.engine) as s:
        return [e.detalle_json for e in s.exec(select(Evento).where(Evento.viaje_id == vid, Evento.tipo == tipo)
                                               .order_by(Evento.id))]


def _correr_programados(reg):
    while reg["programados"]:
        _, fn = reg["programados"].pop(0)
        fn()


# ------------------------------------------------------------------ variables
@pytest.mark.parametrize("modo", ["pescador", "familia"])
def test_completar_variables_trae_todo_lo_que_exige_el_agente(modo):
    v = envios.completar_variables(modo, {"viaje_id": 7, "nombre": "", "hora": None})
    assert set(envios.SUPERCONJUNTO) <= set(v) and v["modo"] == modo  # superconjunto para TODOS los agentes
    assert all(str(v[k]).strip() for k in envios.SUPERCONJUNTO)
    if modo == "familia":
        assert v["hora"] == "hace un rato" and v["sar_url"].endswith("/sar/7") and v["nombre"] == "el pescador"


def test_cada_llamada_del_flujo_lleva_todas_sus_variables(ll):
    vid = _zarpe()
    _a(vid, Estado.ATRASADO, Estado.LLAMANDO, Estado.ALERTA_CALETA, Estado.ALERTA_SAR)
    modos = {(to, modo) for to, modo, _ in ll["llamar"]}
    assert {(JOSE, "pescador"), (ROSA, "familia"), (SINDICATO, "familia")} <= modos
    for to, modo, v in ll["llamar"]:
        faltan = set(envios.SUPERCONJUNTO) - {k for k, x in v.items() if str(x).strip()}
        assert not faltan, (to, modo, faltan)
        assert v["modo"] == modo and v["viaje_id"] == vid  # viaje_id real (sin offset)
    sindicato = next(v for to, _, v in ll["llamar"] if to == SINDICATO and "sar_url" in v)
    assert sindicato["sar_url"] == f"https://x.ngrok.app/sar/{vid}"


def test_hora_del_ultimo_contacto(ll):
    vid = _zarpe()
    whatsapp.procesar_mensaje(JOSE, "todo bien")
    _a(vid, Estado.ATRASADO, Estado.LLAMANDO, Estado.ALERTA_CALETA)
    familia = next(v for to, modo, v in ll["llamar"] if modo == "familia")
    assert familia["hora"][2] == ":" and familia["hora"] != "hace un rato"


# ------------------------------------------------------------------ emergencia → llamar al pescador
def test_emergencia_por_mensaje_llama_al_pescador_y_a_los_contactos(ll):
    vid = _zarpe()
    whatsapp.procesar_mensaje(JOSE, "nos volcamos, ayuda")
    assert ("pescador" in {m for to, m, _ in ll["llamar"] if to == JOSE}) and any(to == ROSA for to, *_ in ll["llamar"])
    pescador = next(v for to, m, v in ll["llamar"] if to == JOSE)
    assert pescador["motivo"] == "emergencia" and pescador["modo"] == "pescador"
    (ev,) = [e for e in _ev(vid, "llamada") if e.get("motivo") == "emergencia"]
    assert ev["estado"] == "enviado"
    whatsapp.procesar_mensaje(JOSE, "nos hundimos")  # mismo episodio: no se vuelve a llamar
    assert sum(1 for to, m, _ in ll["llamar"] if to == JOSE) == 1


def test_emergencia_sin_viaje_tambien_llama_al_pescador(ll):
    whatsapp.procesar_mensaje(JOSE, "auxilio nos volcamos")
    assert any(to == JOSE and m == "pescador" for to, m, _ in ll["llamar"])


# ------------------------------------------------------------------ reintento
def test_falla_al_iniciar_guarda_el_body_y_reintenta_una_vez(ll):
    vid = _zarpe()
    ll["fallar"] = 1
    _a(vid, Estado.ATRASADO, Estado.LLAMANDO)
    (err,) = [e for e in _ev(vid, "error_externo") if e.get("accion") == "llamar"]
    assert err["respuesta"] == CUERPO_ERROR and err["http_status"] == 422 and err["reintento_en_s"] == 60
    assert [s for s, _ in ll["programados"]] == [60]
    _correr_programados(ll)
    (re,) = _ev(vid, "llamada_reintento")
    assert re["intento"] == 2 and re["estado"] == "enviado" and re["motivo"].startswith("falló al iniciar")
    with Session(db.engine) as s:
        assert s.get(Viaje, vid).llamada_id == re["llamada_id"]


def test_el_reintento_que_falla_no_se_vuelve_a_reintentar(ll):
    vid = _zarpe()
    ll["fallar"] = 2
    _a(vid, Estado.ATRASADO, Estado.LLAMANDO)
    _correr_programados(ll)
    (re,) = _ev(vid, "llamada_reintento")
    assert re["estado"] == "error" and ll["programados"] == [] and len(ll["llamar"]) == 2


@pytest.mark.parametrize("info,reintenta", [
    ({"estado": "failed", "duracion_s": 0, "motivo": "Missing required dynamic variables in tools: {'modo'}",
      "error": {"code": 1008}}, True),
    ({"estado": "done", "duracion_s": 4, "motivo": "Call ended by remote party", "error": None}, True),
    ({"estado": "done", "duracion_s": 42, "motivo": "end_call tool", "error": None}, False),
])
def test_llamada_corta_sin_resultado_se_reintenta(ll, info, reintenta):
    vid = _zarpe()
    ll["conv"]["conv_1"] = info
    _a(vid, Estado.ATRASADO, Estado.LLAMANDO)
    _correr_programados(ll)
    (fin, *_) = _ev(vid, "llamada_terminada")
    assert fin["llamada_id"] == "conv_1" and fin["duracion_s"] == info["duracion_s"] and fin["motivo"] == info["motivo"]
    assert len(_ev(vid, "llamada_reintento")) == (1 if reintenta else 0)
    assert len(ll["llamar"]) == (2 if reintenta else 1)
    if info["estado"] == "failed":
        assert any(e.get("operacion") == "llamada_pescador" and e["respuesta"] == {"code": 1008}
                   for e in _ev(vid, "error_externo"))


def test_corta_pero_con_resultado_no_se_reintenta(ll):
    vid = _zarpe()
    ll["conv"]["conv_1"] = {"estado": "done", "duracion_s": 6, "motivo": "fin", "error": None}
    _a(vid, Estado.ATRASADO, Estado.LLAMANDO)
    viajes.registrar_resultado_llamada(vid, True, "no_claro", "", modo="pescador")
    _correr_programados(ll)
    assert _ev(vid, "llamada_reintento") == [] and len(ll["llamar"]) == 1


def test_en_curso_se_vuelve_a_mirar(ll):
    vid = _zarpe()
    ll["conv"]["conv_1"] = {"estado": "in-progress", "duracion_s": 30, "motivo": None, "error": None}
    _a(vid, Estado.ATRASADO, Estado.LLAMANDO)
    _, fn = ll["programados"].pop(0)
    fn()
    assert [s for s, _ in ll["programados"]] == [envios.SONDEO_S] and _ev(vid, "llamada_terminada") == []


def test_si_la_alerta_ya_se_resolvio_no_se_reintenta(ll):
    vid = _zarpe()
    ll["fallar"] = 1
    _a(vid, Estado.ATRASADO, Estado.LLAMANDO)
    whatsapp.procesar_mensaje(JOSE, "ok")  # se resolvió antes del reintento
    _correr_programados(ll)
    (re,) = _ev(vid, "llamada_reintento")
    assert re["estado"] == "cancelado" and len(ll["llamar"]) == 1


def test_familia_tambien_se_reintenta(ll):
    vid = _zarpe()
    _a(vid, Estado.ATRASADO, Estado.LLAMANDO, Estado.ALERTA_CALETA)
    i = next(i for i, (to, *_) in enumerate(ll["llamar"], 1) if to == ROSA)
    ll["conv"][f"conv_{i}"] = {"estado": "failed", "duracion_s": 0, "motivo": "no contestó", "error": None}
    _correr_programados(ll)
    re = [e for e in _ev(vid, "llamada_reintento") if e["telefono"] == ROSA]
    assert len(re) == 1 and re[0]["modo"] == "familia"


def test_simuladas_no_se_siguen(ll, monkeypatch):
    monkeypatch.setattr(config, "LLAMADAS_REALES", False)
    vid = _zarpe()
    _a(vid, Estado.ATRASADO, Estado.LLAMANDO)
    assert ll["programados"] == []


# ------------------------------------------------------------------ caleta sin "Caleta" y motivo del pescador
@pytest.mark.parametrize("entrada,esperada", [
    ("Caleta Tongoy", "Tongoy"), ("caleta  Los Vilos", "Los Vilos"), ("Tongoy", "Tongoy"), (None, "Tongoy"), ("", "Tongoy"),
])
def test_caleta_va_sin_la_palabra_caleta(entrada, esperada):
    for modo in ("pescador", "familia"):
        assert envios.completar_variables(modo, {"caleta": entrada})["caleta"] == esperada


def test_motivo_del_pescador_siempre_presente():
    assert envios.completar_variables("pescador", {})["motivo"] == "silencio"
    assert envios.completar_variables("pescador", {"motivo": "emergencia"})["motivo"] == "emergencia"
    assert envios.completar_variables("familia", {})["motivo"] == "silencio"  # también a la familia (tool compartida)
    assert envios.MOTIVOS == ("silencio", "emergencia")


def _llamadas_pescador(ll):
    return [v for to, modo, v in ll["llamar"] if modo == "pescador"]


def test_checkin_perdido_llama_con_motivo_silencio(ll):
    vid = _zarpe()
    _a(vid, Estado.ATRASADO, Estado.LLAMANDO, Estado.ALERTA_CALETA, Estado.ALERTA_SAR)
    (p,) = _llamadas_pescador(ll)
    assert p["motivo"] == "silencio" and p["caleta"] == "Tongoy"
    assert all(v["caleta"] == "Tongoy" for _, _, v in ll["llamar"])  # familia y sindicato también


def test_eta_vencida_llama_con_motivo_silencio(ll, monkeypatch):
    from datetime import timedelta

    from backend import reloj
    from backend.servicios import scheduler

    vid = _zarpe()
    with Session(db.engine) as s:
        eta = s.get(Viaje, vid).eta_ts
    t = {"v": reloj.aware(eta) + timedelta(minutes=config.GRACIA_ETA_MIN + 1)}
    monkeypatch.setattr(reloj, "ahora", lambda: t["v"])
    scheduler.tick()  # ETA vencida → ATRASADO
    t["v"] += timedelta(minutes=config.ATRASADO_A_LLAMADA_MIN + 1)
    scheduler.tick()  # → LLAMANDO: llamada al pescador
    with Session(db.engine) as s:
        assert s.get(Viaje, vid).estado == Estado.LLAMANDO
    (p,) = _llamadas_pescador(ll)
    assert p["motivo"] == "silencio"


def test_emergencia_llama_con_motivo_emergencia_y_caleta_corta(ll):
    _zarpe()
    whatsapp.procesar_mensaje(JOSE, "nos volcamos")
    (p,) = _llamadas_pescador(ll)
    assert p["motivo"] == "emergencia" and p["caleta"] == "Tongoy"


# ------------------------------------------------------------------ superconjunto, motivo de la familia, configuración
def test_el_superconjunto_es_el_pedido():
    assert set(envios.SUPERCONJUNTO) == {"producto", "caleta", "nombre", "embarcacion", "viaje_id", "modo", "motivo",
                                         "hora", "contacto", "relacion", "sar_url", "pescador_alerta",
                                         "embarcacion_alerta", "distancia_mn", "zona"}


def test_familia_y_sindicato_llevan_motivo_emergencia_en_una_emergencia(ll):
    _zarpe()
    whatsapp.procesar_mensaje(JOSE, "nos volcamos")
    familia = [v for to, modo, v in ll["llamar"] if modo == "familia"]
    assert familia and all(v["motivo"] == "emergencia" for v in familia)


def test_familia_lleva_motivo_silencio_por_checkin_perdido(ll):
    vid = _zarpe()
    _a(vid, Estado.ATRASADO, Estado.LLAMANDO, Estado.ALERTA_CALETA)
    assert all(v["motivo"] == "silencio" for _, _, v in ll["llamar"])


def test_error_de_configuracion_no_se_reintenta(ll):
    vid = _zarpe()
    ll["conv"]["conv_1"] = {"estado": "failed", "duracion_s": 1, "call_result": "answered",
                            "motivo": "Missing required dynamic variables in tools: {'motivo'}",
                            "error": {"code": 1008, "error_type": "agent_configuration_error"}}
    _a(vid, Estado.ATRASADO, Estado.LLAMANDO)
    _correr_programados(ll)
    (fin,) = _ev(vid, "llamada_terminada")
    assert fin["error_de_configuracion"] is True and fin["reintento"] is False
    assert _ev(vid, "llamada_reintento") == [] and len(ll["llamar"]) == 1
    err = [e for e in _ev(vid, "error_externo") if e.get("llamada_id") == "conv_1"]
    assert err and "Missing required dynamic variables" in err[0]["error"]


def test_no_contestada_queda_en_initiated_y_se_reintenta(ll):
    vid = _zarpe()
    ll["conv"]["conv_1"] = {"estado": "initiated", "duracion_s": 0, "call_result": "no_answer", "motivo": "",
                            "error": None}
    _a(vid, Estado.ATRASADO, Estado.LLAMANDO)
    _, fn = ll["programados"].pop(0)
    fn()  # no se queda sondeando: no_answer = terminó
    (fin,) = _ev(vid, "llamada_terminada")
    assert fin["call_result"] == "no_answer" and fin["reintento"] is True
    assert len(_ev(vid, "llamada_reintento")) == 1 and len(ll["llamar"]) == 2
