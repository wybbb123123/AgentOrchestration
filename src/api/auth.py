"""Authentication helpers for API worker requests."""

import base64
import binascii
import hashlib
import hmac
import json
import os
import time
from dataclasses import dataclass
from typing import Any, Dict, Iterable, Optional, Set


class AuthError(Exception):
    def __init__(self, message: str, status_code: int = 401):
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class AuthContext:
    subject: str
    audience: Set[str]
    scopes: Set[str]
    workspace_id: str
    workspace_role: str
    token_id: Optional[str] = None


def _b64url_decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    try:
        return base64.urlsafe_b64decode((value + padding).encode())
    except (binascii.Error, ValueError) as exc:
        raise AuthError("Malformed JWT") from exc


def _json_b64url_decode(value: str) -> Dict[str, Any]:
    try:
        return json.loads(_b64url_decode(value).decode())
    except (ValueError, json.JSONDecodeError) as exc:
        raise AuthError("Malformed JWT") from exc


def _coerce_set(value: Any) -> Set[str]:
    if value is None:
        return set()
    if isinstance(value, str):
        return {part for part in value.split() if part}
    if isinstance(value, Iterable):
        return {str(part) for part in value if str(part)}
    return {str(value)}


class WorkerJWTAuthenticator:
    def __init__(
        self,
        expected_audience: str = "agent-workers",
        required_scope: str = "agent:worker",
        signing_secret: Optional[str] = None,
        revoked_token_ids: Optional[Iterable[str]] = None,
        now: Optional[float] = None,
    ):
        self.expected_audience = expected_audience
        self.required_scope = required_scope
        self.signing_secret = signing_secret if signing_secret is not None else os.getenv("AO_JWT_SECRET")
        self.revoked_token_ids = set(revoked_token_ids or _coerce_set(os.getenv("AO_REVOKED_TOKEN_IDS")))
        self.now = time.time() if now is None else now

    @classmethod
    def from_environment(cls) -> "WorkerJWTAuthenticator":
        return cls(
            expected_audience=os.getenv("AO_WORKER_JWT_AUDIENCE", "agent-workers"),
            required_scope=os.getenv("AO_WORKER_REQUIRED_SCOPE", "agent:worker"),
        )

    def authenticate(self, token: str, workspace_id: str = "default") -> AuthContext:
        header, payload = self._decode_and_verify(token)
        if header.get("alg") != "HS256":
            raise AuthError("Unsupported JWT algorithm")

        subject = payload.get("sub") or payload.get("client_id")
        if not subject:
            raise AuthError("Anonymous principals are not allowed")

        token_id = payload.get("jti")
        if token_id and token_id in self.revoked_token_ids:
            raise AuthError("Token has been revoked")

        expires_at = payload.get("exp")
        if expires_at is None or float(expires_at) <= self.now:
            raise AuthError("Token is expired")

        not_before = payload.get("nbf")
        if not_before is not None and float(not_before) > self.now:
            raise AuthError("Token is not active yet")

        audiences = _coerce_set(payload.get("aud"))
        if self.expected_audience not in audiences:
            raise AuthError("JWT audience is not allowed", status_code=403)

        scopes = _coerce_set(payload.get("scope")) | _coerce_set(payload.get("scp"))
        if self.required_scope not in scopes:
            raise AuthError("Token scope is insufficient", status_code=403)

        workspace = (workspace_id or "default").strip() or "default"
        role = self._workspace_role(payload, workspace)
        if role not in {"worker", "admin", "owner"}:
            raise AuthError("Workspace role is insufficient", status_code=403)

        return AuthContext(
            subject=str(subject),
            audience=audiences,
            scopes=scopes,
            workspace_id=workspace,
            workspace_role=role,
            token_id=str(token_id) if token_id else None,
        )

    def _decode_and_verify(self, token: str) -> tuple[Dict[str, Any], Dict[str, Any]]:
        parts = token.split(".")
        if len(parts) != 3:
            raise AuthError("Expected a JWT bearer token")
        header = _json_b64url_decode(parts[0])
        payload = _json_b64url_decode(parts[1])
        if not self.signing_secret:
            raise AuthError("JWT signing secret is not configured")
        expected = hmac.new(
            self.signing_secret.encode(),
            f"{parts[0]}.{parts[1]}".encode(),
            hashlib.sha256,
        ).digest()
        actual = _b64url_decode(parts[2])
        if not hmac.compare_digest(expected, actual):
            raise AuthError("JWT signature is invalid")
        return header, payload

    def _workspace_role(self, payload: Dict[str, Any], workspace: str) -> str:
        workspace_roles = payload.get("workspace_roles") or {}
        if isinstance(workspace_roles, dict):
            role = workspace_roles.get(workspace)
            if role:
                return str(role)
        return str(payload.get("workspace_role", ""))
