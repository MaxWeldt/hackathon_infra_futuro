"""obtener_contactos y lista blanca desde .env."""
import importlib

from sqlmodel import Session

from backend import config, db
from backend.models import Pescador
from backend.seed import seed
from backend.servicios import viajes


def _viaje_de_juan():
    db.usar_engine("sqlite://")
    seed(reset=True)
    return 1  # viaje del seed de Juan Pérez (pescador 1)


def test_contactos_del_pescador(monkeypatch):
    monkeypatch.setattr(config, "TELEFONO_SINDICATO", "")
    vid = _viaje_de_juan()
    assert viajes.obtener_contactos(vid) == [{"nombre": "María Pérez", "telefono": "+56900000011", "relacion": "esposa"}]


def test_incluye_sindicato_y_normaliza(monkeypatch):
    monkeypatch.setattr(config, "TELEFONO_SINDICATO", "whatsapp:+56 9 7777 7777")
    vid = _viaje_de_juan()
    with Session(db.engine) as s:
        p = s.get(Pescador, 1)
        p.contactos_emergencia = [
            {"nombre": "María Pérez", "telefono": "whatsapp:+56900000011", "relacion": "esposa"},
            {"nombre": "María (repetida)", "telefono": "+56 9 0000 0011", "relacion": "esposa"},
            {"nombre": "Sin teléfono", "telefono": "", "relacion": "hijo"},
        ]
        s.add(p)
        s.commit()
    assert viajes.obtener_contactos(vid) == [
        {"nombre": "María Pérez", "telefono": "+56900000011", "relacion": "esposa"},
        {"nombre": "Sindicato", "telefono": "+56977777777", "relacion": "sindicato"},
    ]


def test_viaje_inexistente_sin_contactos(monkeypatch):
    monkeypatch.setattr(config, "TELEFONO_SINDICATO", "")
    _viaje_de_juan()
    assert viajes.obtener_contactos(999) == []


def test_telefonos_permitidos_desde_env(monkeypatch):
    monkeypatch.setenv("TELEFONOS_PERMITIDOS", " +56911111111, whatsapp:+56922222222 ,,+56 9 3333 3333")
    monkeypatch.setenv("WHATSAPP_DESTINO_DEMO", "")  # que el .env local (con destino demo) no se cuele en la lista
    try:
        importlib.reload(config)
        assert config.TELEFONOS_PERMITIDOS == ["+56911111111", "+56922222222", "+56933333333"]
        assert "+56922222222" in config.NUMEROS_PERMITIDOS
        monkeypatch.setenv("TELEFONOS_PERMITIDOS", "")
        importlib.reload(config)
        assert config.TELEFONOS_PERMITIDOS == [] and config.NUMEROS_PERMITIDOS == set()
    finally:
        monkeypatch.delenv("TELEFONOS_PERMITIDOS", raising=False)
        monkeypatch.delenv("WHATSAPP_DESTINO_DEMO", raising=False)
        importlib.reload(config)
        config.SCHEDULER_ACTIVO = False  # reload lo restablece desde .env; en tests va apagado


def test_seed_pescador_de_la_demo_en_vivo():
    """Celular real de la demo: caleta Tumbes, bote "Doña Rosa", esposa como contacto, sin viaje sembrado."""
    from sqlmodel import Session, select

    from backend.models import Caleta, Embarcacion, Pescador, Viaje
    from backend.seed import seed

    db.usar_engine("sqlite://")
    seed(reset=True)
    with Session(db.engine) as s:
        p = s.exec(select(Pescador).where(Pescador.telefono_e164 == "+56942165088")).one()
        assert s.get(Caleta, p.caleta_id).nombre == "Caleta Tumbes"
        (emb,) = s.exec(select(Embarcacion).where(Embarcacion.armador_id == p.id)).all()
        assert emb.nombre == "Doña Rosa"
        assert p.contactos_emergencia == [{"nombre": "Rosa Contreras", "telefono": "+56991280178", "relacion": "esposa"}]
        assert s.exec(select(Viaje).where(Viaje.pescador_id == p.id)).all() == []  # zarpa en vivo
