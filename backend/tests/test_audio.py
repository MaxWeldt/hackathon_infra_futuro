from types import SimpleNamespace

from fastapi.testclient import TestClient

from backend import config
from backend.main import app
from backend.routers import audio

client = TestClient(app)


def test_transcribir_audio(monkeypatch):
    llamada = {}

    class Transcriptions:
        def create(self, **kwargs):
            llamada.update(kwargs)
            return SimpleNamespace(text="zarpo con cuatro tripulantes")

    monkeypatch.setattr(config, "GROQ_API_KEY", "test-key")
    monkeypatch.setattr(
        audio,
        "Groq",
        lambda api_key: SimpleNamespace(audio=SimpleNamespace(transcriptions=Transcriptions())),
    )

    respuesta = client.post(
        "/transcribir",
        files={"audio": ("prueba.mp3", b"contenido de audio", "audio/mpeg")},
    )

    assert respuesta.status_code == 200
    assert respuesta.json() == {"texto": "zarpo con cuatro tripulantes"}
    assert llamada == {
        "file": ("prueba.mp3", b"contenido de audio"),
        "model": "whisper-large-v3-turbo",
        "language": "es",
        "response_format": "json",
    }


def test_transcribir_sin_api_key(monkeypatch):
    monkeypatch.setattr(config, "GROQ_API_KEY", "")

    respuesta = client.post("/transcribir", files={"audio": ("prueba.mp3", b"audio")})

    assert respuesta.status_code == 503


def test_transcribir_audio_vacio(monkeypatch):
    monkeypatch.setattr(config, "GROQ_API_KEY", "test-key")

    respuesta = client.post("/transcribir", files={"audio": ("prueba.mp3", b"")})

    assert respuesta.status_code == 400
