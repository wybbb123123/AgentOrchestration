import json
from unittest.mock import patch

from src.sdk.client import OrchestratorClient


class _FakeResponse:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self):
        return json.dumps({"ok": True}).encode()


class TestOrchestratorClient:
    def test_trailing_slash_base_url_uses_single_api_prefix(self):
        captured_urls = []

        def fake_urlopen(request):
            captured_urls.append(request.full_url)
            return _FakeResponse()

        client = OrchestratorClient(base_url="https://example.test/", api_key="token")

        with patch("src.sdk.client.urlopen", side_effect=fake_urlopen):
            assert client.list_agents() == {"ok": True}

        assert captured_urls == ["https://example.test/api/v2/agents"]

    def test_base_url_without_trailing_slash_stays_canonical(self):
        client = OrchestratorClient(base_url="https://example.test", api_key="token")

        assert client.base_url == "https://example.test"
