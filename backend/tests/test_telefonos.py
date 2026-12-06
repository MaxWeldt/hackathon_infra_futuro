"""normalizar_telefono siempre devuelve E.164 con "+" (y el webhook no crea pescadores duplicados)."""
import pytest
from sqlmodel import Session, select

from backend import config, db
from backend.models import Pescador, Viaje
from backend.seed import seed
from backend.servicios import notificaciones
from backend.webhooks import whatsapp


@pytest.mark.parametrize("entrada", [
    "56942165088", "+56942165088", " 56942165088", "whatsapp:+56942165088", "whatsapp: 56942165088",
    "WhatsApp:+56 9 4216 5088", "+56 9 4216-5088 ",
])
def test_normalizar_siempre_e164_con_mas(entrada):
    assert config.normalizar_telefono(entrada) == "+56942165088"


@pytest.mark.parametrize("vacio", [None, "", "   ", "whatsapp:", "+"])
def test_normalizar_vacio(vacio):
    assert config.normalizar_telefono(vacio) == ""


def test_zarpe_con_mas_perdido_es_de_jose_y_no_crea_duplicado(monkeypatch):
    """curl -d "From=whatsapp:+569..." sin codificar: el "+" llega como espacio."""
    db.usar_engine("sqlite://")
    seed(reset=True)
    whatsapp.BORRADORES.clear()
    enviados = []
    monkeypatch.setattr(notificaciones, "enviar_whatsapp", lambda to, texto, audio_url=None: enviados.append(to))
    monkeypatch.setattr(config, "WHATSAPP_REAL", True)
    monkeypatch.setattr(config, "WHATSAPP_DESTINO_DEMO", "+56942165088")
    whatsapp.procesar_mensaje("whatsapp: 56942165088", "salgo 12 millas al oeste, vamos 4, vuelvo a las 6")
    with Session(db.engine) as s:
        pescadores = s.exec(select(Pescador).where(Pescador.telefono_e164.contains("42165088"))).all()
        assert [p.nombre for p in pescadores] == ["José Contreras"]
        (v,) = s.exec(select(Viaje).where(Viaje.pescador_id == pescadores[0].id)).all()
    assert enviados == ["+56942165088"]  # la respuesta salió al número real (era el destino demo)
