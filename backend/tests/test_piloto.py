"""MODO_PILOTO (Tongoy, pescadores reales): reloj real y controles de demo bloqueados, inscripción por
Telegram con embarcación, contactos reemplazados por PILOTO_CONTACTOS (nunca una familia real), llamadas
solo al equipo o al pescador, transcripción real, export sin secretos, respaldo y preflight."""
import importlib
import sqlite3
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from backend import config, db, reloj
from backend.main import app
from backend.models import Caleta, Embarcacion, Estado, Evento, Pescador, Viaje
from backend.routers import piloto
from backend.seed import seed
from backend.servicios import envios, notificaciones, preflight, stt_tts, telegram, transcripcion, viajes
from backend.webhooks import telegram as tg_webhook
from backend.webhooks import whatsapp

EQUIPO = ["+56911111111", "+56922222222"]
JOSE, ROSA = "+56942165088", "+56991280178"  # Rosa: contacto REAL de José en el seed: nunca se la llama
NUEVO, CHAT_NUEVO = "+56955554444", 777
TOKEN = "123456789:AAH-token-de-prueba-largo-xxxxxxxxxx"
ZARPE = "salgo de tongoy 8 millas al oeste, vamos 3, vuelvo a las 2"


@pytest.fixture()
def pil(monkeypatch):
    db.usar_engine("sqlite://")
    seed(reset=True, piloto=False)  # con José y Rosa: para probar que la familia real no se usa
    whatsapp.BORRADORES.clear()
    for k, v in {"MODO_PILOTO": True, "MODO": "piloto", "PILOTO_CONTACTOS": list(EQUIPO), "CANAL": "telegram",
                 "TELEFONO_SINDICATO": EQUIPO[0], "LLAMADAS_REALES": True, "TELEGRAM_BOT_TOKEN": TOKEN,
                 "TELEGRAM_WEBHOOK_SECRET": "s", "TELEFONOS_PERMITIDOS": [*EQUIPO, ROSA],
                 "NUMEROS_PERMITIDOS": {*EQUIPO, ROSA}, "GROQ_API_KEY": "gsk_prueba_123456"}.items():
        monkeypatch.setattr(config, k, v)
    reg = {"tg": [], "llamar": []}
    monkeypatch.setattr(telegram, "api", lambda m, **p: reg["tg"].append((m, p)) or
                        ({"file_path": "voice/f.oga"} if m == "getFile" else {"message_id": 1}))
    monkeypatch.setattr(notificaciones, "llamar", lambda to, modo, v: reg["llamar"].append((to, modo)) or f"c-{to}")
    monkeypatch.setattr(notificaciones, "enviar_whatsapp", lambda *a, **k: pytest.fail("piloto: sin WhatsApp"))
    monkeypatch.setattr(stt_tts, "transcribir", lambda *a: pytest.fail("nunca la transcripción simulada"))
    monkeypatch.setattr(transcripcion, "transcribir", transcripcion.transcribir_groq)  # la real (Groq)
    return reg


_uid = iter(range(70_000, 10**6))


def _tg(chat=CHAT_NUEVO, nombre=("Juan", "Rojas"), **msg):
    m = {"message_id": 1, "chat": {"id": chat, "type": "private"},
         "from": {"id": chat, "first_name": nombre[0], "last_name": nombre[1]}, **msg}
    return TestClient(app).post("/webhooks/telegram", json={"update_id": next(_uid), "message": m},
                                headers={"X-Telegram-Bot-Api-Secret-Token": "s"})


def _contacto(chat, tel):
    return _tg(chat=chat, contact={"phone_number": tel.lstrip("+"), "user_id": chat, "first_name": "X"})


def _a(reg, chat):
    return [p["text"] for m, p in reg["tg"] if m == "sendMessage" and p["chat_id"] == chat]


def _pescador(tel):
    with Session(db.engine) as s:
        return s.exec(select(Pescador).where(Pescador.telefono_e164 == tel)).first()


def _viaje_de(tel) -> Viaje:
    with Session(db.engine) as s:
        return s.exec(select(Viaje).where(Viaje.pescador_id == _pescador(tel).id)).one()


def _a_estado(vid, *estados):
    for e in estados:
        with viajes.LOCK, Session(db.engine, expire_on_commit=False) as s:
            viajes.transicionar(s.get(Viaje, vid), e, "test", s)


# ------------------------------------------------------------------ configuración
def test_env_de_piloto(monkeypatch):
    antes = dict(vars(config))
    monkeypatch.setenv("MODO_PILOTO", "true")
    monkeypatch.setenv("PILOTO_CONTACTOS", " +569 1111 1111, 56922222222 ")
    monkeypatch.setenv("PILOTO_LLAMAR_PESCADOR", "false")
    monkeypatch.setenv("DEMO_SPEED", "60")
    monkeypatch.setenv("TELEFONO_SINDICATO", "+56900000000")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    try:
        importlib.reload(config)
        assert config.MODO == "piloto" and config.DEMO_SPEED == 1
        assert (config.INTERVALO_CHECKIN_MIN_DEFAULT, config.GRACIA_CHECKIN_MIN, config.GRACIA_ETA_MIN) == (120, 45, 60)
        assert config.PILOTO_CONTACTOS == EQUIPO and config.TELEFONO_SINDICATO == EQUIPO[0]
        assert config.PILOTO_LLAMAR_PESCADOR is False
        assert config.DATABASE_URL.endswith("/piriguin_piloto.db")  # nunca la base de la demo
        monkeypatch.setenv("MODO_PILOTO", "false")
        importlib.reload(config)
        assert config.MODO == "demo" and config.DATABASE_URL.endswith("/piriguin.db")
    finally:
        vars(config).update(antes)


def test_controles_de_demo_responden_409_y_reloj_expone_el_modo(pil):
    c = TestClient(app)
    for ruta in ("/api/demo/reset", "/api/demo/avanzar?minutos=10", "/api/demo/velocidad?x=60",
                 "/api/demo/simular_silencio/1"):
        r = c.post(ruta)
        assert r.status_code == 409 and "MODO_PILOTO" in r.json()["detail"], ruta
    assert c.get("/api/reloj").json()["modo"] == "piloto"
    assert c.post("/api/demo/escalar/9999").status_code == 404  # escalar (humano en el loop) sigue disponible


def test_reloj_modo_demo():
    assert TestClient(app).get("/api/reloj").json()["modo"] == "demo"


def test_seed_del_piloto_solo_caletas():
    db.usar_engine("sqlite://")
    seed(reset=True, piloto=True)
    with Session(db.engine) as s:
        assert s.exec(select(Caleta)).first().nombre == "Caleta Tongoy"
        assert s.exec(select(Pescador)).all() == [] and s.exec(select(Viaje)).all() == []


# ------------------------------------------------------------------ inscripción por Telegram
def test_numero_nuevo_se_inscribe_con_su_nombre_y_su_embarcacion(pil):
    _tg(text="/start")
    _contacto(CHAT_NUEVO, NUEVO)
    p = _pescador(NUEVO)
    assert p.nombre == "Juan Rojas" and p.telegram_chat_id == CHAT_NUEVO and p.contactos_emergencia == []
    with Session(db.engine) as s:
        assert s.get(Caleta, p.caleta_id).nombre == "Caleta Tongoy"
    assert _a(pil, CHAT_NUEVO)[-1].endswith("¿Cómo se llama su embarcación?")

    _tg(text="Se llama La Esperanza")
    with Session(db.engine) as s:
        assert [e.nombre for e in s.exec(select(Embarcacion).where(Embarcacion.armador_id == p.id))] == ["La Esperanza"]
    bienvenida = _a(pil, CHAT_NUEVO)[-1]
    assert bienvenida.startswith("Anotado: su embarcación es «La Esperanza».")
    assert "audio" in bienvenida and "«ok»" in bienvenida and "«llegamos»" in bienvenida
    assert bienvenida.endswith("Es una prueba: no reemplaza sus medidas de seguridad habituales.")

    _tg(text=ZARPE)  # ya con embarcación: el zarpe sigue el pipeline normal
    v = _viaje_de(NUEVO)
    assert v.estado == Estado.EN_MAR and v.intervalo_checkin_min == config.INTERVALO_CHECKIN_MIN_DEFAULT
    with Session(db.engine) as s:
        assert s.get(Embarcacion, v.embarcacion_id).nombre == "La Esperanza"


def test_pescador_existente_se_saluda_por_su_nombre(pil):
    _contacto(4242, JOSE)
    assert _pescador(JOSE).telegram_chat_id == 4242
    texto = _a(pil, 4242)[-1]
    assert texto.startswith("Hola de nuevo, José Contreras.") and "Es una prueba" in texto
    with Session(db.engine) as s:
        assert len(s.exec(select(Pescador).where(Pescador.telefono_e164 == JOSE)).all()) == 1


def test_nombre_explicito_en_zarpe_actualiza_embarcacion_existente(pil):
    _contacto(4242, JOSE)
    _tg(chat=4242, text="Salgo 8 millas al oeste, vamos 3, vuelvo a las 2, mi bote se llama La Esperanza")

    viaje = _viaje_de(JOSE)
    assert viaje.tripulantes == 3 and viaje.estado == Estado.EN_MAR
    with Session(db.engine) as s:
        assert s.get(Embarcacion, viaje.embarcacion_id).nombre == "La Esperanza"


def test_integrante_del_equipo_vincula_su_chat_para_recibir_alertas(pil):
    _contacto(9001, EQUIPO[1])
    assert _a(pil, 9001)[-1].startswith("Listo, Juan Rojas. Este chat es del equipo")
    _tg(chat=9001, text="hola")  # no se toma como nombre de embarcación
    with Session(db.engine) as s:
        assert s.exec(select(Embarcacion).where(Embarcacion.armador_id == _pescador(EQUIPO[1]).id)).all() == []
    _contacto(4242, JOSE)
    _tg(chat=4242, text=ZARPE)
    vid = _viaje_de(JOSE).id
    _a_estado(vid, Estado.ATRASADO, Estado.LLAMANDO, Estado.ALERTA_CALETA)
    alerta = _a(pil, 9001)[-1]  # la alerta le llega por Telegram, diciendo de quién se trata
    assert "PILOTO" in alerta and "José Contreras" in alerta and "Doña Rosa" in alerta and JOSE in alerta
    assert (EQUIPO[1], "familia") in pil["llamar"]  # y además la llamada (alerta: llamar_tambien)


def test_esperando_embarcacion_una_emergencia_igual_alerta(pil):
    _contacto(CHAT_NUEVO, NUEVO)
    _tg(text="auxilio nos volcamos")
    assert _viaje_de(NUEVO).estado == Estado.ALERTA_CALETA


@pytest.mark.parametrize("texto,esperado", [
    ("Doña Rosa", "Doña Rosa"), ("mi bote se llama el tongoyino", "El tongoyino"),
    ("mi barco se llama el tongoyino", "El tongoyino"), ("«Santa Rosa II».", "Santa Rosa II"),
    ("ok", None), ("llegamos", None), ("salgo 8 millas al oeste", None), ("auxilio", None), ("/start", None),
])
def test_nombre_embarcacion(texto, esperado):
    assert tg_webhook.nombre_embarcacion(texto) == esperado


# ------------------------------------------------------------------ seguridad: nunca a familias reales
def test_contactos_reemplazados_por_el_equipo(pil):
    _contacto(4242, JOSE)
    _tg(chat=4242, text=ZARPE)
    vid = _viaje_de(JOSE).id
    assert [c["telefono"] for c in viajes.obtener_contactos(vid)] == EQUIPO
    _a_estado(vid, Estado.ATRASADO, Estado.LLAMANDO, Estado.ALERTA_CALETA, Estado.ALERTA_SAR)
    llamados = [to for to, _ in pil["llamar"]]
    assert ROSA not in llamados and set(llamados) <= {JOSE, *EQUIPO}
    assert (JOSE, "pescador") in pil["llamar"] and set(EQUIPO) <= set(llamados)
    with Session(db.engine) as s:
        sar = s.exec(select(Evento).where(Evento.viaje_id == vid, Evento.tipo == "paquete_sar")).one()
        assert sar.detalle_json["destino"] == EQUIPO[0]


def test_sin_permiso_no_se_llama_al_pescador(pil, monkeypatch):
    monkeypatch.setattr(config, "PILOTO_LLAMAR_PESCADOR", False)
    _contacto(4242, JOSE)
    _tg(chat=4242, text=ZARPE)
    _a_estado(_viaje_de(JOSE).id, Estado.ATRASADO, Estado.LLAMANDO)
    assert pil["llamar"] == [] and _viaje_de(JOSE).llamada_id is None


@pytest.mark.parametrize("llamadas_reales", [True, False])
def test_nunca_se_llama_fuera_del_equipo(pil, monkeypatch, llamadas_reales):
    monkeypatch.setattr(config, "LLAMADAS_REALES", llamadas_reales)
    assert envios.llamar(ROSA, "familia", {}) is None  # en la lista blanca, pero no es del equipo
    assert envios.llamar("+56933333333", "pescador", {}) is None  # no es pescador inscrito
    assert pil["llamar"] == []
    monkeypatch.setattr(config, "TELEFONOS_PERMITIDOS", [EQUIPO[1]])
    monkeypatch.setattr(config, "NUMEROS_PERMITIDOS", {EQUIPO[1]})
    assert envios.permiso_piloto(EQUIPO[0], "familia")[0] is False  # del equipo pero fuera de la lista blanca
    assert envios.permiso_piloto(EQUIPO[1], "familia")[0] is True


def test_llamadas_de_apoyo_en_piloto_exigen_opt_in_y_lista_blanca(pil, monkeypatch):
    candidato = "+56933333333"
    monkeypatch.setattr(config, "PILOTO_CONTACTOS", [candidato])
    monkeypatch.setattr(config, "TELEFONOS_PERMITIDOS", [candidato])
    monkeypatch.setattr(config, "NUMEROS_PERMITIDOS", {candidato})
    assert envios.permiso_piloto(candidato, "asistencia")[0] is False
    monkeypatch.setattr(config, "PILOTO_LLAMAR_EMBARCACIONES_CERCANAS", True)
    assert envios.permiso_piloto(candidato, "asistencia")[0] is True
    assert envios.permiso_piloto("+56933333334", "asistencia")[0] is False


def test_llamar_al_pescador_lo_habilita_en_el_transporte(pil):
    _contacto(4242, JOSE)
    config.TELEFONOS_PERMITIDOS.remove(ROSA)
    assert envios.llamar(JOSE, "pescador", {}) == f"c-{JOSE}"
    assert JOSE in config.TELEFONOS_PERMITIDOS


# ------------------------------------------------------------------ transcripción real
def test_nota_de_voz_usa_whisper_no_el_mock(pil, monkeypatch):
    pedidos = []
    monkeypatch.setattr(transcripcion, "descargar", lambda url: pedidos.append(url) or b"OggS")
    monkeypatch.setattr(transcripcion, "_groq", lambda nombre, audio: ZARPE)
    _contacto(4242, JOSE)
    _tg(chat=4242, voice={"file_id": "f1", "mime_type": "audio/ogg", "duration": 3})
    assert _viaje_de(JOSE).zona_desc.startswith("8 millas") and TOKEN in pedidos[0]


def test_sin_groq_pide_que_escriba(pil, monkeypatch):
    monkeypatch.setattr(config, "GROQ_API_KEY", "")
    _contacto(4242, JOSE)
    _tg(chat=4242, voice={"file_id": "f1", "mime_type": "audio/ogg"})
    assert _a(pil, 4242)[-1] == whatsapp.TXT_NO_ENTENDI_AUDIO
    with Session(db.engine) as s:
        assert s.exec(select(Viaje).where(Viaje.pescador_id == _pescador(JOSE).id)).all() == []


def test_error_de_transcripcion_sin_token(pil, monkeypatch):
    def falla(url):
        raise RuntimeError(f"404 para {url}")

    monkeypatch.setattr(transcripcion, "descargar", falla)
    with pytest.raises(RuntimeError) as e:
        transcripcion.transcribir(f"https://api.telegram.org/file/bot{TOKEN}/voice/f.oga", "audio/ogg")
    assert TOKEN not in str(e.value) and "<TOKEN>" in str(e.value)


# ------------------------------------------------------------------ export y respaldo
def test_export_local_sin_secretos(pil):
    _contacto(4242, JOSE)
    _tg(chat=4242, text=ZARPE)
    with viajes.LOCK, Session(db.engine) as s:
        viajes._evento(s, _viaje_de(JOSE).id, "error_externo", error=f"GET https://api.telegram.org/bot{TOKEN}/getFile")
        s.commit()
    r = TestClient(app, client=("127.0.0.1", 5000)).get("/api/piloto/export")
    assert r.status_code == 200
    d = r.json()
    assert d["modo"] == "piloto" and d["totales"]["viajes"] == 3 and d["totales"]["pescadores"] >= 5
    assert TOKEN not in r.text and "<SECRETO>" in r.text and "gsk_prueba_123456" not in r.text
    assert all("telegram_chat_id" not in p for p in d["pescadores"])
    assert next(p for p in d["pescadores"] if p["telefono_e164"] == JOSE)["telegram_vinculado"] is True


@pytest.mark.parametrize("cliente,cabeceras", [(("8.8.8.8", 1), {}), (("127.0.0.1", 1), {"X-Forwarded-For": "8.8.8.8"})])
def test_export_solo_desde_el_servidor(pil, cliente, cabeceras):
    assert TestClient(app, client=cliente).get("/api/piloto/export", headers=cabeceras).status_code == 403


def test_respaldo_consistente(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MODO", "piloto")
    db.usar_engine(f"sqlite:///{(tmp_path / 'p.db').as_posix()}")
    seed(reset=True, piloto=True)
    copia = db.respaldar(tmp_path / "backups")
    assert copia.parent == tmp_path / "backups" and copia.name.startswith("piriguin_piloto_") and copia.suffix == ".db"
    with sqlite3.connect(copia) as con:
        assert con.execute("select nombre from caleta order by id").fetchone()[0] == "Caleta Tongoy"
    db.usar_engine("sqlite://")
    with pytest.raises(FileNotFoundError):
        db.respaldar(tmp_path)


def test_script_de_respaldo(tmp_path, monkeypatch, capsys):
    import runpy

    db.usar_engine(f"sqlite:///{(tmp_path / 'p.db').as_posix()}")
    seed(reset=True, piloto=True)
    monkeypatch.setattr(config, "BACKUPS_DIR", tmp_path / "b")
    modulo = runpy.run_path("scripts/backup_db.py")
    assert modulo["main"]([]) == 0 and len(list((tmp_path / "b").glob("piriguin_demo_*.db"))) == 1
    db.usar_engine("sqlite://")


def test_esquema_viejo_en_piloto_no_borra_datos(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MODO_PILOTO", True)
    ruta = tmp_path / "vieja.db"
    with sqlite3.connect(ruta) as con:
        con.execute("create table caleta (id integer primary key, nombre varchar, lat float, lon float, capitania varchar)")
        con.execute("create table pescador (id integer primary key, nombre varchar, telefono_e164 varchar, "
                    "caleta_id integer, contactos_emergencia json)")
        con.execute("insert into caleta values (1, 'Caleta Tongoy', -30.25, -71.49, 'Coquimbo')")
        con.execute("insert into pescador values (1, 'Real', '+56955554444', 1, '[]')")
    db.usar_engine(f"sqlite:///{ruta.as_posix()}")
    db.init_db()
    with Session(db.engine) as s:
        p = s.exec(select(Pescador)).one()
        assert p.nombre == "Real" and p.telegram_chat_id is None  # columna nueva agregada, dato intacto
    db.usar_engine("sqlite://")


# ------------------------------------------------------------------ preflight
def test_preflight_del_piloto(pil, monkeypatch):
    monkeypatch.setattr(config, "DEMO_SPEED", 1.0)
    monkeypatch.setattr(preflight, "_http_get", lambda url, **k: type("R", (), {
        "status_code": 200, "json": lambda self: {"data": [{"id": transcripcion.MODELO}]}})())
    reloj.reset()
    assert preflight.check_modo()["estado"] == preflight.OK and "PILOTO" in preflight.check_modo()["detalle"]
    r = preflight.check_reloj()
    assert r["estado"] == preflight.OK and r["detalle"].startswith("Hora real")
    c = preflight.check_piloto_contactos()
    assert c["estado"] == preflight.OK and EQUIPO[0] in c["detalle"]
    assert preflight.check_transcripcion()["estado"] == preflight.OK
    assert preflight.check_sindicato()["detalle"].startswith(EQUIPO[0])

    monkeypatch.setattr(config, "TELEFONOS_PERMITIDOS", [EQUIPO[0]])
    c = preflight.check_piloto_contactos()
    assert c["estado"] == preflight.FALLA and c["bloqueante"] and EQUIPO[1] in c["detalle"]
    monkeypatch.setattr(config, "PILOTO_CONTACTOS", [])
    assert preflight.check_piloto_contactos()["estado"] == preflight.FALLA
    monkeypatch.setattr(config, "DEMO_SPEED", 60.0)
    assert preflight.check_reloj()["estado"] == preflight.FALLA
    monkeypatch.setattr(config, "CANAL", "whatsapp")
    assert preflight.check_modo()["estado"] == preflight.FALLA
    monkeypatch.setattr(config, "GROQ_API_KEY", "")
    assert preflight.check_transcripcion()["estado"] == preflight.FALLA


def test_preflight_completo_trae_el_modo(pil, monkeypatch):
    monkeypatch.setattr(preflight, "_http_get", lambda url, **k: (_ for _ in ()).throw(RuntimeError("sin red")))
    r = preflight.preflight()
    assert r["modo"] == "piloto" and r["hora_real"]
    assert {"Modo", "Contactos del piloto", "Transcripción de audio", "Reloj"} <= {c["check"] for c in r["checks"]}
