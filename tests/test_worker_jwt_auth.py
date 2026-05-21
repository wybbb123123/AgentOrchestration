import base64
import hashlib
import hmac
import json
import time

from fastapi.testclient import TestClient

from src.api.auth import AuthError, WorkerJWTAuthenticator
from src.api.server import create_app


SECRET = "test-signing-secret"


def _b64url(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode().rstrip("=")


def worker_token(**claims) -> str:
    now = int(time.time())
    payload = {
        "sub": "worker-service",
        "aud": "agent-workers",
        "scope": "agent:worker",
        "exp": now + 300,
        "workspace_roles": {"default": "worker", "workspace-a": "worker"},
    }
    payload.update(claims)
    header = {"alg": "HS256", "typ": "JWT"}
    encoded_header = _b64url(json.dumps(header, separators=(",", ":")).encode())
    encoded_payload = _b64url(json.dumps(payload, separators=(",", ":")).encode())
    signature = hmac.new(
        SECRET.encode(),
        f"{encoded_header}.{encoded_payload}".encode(),
        hashlib.sha256,
    ).digest()
    return f"{encoded_header}.{encoded_payload}.{_b64url(signature)}"


def client_for(monkeypatch) -> TestClient:
    monkeypatch.setenv("AO_JWT_SECRET", SECRET)
    return TestClient(create_app())


def test_rejects_anonymous_request(monkeypatch):
    client = client_for(monkeypatch)
    response = client.get("/api/v2/agents")
    assert response.status_code == 401


def test_rejects_expired_worker_token(monkeypatch):
    client = client_for(monkeypatch)
    token = worker_token(exp=int(time.time()) - 1)
    response = client.get("/api/v2/agents", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    assert "expired" in response.json()["detail"]


def test_rejects_revoked_worker_token(monkeypatch):
    monkeypatch.setenv("AO_REVOKED_TOKEN_IDS", "revoked-token")
    client = client_for(monkeypatch)
    token = worker_token(jti="revoked-token")
    response = client.get("/api/v2/agents", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    assert "revoked" in response.json()["detail"]


def test_rejects_wrong_jwt_audience(monkeypatch):
    client = client_for(monkeypatch)
    token = worker_token(aud="browser-clients")
    response = client.get("/api/v2/agents", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 403
    assert "audience" in response.json()["detail"]


def test_rejects_insufficient_worker_scope(monkeypatch):
    client = client_for(monkeypatch)
    token = worker_token(scope="agent:read")
    response = client.get("/api/v2/agents", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 403
    assert "scope" in response.json()["detail"]


def test_rejects_missing_workspace_role(monkeypatch):
    client = client_for(monkeypatch)
    token = worker_token(workspace_roles={"default": "viewer"})
    response = client.get("/api/v2/agents", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 403
    assert "Workspace role" in response.json()["detail"]


def test_authorized_worker_with_workspace_role_can_complete_workflow(monkeypatch):
    client = client_for(monkeypatch)
    token = worker_token(workspace_roles={"workspace-a": "worker"})
    headers = {
        "Authorization": f"Bearer {token}",
        "X-Workspace-ID": "workspace-a",
    }

    create_response = client.post(
        "/api/v2/agents",
        params={"name": "worker-a", "agent_type": "worker.processor"},
        headers=headers,
    )
    assert create_response.status_code == 200
    agent_id = create_response.json()["agent_id"]

    start_response = client.post(f"/api/v2/agents/{agent_id}/start", headers=headers)
    assert start_response.status_code == 200
    assert start_response.json() == {"status": "started"}


def test_authenticator_requires_valid_signature():
    token = worker_token()
    tampered = f"{token.rsplit('.', 1)[0]}.{_b64url(b'bad-signature')}"
    authenticator = WorkerJWTAuthenticator(signing_secret=SECRET)
    try:
        authenticator.authenticate(tampered)
    except AuthError as exc:
        assert "signature" in str(exc)
    else:
        raise AssertionError("tampered token unexpectedly authenticated")
