from fastapi import FastAPI
from fastapi.testclient import TestClient

import src.api.routes as routes_module
from src.agent import AgentRegistry
from src.api.routes import router


def _client(monkeypatch):
    monkeypatch.setattr(routes_module, "registry", AgentRegistry())
    app = FastAPI()
    app.include_router(router, prefix="/api/v2")
    return TestClient(app)


def test_register_agent_accepts_safe_https_callback_url(monkeypatch):
    client = _client(monkeypatch)

    response = client.post(
        "/api/v2/agents",
        params={"name": "worker", "agent_type": "integration.webhook"},
        json={"callback_url": "https://hooks.example.com/agent/ready"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "registered"
    assert routes_module.registry.count() == 1


def test_register_agent_rejects_unsafe_callback_url_before_mutation(monkeypatch):
    client = _client(monkeypatch)

    response = client.post(
        "/api/v2/agents",
        params={"name": "worker", "agent_type": "integration.webhook"},
        json={"callback_url": "http://127.0.0.1/callback"},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Unsafe callback URL"
    assert routes_module.registry.count() == 0


def test_register_agent_rejects_malformed_callback_urls(monkeypatch):
    client = _client(monkeypatch)

    response = client.post(
        "/api/v2/agents",
        params={"name": "worker", "agent_type": "integration.webhook"},
        json={"callback_urls": ["https://hooks.example.com/ready", "not-a-url"]},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Unsafe callback URL"
    assert routes_module.registry.count() == 0
