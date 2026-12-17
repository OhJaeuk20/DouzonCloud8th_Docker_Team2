"""check_elasticsearch가 ES_CA_CERT를 실제로 httpx 호출에 넘기는지 확인(자체 서명 인증서 검증 누락 버그 재발 방지)."""
import httpx
import pytest

from common import deps
from common.config import Settings


@pytest.mark.anyio
async def test_check_elasticsearch_passes_ca_cert(monkeypatch):
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {"status": "green"}

    class FakeAsyncClient:
        def __init__(self, **kwargs):
            captured.update(kwargs)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url):
            return FakeResponse()

    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)

    s = Settings(es_url="https://es.example:9200", es_ca_cert="certs/es_http_ca.crt")
    await deps.check_elasticsearch(s)

    assert captured["verify"] == "certs/es_http_ca.crt"


@pytest.mark.anyio
async def test_check_elasticsearch_defaults_to_system_ca_when_unset(monkeypatch):
    captured = {}

    class FakeAsyncClient:
        def __init__(self, **kwargs):
            captured.update(kwargs)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url):
            class R:
                def raise_for_status(self):
                    pass

                def json(self):
                    return {"status": "green"}
            return R()

    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)

    s = Settings(es_url="https://es.example:9200", es_ca_cert=None)
    await deps.check_elasticsearch(s)

    assert captured["verify"] is True
