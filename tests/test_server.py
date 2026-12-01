from fastapi.testclient import TestClient

from mediatrix.server import create_app, WEB_ROOT


def test_index_renders():
    with TestClient(create_app()) as client:
        response = client.get("/")
        assert response.status_code == 200
        assert "mediatrix" in response.text
        assert "Human-in-the-Middle Multi-LLM Collaboration" in response.text


def test_static_and_vendor_assets():
    with TestClient(create_app()) as client:
        css = client.get("/static/app.css")
        assert css.status_code == 200
        bootstrap_css = client.get("/vendor/bootstrap/css/bootstrap.min.css")
        assert bootstrap_css.status_code == 200
        assert len(bootstrap_css.content) > 1000
        bootstrap_js = client.get("/vendor/bootstrap/js/bootstrap.min.js")
        assert bootstrap_js.status_code == 200
        assert len(bootstrap_js.content) > 1000


def test_bootstrap_version_file_present():
    version = (WEB_ROOT / "vendor" / "bootstrap" / "VERSION").read_text(
        encoding="utf-8"
    )
    assert "5.3.9" in version
