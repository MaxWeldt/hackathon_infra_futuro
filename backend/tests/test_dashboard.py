"""El backend sirve el dashboard compilado (dashboard/dist) sin tapar la API."""
import pytest
from fastapi.testclient import TestClient

from backend import config, db
from backend.main import app
from backend.seed import seed
from backend.servicios import preflight

HTML = "<!doctype html><html><body><div id=root></div>Pirigüín dashboard</body></html>"


@pytest.fixture()
def dist(tmp_path, monkeypatch):
    d = tmp_path / "dist"
    (d / "assets").mkdir(parents=True)
    (d / "index.html").write_text(HTML, encoding="utf-8")
    (d / "assets" / "index-abc123.js").write_text("console.log('ok')", encoding="utf-8")
    (d / "favicon.svg").write_text("<svg/>", encoding="utf-8")
    monkeypatch.setattr(config, "DASHBOARD_DIST", d)
    db.usar_engine("sqlite://")
    seed(reset=True)
    return d


def test_spa_en_raiz_sar_y_rutas_del_dashboard(dist):
    c = TestClient(app)
    for ruta in ("/", "/sar/1", "/sar/999", "/viajes/2/detalle"):
        r = c.get(ruta)
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/html"), ruta
        assert "Pirigüín dashboard" in r.text
    assert c.get("/assets/index-abc123.js").text == "console.log('ok')"
    assert c.get("/favicon.svg").text == "<svg/>"


def test_no_tapa_la_api(dist):
    c = TestClient(app)
    r = c.get("/api/viajes")
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/json")
    assert isinstance(r.json(), (list, dict))
    assert c.get("/health").json() == {"ok": True}
    assert c.get("/openapi.json").json()["info"]["title"] == config.NOMBRE_PRODUCTO
    assert "swagger" in c.get("/docs").text.lower()
    assert c.get("/api/viajes/9999").status_code == 404
    for ruta in ("/api/no-existe", "/webhooks/no-existe", "/static/no-existe.mp3"):
        r = c.get(ruta)
        assert r.status_code == 404 and "html" not in r.headers["content-type"], ruta
    assert c.post("/webhooks/whatsapp", data={"From": "", "Body": ""}).text == "<Response></Response>"


def test_no_sale_de_dist(dist):
    (dist.parent / "secreto.txt").write_text("no", encoding="utf-8")
    r = TestClient(app).get("/..%2Fsecreto.txt")
    assert "no" != r.text and r.status_code in (200, 404)


def test_sin_dist_la_api_funciona_y_el_preflight_avisa(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DASHBOARD_DIST", tmp_path / "no-existe")
    db.usar_engine("sqlite://")
    seed(reset=True)
    c = TestClient(app)
    assert c.get("/").status_code == 404
    assert c.get("/assets/index-abc123.js").status_code == 404
    assert c.get("/api/viajes").status_code == 200
    chk = preflight.check_dashboard()
    assert chk["estado"] == "⚠️" and not chk["bloqueante"]


def test_preflight_con_dist_muestra_fecha_del_build(dist):
    chk = preflight.check_dashboard()
    assert chk["estado"] == "✅" and "Build del" in chk["detalle"] and "1 assets" in chk["detalle"]
