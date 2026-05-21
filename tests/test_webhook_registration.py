import os

from fastapi.testclient import TestClient
import pytest

from src.api.server import create_app
from src.api.webhooks import WebhookRegistry, WebhookValidationError

AUTH_HEADERS = {"Authorization": "Bearer test-token"}


class TestWebhookRegistration:
    def test_production_rejects_plain_http_callback(self):
        registry = WebhookRegistry()

        with pytest.raises(WebhookValidationError, match="HTTPS"):
            registry.register(
                "agent.completed",
                "http://example.com/webhook",
                environment="production",
            )

        assert registry.count() == 0

    def test_production_accepts_https_callback(self):
        registry = WebhookRegistry()

        subscription = registry.register(
            "agent.completed",
            "https://example.com/webhook",
            environment="production",
        )

        assert subscription["callback_url"] == "https://example.com/webhook"
        assert registry.count() == 1

    def test_development_allows_local_http_callback(self):
        registry = WebhookRegistry()

        subscription = registry.register(
            "agent.completed",
            "http://localhost:3000/webhook",
            environment="development",
        )

        assert subscription["callback_url"] == "http://localhost:3000/webhook"

    def test_development_rejects_remote_http_callback(self):
        registry = WebhookRegistry()

        with pytest.raises(WebhookValidationError, match="local development"):
            registry.register(
                "agent.completed",
                "http://example.com/webhook",
                environment="development",
            )

        assert registry.count() == 0

    @pytest.mark.parametrize(
        "callback_url",
        ["ftp://example.com/webhook", "javascript:alert(1)", "not-a-url"],
    )
    def test_rejects_non_http_absolute_urls(self, callback_url):
        registry = WebhookRegistry()

        with pytest.raises(WebhookValidationError, match="absolute HTTP"):
            registry.register("agent.completed", callback_url, environment="development")

        assert registry.count() == 0

    def test_registration_is_idempotent_after_validation(self):
        registry = WebhookRegistry()

        first = registry.register(
            "agent.completed",
            "https://example.com/webhook",
            environment="production",
            workspace_id="workspace-a",
        )
        second = registry.register(
            "agent.completed",
            "https://example.com/webhook",
            environment="production",
            workspace_id="workspace-a",
        )

        assert second == first
        assert registry.count() == 1
        assert "endpoint_version" not in first

    def test_delivery_is_scoped_to_workspace(self):
        registry = WebhookRegistry()
        workspace_a = registry.register(
            "agent.completed",
            "https://a.example.com/webhook",
            environment="production",
            workspace_id="workspace-a",
        )
        workspace_b = registry.register(
            "agent.completed",
            "https://b.example.com/webhook",
            environment="production",
            workspace_id="workspace-b",
        )

        deliveries = registry.deliver(
            "agent.completed",
            {"agent_id": "agent-1"},
            workspace_id="workspace-a",
            delivery_id="delivery-1",
        )

        assert len(deliveries) == 1
        assert deliveries[0]["subscription_id"] == workspace_a["id"]
        assert deliveries[0]["callback_url"] == "https://a.example.com/webhook"
        assert deliveries[0]["subscription_id"] != workspace_b["id"]

    def test_delivery_retry_is_idempotent(self):
        registry = WebhookRegistry()
        registry.register(
            "agent.completed",
            "https://example.com/webhook",
            environment="production",
        )

        first = registry.deliver(
            "agent.completed",
            {"attempt": 1},
            delivery_id="delivery-1",
        )
        retry = registry.deliver(
            "agent.completed",
            {"attempt": 2},
            delivery_id="delivery-1",
        )

        assert retry == first
        assert retry[0]["attempt"] == 1

    def test_disabled_and_rotated_endpoints_are_checked_before_delivery(self):
        registry = WebhookRegistry()
        subscription = registry.register(
            "agent.completed",
            "https://example.com/webhook",
            environment="production",
        )

        with pytest.raises(WebhookValidationError, match="HTTPS"):
            registry.rotate_endpoint(
                subscription["id"],
                "http://example.com/webhook",
                environment="production",
            )

        rotated = registry.rotate_endpoint(
            subscription["id"],
            "https://rotated.example.com/webhook",
            environment="production",
        )
        assert rotated["callback_url"] == "https://rotated.example.com/webhook"
        assert "endpoint_version" not in rotated

        registry.disable(subscription["id"])
        assert registry.deliver("agent.completed", {}, delivery_id="delivery-1") == []

    def test_api_rejects_plain_http_callback_in_production(self, monkeypatch):
        monkeypatch.setenv("APP_ENV", "production")
        client = TestClient(create_app())

        response = client.post(
            "/api/v2/webhooks",
            json={"event": "agent.completed", "callback_url": "http://example.com/webhook"},
            headers=AUTH_HEADERS,
        )

        assert response.status_code == 400
        assert "HTTPS" in response.json()["detail"]

    def test_api_allows_local_http_callback_outside_production(self, monkeypatch):
        monkeypatch.setenv("APP_ENV", "development")
        client = TestClient(create_app())

        response = client.post(
            "/api/v2/webhooks",
            json={"event": "agent.completed", "callback_url": "http://127.0.0.1:8080/webhook"},
            headers=AUTH_HEADERS,
        )

        assert response.status_code == 201
        assert response.json()["webhook"]["callback_url"] == "http://127.0.0.1:8080/webhook"
        os.environ.pop("APP_ENV", None)

    def test_api_delivery_is_idempotent_and_does_not_expose_internal_fields(self, monkeypatch):
        monkeypatch.setenv("APP_ENV", "production")
        client = TestClient(create_app())
        client.post(
            "/api/v2/webhooks",
            json={
                "event": "agent.completed",
                "callback_url": "https://example.com/webhook",
                "workspace_id": "workspace-a",
            },
            headers=AUTH_HEADERS,
        )

        payload = {
            "event": "agent.completed",
            "payload": {"agent_id": "agent-1"},
            "workspace_id": "workspace-a",
            "delivery_id": "delivery-api-1",
        }
        first = client.post("/api/v2/webhooks/deliver", json=payload, headers=AUTH_HEADERS)
        retry = client.post("/api/v2/webhooks/deliver", json=payload, headers=AUTH_HEADERS)

        assert first.status_code == 200
        assert retry.json() == first.json()
        delivery = first.json()["deliveries"][0]
        assert delivery["status"] == "queued"
        assert "endpoint_version" not in delivery
