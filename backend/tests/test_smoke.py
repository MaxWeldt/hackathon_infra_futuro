from fastapi.testclient import TestClient

from backend.main import app

client = TestClient(app)


def test_health():
    assert client.get("/health").json() == {"ok": True}


def test_riesgo_router():
    """Solo el cableado del router (el servicio real lo prueba test_riesgo.py de Rafa)."""
    r = client.get("/api/riesgo", params={"lat": -36.62, "lon": -73.33,
                                         "desde": "2026-12-05T08:00:00", "hasta": "2026-12-05T14:00:00"})
    assert r.status_code == 200
    assert {"semaforo", "razon", "max_ola_m", "max_rafaga_kn", "hora_peor", "serie"} <= r.json().keys()


def test_deriva_mock():
    r = client.post("/api/deriva", json={"lat": -36.62, "lon": -73.33, "t0": "2026-12-05T08:00:00"})
    assert r.status_code == 200 and len(r.json()["resultados"]) == 3


def test_whatsapp_twiml():
    r = client.post("/webhooks/whatsapp", data={"From": "whatsapp:+56900000000", "Body": "hola"})
    assert r.status_code == 200 and r.text.startswith("<Response>")


def test_nombre_producto_y_utf8():
    r = client.get("/openapi.json")
    assert r.json()["info"]["title"] == "Pirigüín"
    assert "charset=utf-8" in r.headers["content-type"] or r.headers["content-type"] == "application/json"
    r = client.get("/health")
    assert r.headers["content-type"] == "application/json; charset=utf-8"
    r = client.post("/webhooks/whatsapp", data={"From": "whatsapp:+56900000000", "Body": "pingüino ñandú"})
    assert "charset=utf-8" in r.headers["content-type"]
