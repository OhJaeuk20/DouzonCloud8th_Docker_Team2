from fastapi.testclient import TestClient

from common.app import create_app
from common.config import get_settings


def _client():
    return TestClient(create_app("test", [], []))


def test_cors_disabled_by_default(monkeypatch):
    get_settings.cache_clear()
    monkeypatch.delenv("CORS_ALLOW_ORIGINS", raising=False)
    get_settings.cache_clear()
    res = _client().get("/api/v1/health", headers={"Origin": "https://192.168.0.229"})
    assert "access-control-allow-origin" not in res.headers
    get_settings.cache_clear()


def test_cors_allows_configured_origin(monkeypatch):
    get_settings.cache_clear()
    monkeypatch.setenv("CORS_ALLOW_ORIGINS", "https://192.168.0.229")
    get_settings.cache_clear()
    res = _client().get("/api/v1/health", headers={"Origin": "https://192.168.0.229"})
    assert res.headers["access-control-allow-origin"] == "https://192.168.0.229"
    assert res.headers["access-control-allow-credentials"] == "true"
    get_settings.cache_clear()


def test_cors_rejects_other_origin(monkeypatch):
    get_settings.cache_clear()
    monkeypatch.setenv("CORS_ALLOW_ORIGINS", "https://192.168.0.229")
    get_settings.cache_clear()
    res = _client().get("/api/v1/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in res.headers
    get_settings.cache_clear()
