"""Máquina de estados + scheduler con reloj falso: una prueba por fila de la tabla (PLAN.md sección 4)."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from backend import config, db, reloj
from backend.main import app
from backend.models import Estado, Evento, Viaje
from backend.seed import seed
from backend.servicios import deriva, envios, notificaciones, scheduler, viajes

T0 = datetime(2026, 12, 5, 8, 0, tzinfo=timezone(timedelta(hours=-3)))


class RelojFalso:
    def __init__(self, t: datetime):
        self.t = t

    def __call__(self) -> datetime:
        return self.t

    def avanzar(self, minutos: float) -> None:
        self.t += timedelta(minutes=minutos)


@pytest.fixture()
def reloj_falso(monkeypatch):
    r = RelojFalso(T0)
    monkeypatch.setattr(reloj, "ahora", r)
    return r


@pytest.fixture()
def llamadas(monkeypatch):
    """Registra las llamadas a los servicios externos (que siguen siendo mocks)."""
    reg = {"whatsapp": [], "llamar": [], "avisar": [], "deriva": []}
    monkeypatch.setattr(notificaciones, "enviar_whatsapp", lambda to, texto, audio_url=None: reg["whatsapp"].append((to, texto)))

    def llamar(to, modo, variables):
        reg["llamar"].append((to, modo, variables))
        return f"call-{len(reg['llamar'])}"

    monkeypatch.setattr(notificaciones, "llamar", llamar)
    # WhatsApp "real" con el pescador de los tests (+56900000001) como celular del sandbox
    monkeypatch.setattr(config, "WHATSAPP_REAL", True)
    monkeypatch.setattr(config, "WHATSAPP_DESTINO_DEMO", "+56900000001")
    monkeypatch.setattr(config, "LLAMADAS_REALES", True)
    monkeypatch.setattr(config, "TELEFONOS_PERMITIDOS", ["+56900000001"])
    monkeypatch.setattr(config, "NUMEROS_PERMITIDOS", {"+56900000001"})
    monkeypatch.setattr(
        envios, "avisar_contactos",
        lambda vid, texto, llamar_tambien=False, **k: reg["avisar"].append((vid, llamar_tambien)),
    )
    original = deriva.simular

    def simular(*a, **k):
        reg["deriva"].append(a)
        return original(*a, **k)

    monkeypatch.setattr(deriva, "simular", simular)
    return reg


@pytest.fixture()
def viaje_id(reloj_falso, llamadas):
    """DB en memoria con seed y un viaje nuevo recién zarpado (ETA en 6 h)."""
    db.usar_engine("sqlite://")
    seed(reset=True)
    for sembrado in (1, 2):  # aislar: los viajes del seed también escalarían en paralelo
        viajes.registrar_regreso(sembrado)
    v = viajes.crear_viaje(1, 1, 4, "12 millas al oeste", -36.62, -73.33, eta_ts=T0 + timedelta(hours=6))
    llamadas["whatsapp"].clear()
    return v.id


def get(viaje_id: int) -> Viaje:
    with Session(db.engine) as s:
        return s.get(Viaje, viaje_id)


def estado(viaje_id: int) -> Estado:
    return Estado(get(viaje_id).estado)


def eventos(viaje_id: int, tipo: str | None = None) -> list[Evento]:
    with Session(db.engine) as s:
        q = select(Evento).where(Evento.viaje_id == viaje_id)
        if tipo:
            q = q.where(Evento.tipo == tipo)
        return list(s.exec(q).all())


def llevar_a(viaje_id: int, r: RelojFalso, destino: Estado) -> None:
    """Camino por silencio: pedido de check-in → ATRASADO → LLAMANDO → ALERTA_CALETA."""
    r.avanzar(config.INTERVALO_CHECKIN_MIN_DEFAULT)
    scheduler.tick()
    r.avanzar(config.GRACIA_CHECKIN_MIN)
    scheduler.tick()
    if destino == Estado.ATRASADO:
        return
    r.avanzar(config.ATRASADO_A_LLAMADA_MIN)
    scheduler.tick()
    if destino == Estado.LLAMANDO:
        return
    r.avanzar(config.ESPERA_RESULTADO_LLAMADA_MIN)
    scheduler.tick()


# ------------------------------------------------------------------ zarpe
def test_crear_viaje_queda_en_mar_con_evento(viaje_id):
    assert estado(viaje_id) == Estado.EN_MAR
    cambios = eventos(viaje_id, "cambio_estado")
    assert [(e.detalle_json["de"], e.detalle_json["a"]) for e in cambios] == [("PLANIFICADO", "EN_MAR")]


# ------------------------------------------------------------------ fila 1: pedir check-in
def test_en_mar_pide_checkin_tras_intervalo_una_sola_vez(viaje_id, reloj_falso, llamadas):
    reloj_falso.avanzar(config.INTERVALO_CHECKIN_MIN_DEFAULT - 1)
    scheduler.tick()
    assert llamadas["whatsapp"] == [] and get(viaje_id).checkin_pedido_ts is None

    reloj_falso.avanzar(1)
    scheduler.tick()
    scheduler.tick()  # doble tick: no repite el pedido
    assert len(llamadas["whatsapp"]) == 1
    assert get(viaje_id).checkin_pedido_ts is not None
    assert estado(viaje_id) == Estado.EN_MAR
    assert len(eventos(viaje_id, "checkin_pedido")) == 1


def test_checkin_respondido_no_escala_y_reinicia_el_ciclo(viaje_id, reloj_falso, llamadas):
    reloj_falso.avanzar(config.INTERVALO_CHECKIN_MIN_DEFAULT)
    scheduler.tick()
    reloj_falso.avanzar(5)
    viajes.registrar_checkin(viaje_id, lat=-36.6, lon=-73.3, texto="ok")
    reloj_falso.avanzar(config.GRACIA_CHECKIN_MIN + 1)
    scheduler.tick()
    v = get(viaje_id)
    assert estado(viaje_id) == Estado.EN_MAR
    assert (v.ultima_lat, v.ultima_lon) == (-36.6, -73.3)


# ------------------------------------------------------------------ fila 2: EN_MAR → ATRASADO
def test_checkin_sin_respuesta_tras_gracia_pasa_a_atrasado(viaje_id, reloj_falso, llamadas):
    reloj_falso.avanzar(config.INTERVALO_CHECKIN_MIN_DEFAULT)
    scheduler.tick()
    reloj_falso.avanzar(config.GRACIA_CHECKIN_MIN - 1)
    scheduler.tick()
    assert estado(viaje_id) == Estado.EN_MAR

    reloj_falso.avanzar(1)
    scheduler.tick()
    scheduler.tick()
    assert estado(viaje_id) == Estado.ATRASADO
    assert len(eventos(viaje_id, "recordatorio")) == 1
    assert len(llamadas["whatsapp"]) == 2  # pedido + recordatorio


def test_eta_mas_gracia_vencida_pasa_a_atrasado(reloj_falso, llamadas):
    db.usar_engine("sqlite://")
    seed(reset=True)
    v = viajes.crear_viaje(1, 1, 2, "costa", -36.6, -73.2, eta_ts=T0 + timedelta(minutes=60), intervalo_checkin_min=600)
    reloj_falso.avanzar(60 + config.GRACIA_ETA_MIN - 1)
    scheduler.tick()
    assert estado(v.id) == Estado.EN_MAR
    reloj_falso.avanzar(1)
    scheduler.tick()
    assert estado(v.id) == Estado.ATRASADO
    assert eventos(v.id, "cambio_estado")[-1].detalle_json["motivo"] == "ETA vencida"


# ------------------------------------------------------------------ fila 3: ATRASADO → LLAMANDO
def test_atrasado_15_min_llama_una_sola_vez(viaje_id, reloj_falso, llamadas):
    llevar_a(viaje_id, reloj_falso, Estado.ATRASADO)
    reloj_falso.avanzar(config.ATRASADO_A_LLAMADA_MIN - 1)
    scheduler.tick()
    assert estado(viaje_id) == Estado.ATRASADO

    reloj_falso.avanzar(1)
    scheduler.tick()
    reloj_falso.avanzar(1)
    scheduler.tick()
    assert estado(viaje_id) == Estado.LLAMANDO
    assert len(llamadas["llamar"]) == 1
    to, modo, variables = llamadas["llamar"][0]
    assert modo == "pescador" and variables["viaje_id"] == viaje_id and variables["caleta"]
    assert get(viaje_id).llamada_id == "call-1"


def test_checkin_en_atrasado_vuelve_a_en_mar(viaje_id, reloj_falso, llamadas):
    llevar_a(viaje_id, reloj_falso, Estado.ATRASADO)
    viajes.registrar_checkin(viaje_id, texto="todo bien")
    assert estado(viaje_id) == Estado.EN_MAR
    reloj_falso.avanzar(config.ATRASADO_A_LLAMADA_MIN + 1)
    scheduler.tick()
    assert estado(viaje_id) == Estado.EN_MAR and llamadas["llamar"] == []


# ------------------------------------------------------------------ filas 4 y 5: resultado de la llamada
def test_llamando_resultado_ok_vuelve_a_en_mar(viaje_id, reloj_falso, llamadas):
    llevar_a(viaje_id, reloj_falso, Estado.LLAMANDO)
    viajes.registrar_resultado_llamada(viaje_id, True, "ok", "están bien")
    assert estado(viaje_id) == Estado.EN_MAR
    reloj_falso.avanzar(config.ESPERA_RESULTADO_LLAMADA_MIN + 1)
    scheduler.tick()
    assert estado(viaje_id) == Estado.EN_MAR


@pytest.mark.parametrize("contesto,res", [(True, "emergencia"), (False, "no_claro"), (False, "ok")])
def test_llamando_emergencia_o_no_contesta_pasa_a_alerta(viaje_id, reloj_falso, llamadas, contesto, res):
    llevar_a(viaje_id, reloj_falso, Estado.LLAMANDO)
    viajes.registrar_resultado_llamada(viaje_id, contesto, res, "")
    assert estado(viaje_id) == Estado.ALERTA_CALETA
    assert get(viaje_id).deriva_json is not None
    assert llamadas["avisar"] == [(viaje_id, True)]


def test_llamando_no_claro_espera_y_resultado_duplicado_se_ignora(viaje_id, reloj_falso, llamadas):
    llevar_a(viaje_id, reloj_falso, Estado.LLAMANDO)
    viajes.registrar_resultado_llamada(viaje_id, True, "no_claro", "")
    assert estado(viaje_id) == Estado.LLAMANDO
    viajes.registrar_resultado_llamada(viaje_id, False, "no_claro", "")
    viajes.registrar_resultado_llamada(viaje_id, False, "no_claro", "")  # duplicado: ya no está LLAMANDO
    assert estado(viaje_id) == Estado.ALERTA_CALETA
    assert len(llamadas["avisar"]) == 1 and len(llamadas["deriva"]) == 1
    assert len(eventos(viaje_id, "resultado_llamada")) == 3


def test_llamando_10_min_sin_resultado_pasa_a_alerta(viaje_id, reloj_falso, llamadas):
    llevar_a(viaje_id, reloj_falso, Estado.LLAMANDO)
    reloj_falso.avanzar(config.ESPERA_RESULTADO_LLAMADA_MIN - 1)
    scheduler.tick()
    assert estado(viaje_id) == Estado.LLAMANDO
    reloj_falso.avanzar(1)
    scheduler.tick()
    scheduler.tick()
    assert estado(viaje_id) == Estado.ALERTA_CALETA
    assert len(llamadas["deriva"]) == 1 and len(llamadas["avisar"]) == 1
    assert get(viaje_id).deriva_json


def test_alerta_sar_llama_solo_a_embarcacion_cercana_con_posicion_reciente(
    viaje_id, reloj_falso, llamadas, monkeypatch
):
    telefonos = ["+56900000001", "+56900000002", "+56900000003", "+56900000004"]
    monkeypatch.setattr(config, "TELEFONOS_PERMITIDOS", telefonos)
    monkeypatch.setattr(config, "NUMEROS_PERMITIDOS", set(telefonos))
    viajes.registrar_checkin(viaje_id, lat=-30.2572, lon=-71.7240, texto="ubicación")
    cerca = viajes.crear_viaje(2, 2, 2, "cerca", -30.2572, -71.7240, eta_ts=T0 + timedelta(hours=5))
    viajes.registrar_checkin(cerca.id, lat=-30.2572, lon=-71.7245, texto="ubicación")
    lejos = viajes.crear_viaje(3, 3, 2, "lejos", -30.2572, -71.7240, eta_ts=T0 + timedelta(hours=5))
    viajes.registrar_checkin(lejos.id, lat=-30.2572, lon=-71.8000, texto="ubicación")
    antiguo = viajes.crear_viaje(4, 4, 2, "antiguo", -30.2572, -71.7240, eta_ts=T0 + timedelta(hours=5))
    viajes.registrar_checkin(antiguo.id, lat=-30.2572, lon=-71.7242, texto="ubicación")
    with Session(db.engine) as s:
        stale = s.get(Viaje, antiguo.id)
        stale.ultima_pos_ts = T0 - timedelta(minutes=31)
        s.add(stale)
        s.commit()
        destino = s.get(Viaje, viaje_id)
        viajes.transicionar(destino, Estado.ALERTA_SAR, "prueba", s)

    asistencia = [(to, variables) for to, modo, variables in llamadas["llamar"] if modo == "asistencia"]
    assert len(asistencia) == 1
    assert asistencia[0][0] == "+56900000002"
    assert asistencia[0][1]["embarcacion_alerta"] == "Don Lucho"
    assert asistencia[0][1]["distancia_mn"] != "desconocida"
    apoyo, = eventos(viaje_id, "apoyo_embarcaciones")
    assert apoyo.detalle_json["llamadas"][0]["viaje_id"] == cerca.id
    assert apoyo.detalle_json["llamadas"][0]["distancia_mn"] < 1


def test_alerta_sar_no_llama_si_posicion_del_alertado_es_antigua(viaje_id, reloj_falso, llamadas):
    with Session(db.engine) as s:
        target = s.get(Viaje, viaje_id)
        target.ultima_lat, target.ultima_lon = -30.2572, -71.7240
        target.ultima_pos_ts = T0 - timedelta(minutes=31)
        s.add(target)
        s.commit()
        viajes.transicionar(target, Estado.ALERTA_SAR, "prueba", s)

    assert not [c for c in llamadas["llamar"] if c[1] == "asistencia"]
    apoyo, = eventos(viaje_id, "apoyo_embarcaciones")
    assert "más de 30 minutos" in apoyo.detalle_json["motivo"]


def test_respuesta_de_llamada_de_apoyo_no_resuelve_la_alerta(viaje_id, reloj_falso, llamadas):
    with Session(db.engine) as s:
        target = s.get(Viaje, viaje_id)
        viajes.transicionar(target, Estado.ALERTA_SAR, "prueba", s)

    viajes.registrar_resultado_llamada(viaje_id, True, "ok", "puede ayudar", modo="asistencia")
    assert estado(viaje_id) == Estado.ALERTA_SAR


# ------------------------------------------------------------------ fila 6: ALERTA_CALETA → ALERTA_SAR
def test_alerta_caleta_30_min_pasa_a_sar(viaje_id, reloj_falso, llamadas):
    llevar_a(viaje_id, reloj_falso, Estado.ALERTA_CALETA)
    assert estado(viaje_id) == Estado.ALERTA_CALETA
    reloj_falso.avanzar(config.ALERTA_CALETA_A_SAR_MIN - 1)
    scheduler.tick()
    assert estado(viaje_id) == Estado.ALERTA_CALETA
    reloj_falso.avanzar(1)
    scheduler.tick()
    assert estado(viaje_id) == Estado.ALERTA_SAR
    assert len(eventos(viaje_id, "paquete_sar")) == 1


def test_boton_escalar(viaje_id, reloj_falso, llamadas):
    client = TestClient(app)
    assert client.post(f"/api/demo/escalar/{viaje_id}").status_code == 409  # está EN_MAR
    llevar_a(viaje_id, reloj_falso, Estado.ALERTA_CALETA)
    r = client.post(f"/api/demo/escalar/{viaje_id}")
    assert r.status_code == 200 and estado(viaje_id) == Estado.ALERTA_SAR


# ------------------------------------------------------------------ fila 7: emergencia desde cualquier estado
@pytest.mark.parametrize("desde", [Estado.EN_MAR, Estado.ATRASADO, Estado.LLAMANDO])
def test_emergencia_pasa_a_alerta_caleta(viaje_id, reloj_falso, llamadas, desde):
    if desde != Estado.EN_MAR:
        llevar_a(viaje_id, reloj_falso, desde)
    llamadas["whatsapp"].clear()
    viajes.marcar_emergencia(viaje_id, "nos volcamos", lat=-36.7, lon=-73.4)
    assert estado(viaje_id) == Estado.ALERTA_CALETA
    assert len(llamadas["whatsapp"]) == 1  # instrucciones
    assert llamadas["deriva"][-1][:2] == (-36.7, -73.4)  # deriva desde la posición informada
    viajes.marcar_emergencia(viaje_id, "auxilio")  # segunda vez: instrucciones sí, contactos/deriva no
    assert len(llamadas["avisar"]) == 1 and len(llamadas["deriva"]) == 1


# ------------------------------------------------------------------ fila 8: regreso desde cualquier estado activo
@pytest.mark.parametrize("desde", [Estado.EN_MAR, Estado.LLAMANDO, Estado.ALERTA_CALETA])
def test_regreso_cierra_el_viaje(viaje_id, reloj_falso, llamadas, desde):
    if desde != Estado.EN_MAR:
        llevar_a(viaje_id, reloj_falso, desde)
    viajes.registrar_regreso(viaje_id)
    assert estado(viaje_id) == Estado.REGRESADO
    reloj_falso.avanzar(500)
    scheduler.tick()
    assert estado(viaje_id) == Estado.REGRESADO


# ------------------------------------------------------------------ invariantes
def test_toda_transicion_escribe_evento(viaje_id, reloj_falso, llamadas):
    llevar_a(viaje_id, reloj_falso, Estado.ALERTA_CALETA)
    viajes.registrar_regreso(viaje_id)
    pares = [(e.detalle_json["de"], e.detalle_json["a"]) for e in eventos(viaje_id, "cambio_estado")]
    assert pares == [
        ("PLANIFICADO", "EN_MAR"),
        ("EN_MAR", "ATRASADO"),
        ("ATRASADO", "LLAMANDO"),
        ("LLAMANDO", "ALERTA_CALETA"),
        ("ALERTA_CALETA", "REGRESADO"),
    ]


def test_accion_que_falla_no_rompe_la_maquina(viaje_id, reloj_falso, llamadas, monkeypatch):
    def falla(*a, **k):
        raise RuntimeError("ElevenLabs caído")

    monkeypatch.setattr(notificaciones, "llamar", falla)
    llevar_a(viaje_id, reloj_falso, Estado.LLAMANDO)
    assert estado(viaje_id) == Estado.LLAMANDO
    (ev,) = eventos(viaje_id, "error_externo")
    assert ev.detalle_json["servicio"] == "elevenlabs" and "ElevenLabs caído" in ev.detalle_json["error"]
    assert ev.detalle_json["accion"] == "llamar"


def test_simular_silencio_dispara_atrasado_en_el_proximo_tick(viaje_id, reloj_falso, llamadas):
    client = TestClient(app)
    assert client.post(f"/api/demo/simular_silencio/{viaje_id}").status_code == 200
    scheduler.tick()
    assert estado(viaje_id) == Estado.ATRASADO
    assert client.post(f"/api/demo/simular_silencio/{viaje_id}").status_code == 409


# ------------------------------------------------------------------ viajes fantasma
def test_viaje_fantasma_con_checkin_vencido_no_cambia(reloj_falso, llamadas):
    db.usar_engine("sqlite://")
    seed(reset=True)  # los viajes del seed son fantasma
    with Session(db.engine) as s:
        v = s.get(Viaje, 1)
        assert v.fantasma
        v.checkin_pedido_ts = T0 - timedelta(hours=5)
        v.ultimo_contacto_ts = T0 - timedelta(hours=6)
        s.add(v)
        s.commit()
    reloj_falso.avanzar(24 * 60)  # también vence la ETA
    for _ in range(3):
        scheduler.tick()
    assert estado(1) == Estado.EN_MAR and estado(2) == Estado.EN_MAR
    assert llamadas == {"whatsapp": [], "llamar": [], "avisar": [], "deriva": []}
    assert [e.tipo for e in eventos(1)] == ["zarpe", "checkin"]

    r = TestClient(app).get("/api/viajes").json()
    assert len(r) == 2 and all(v["fantasma"] is True for v in r)  # el mapa los sigue viendo


def test_simular_silencio_activa_un_viaje_fantasma(reloj_falso, llamadas):
    db.usar_engine("sqlite://")
    seed(reset=True)
    assert TestClient(app).post("/api/demo/simular_silencio/1").status_code == 200
    scheduler.tick()
    assert estado(1) == Estado.ATRASADO and estado(2) == Estado.EN_MAR
