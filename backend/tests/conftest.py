from datetime import timedelta

import pytest

from backend import config, db

# En tests el scheduler no corre solo: los tests llaman a tick() a mano.
config.SCHEDULER_ACTIVO = False
# Nunca tocar la DB real del PC: por defecto, DB en memoria.
db.usar_engine("sqlite://")
db.init_db()

# Tests de los dueños de cada servicio: usan la implementación real.
_REALES = {"test_riesgo", "test_deriva", "test_notificaciones"}


def riesgo_falso(lat, lon, desde, hasta, **kwargs):
    """Contrato 8.3, sin red."""
    serie = [{"ts": (desde + timedelta(hours=i)).isoformat(), "ola_m": 1.5, "viento_kn": 12, "rafaga_kn": 18}
             for i in range(6)]
    return {"semaforo": "amarillo", "razon": "Ola máx 2.3 m; ráfagas 24 kn", "max_ola_m": 2.3,
            "max_rafaga_kn": 24, "hora_peor": "11:00", "serie": serie}


def deriva_falsa(lat, lon, t0, horas=[1, 3, 6], objeto="bote_volcado", n=2000, **kwargs):
    """Contrato 8.4, sin red ni Monte Carlo."""
    def cuadrado(la, lo, d):
        return [[la + d, lo - d], [la + d, lo + d], [la - d, lo + d], [la - d, lo - d]]

    return {"t0": t0.isoformat(), "resultados": [
        {"horas": h, "centro": [lat + 0.005 * h, lon], "poligono_50": cuadrado(lat + 0.005 * h, lon, 0.01 * h),
         "poligono_90": cuadrado(lat + 0.005 * h, lon, 0.02 * h)} for h in horas]}


@pytest.fixture(autouse=True)
def _config_segura(tmp_path, monkeypatch):
    """Aunque el .env del PC tenga credenciales reales, los tests nunca envían ni consultan nada real
    (cada test puede activar lo que necesite con monkeypatch)."""
    monkeypatch.setattr(config, "ENVIOS_LOG", tmp_path / "envios.log")  # nunca escribir en logs/ del repo
    monkeypatch.setattr(config, "WHATSAPP_REAL", False)
    monkeypatch.setattr(config, "LLAMADAS_REALES", False)
    monkeypatch.setattr(config, "WHATSAPP_DESTINO_DEMO", "")
    monkeypatch.setattr(config, "NOTA_DE_VOZ", False)
    monkeypatch.setattr(config, "VELUM_API_KEY", "")
    monkeypatch.setattr(config, "ELEVENLABS_API_KEY", "")  # el preflight no consulta ElevenLabs de verdad
    monkeypatch.setattr(config, "CANAL", "whatsapp")
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "")
    monkeypatch.setattr(config, "TELEGRAM_WEBHOOK_SECRET", "")
    monkeypatch.setattr(config, "TELEFONO_SINDICATO", "")
    monkeypatch.setattr(config, "SCHEDULER_ACTIVO", False)
    # Modo demo aunque el .env diga MODO_PILOTO=true (los tests del piloto lo activan con monkeypatch)
    for nombre, valor in {"MODO_PILOTO": False, "MODO": "demo", "PILOTO_CONTACTOS": [], "PILOTO_LLAMAR_PESCADOR": True,
                          "GROQ_API_KEY": "", "DEMO_SPEED": 60.0,
                          "INTERVALO_CHECKIN_MIN_DEFAULT": 120, "GRACIA_CHECKIN_MIN": 20, "GRACIA_ETA_MIN": 30}.items():
        monkeypatch.setattr(config, nombre, valor)
    from backend.servicios import externos, stt_tts, transcripcion

    externos.ULTIMOS_ERRORES.clear()
    # Las notas de voz usan Groq Whisper; en los tests, el mock de stt_tts (y sin red). Se busca al llamar,
    # así cada test puede reemplazar stt_tts.transcribir. Los tests de Groq usan transcripcion.transcribir_groq.
    monkeypatch.setattr(transcripcion, "transcribir", lambda url, ct=None: stt_tts.transcribir(url, ct))
    # Seguimiento/reintento de llamadas: sin hilos ni consultas a ElevenLabs (los tests de reintento lo activan)
    from backend.servicios import envios

    monkeypatch.setattr(envios, "programar", lambda segundos, fn: None)
    # TestClient se identifica como "testclient": en los tests representa al dashboard abierto en el propio PC.
    # Los tests de seguridad (test_solo_local.py) usan IPs y cabeceras reales.
    from backend import seguridad

    monkeypatch.setattr(seguridad, "LOCALES", seguridad.LOCALES | {"testclient"})


@pytest.fixture(autouse=True)
def _servicios_externos_falsos(request, monkeypatch):
    """Los tests del núcleo no dependen de Open-Meteo ni de la red (rápidos y deterministas)."""
    if request.module.__name__.rsplit(".", 1)[-1] in _REALES:
        return
    from backend.servicios import deriva, riesgo

    monkeypatch.setattr(riesgo, "evaluar", riesgo_falso)
    monkeypatch.setattr(deriva, "simular", deriva_falsa)
