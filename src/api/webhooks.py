"""Webhook registration, delivery scoping, and callback URL validation."""

import os
import uuid
from dataclasses import dataclass, asdict
from ipaddress import ip_address
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlparse


class WebhookValidationError(ValueError):
    """Raised when a webhook subscription cannot be registered safely."""


@dataclass(frozen=True)
class WebhookSubscription:
    id: str
    event: str
    callback_url: str
    workspace_id: str
    enabled: bool = True
    endpoint_version: int = 1


@dataclass(frozen=True)
class WebhookDeliveryRecord:
    delivery_id: str
    subscription_id: str
    event: str
    callback_url: str
    status: str
    attempt: int


def public_subscription(subscription: WebhookSubscription) -> Dict:
    data = asdict(subscription)
    data.pop("endpoint_version", None)
    return data


def is_production_environment(environment: Optional[str] = None) -> bool:
    value = environment
    if value is None:
        value = os.getenv("APP_ENV") or os.getenv("ENVIRONMENT") or os.getenv("ENV")
    return (value or "").strip().lower() in {"prod", "production"}


def is_local_host(hostname: Optional[str]) -> bool:
    if not hostname:
        return False
    host = hostname.strip().lower()
    if host == "localhost":
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


def validate_callback_url(callback_url: str, environment: Optional[str] = None) -> None:
    parsed = urlparse(callback_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise WebhookValidationError("Webhook callback URL must be an absolute HTTP(S) URL")

    if is_production_environment(environment) and parsed.scheme != "https":
        raise WebhookValidationError("Webhook callback URLs must use HTTPS in production")

    if parsed.scheme == "http" and not is_local_host(parsed.hostname):
        raise WebhookValidationError(
            "Plain HTTP webhook callback URLs are only allowed for local development"
        )


class WebhookRegistry:
    def __init__(self):
        self._subscriptions: Dict[str, WebhookSubscription] = {}
        self._registration_index: Dict[Tuple[str, str, str], str] = {}
        self._deliveries: Dict[Tuple[str, str], WebhookDeliveryRecord] = {}

    def register(
        self,
        event: str,
        callback_url: str,
        environment: Optional[str] = None,
        workspace_id: str = "default",
    ) -> Dict:
        event_name = event.strip()
        workspace = workspace_id.strip() or "default"
        if not event_name:
            raise WebhookValidationError("Webhook event must be non-empty")
        validate_callback_url(callback_url, environment)
        registration_key = (workspace, event_name, callback_url)
        existing_id = self._registration_index.get(registration_key)
        if existing_id:
            return public_subscription(self._subscriptions[existing_id])

        subscription = WebhookSubscription(
            id=str(uuid.uuid4()),
            event=event_name,
            callback_url=callback_url,
            workspace_id=workspace,
        )
        self._subscriptions[subscription.id] = subscription
        self._registration_index[registration_key] = subscription.id
        return public_subscription(subscription)

    def disable(self, subscription_id: str, workspace_id: str = "default") -> Dict:
        subscription = self._require_subscription(subscription_id, workspace_id)
        updated = WebhookSubscription(
            id=subscription.id,
            event=subscription.event,
            callback_url=subscription.callback_url,
            workspace_id=subscription.workspace_id,
            enabled=False,
            endpoint_version=subscription.endpoint_version,
        )
        self._subscriptions[subscription_id] = updated
        return public_subscription(updated)

    def rotate_endpoint(
        self,
        subscription_id: str,
        callback_url: str,
        environment: Optional[str] = None,
        workspace_id: str = "default",
    ) -> Dict:
        subscription = self._require_subscription(subscription_id, workspace_id)
        validate_callback_url(callback_url, environment)
        old_key = (subscription.workspace_id, subscription.event, subscription.callback_url)
        self._registration_index.pop(old_key, None)
        updated = WebhookSubscription(
            id=subscription.id,
            event=subscription.event,
            callback_url=callback_url,
            workspace_id=subscription.workspace_id,
            enabled=subscription.enabled,
            endpoint_version=subscription.endpoint_version + 1,
        )
        self._subscriptions[subscription_id] = updated
        self._registration_index[
            (updated.workspace_id, updated.event, updated.callback_url)
        ] = updated.id
        return public_subscription(updated)

    def deliver(
        self,
        event: str,
        payload: Dict,
        workspace_id: str = "default",
        delivery_id: Optional[str] = None,
    ) -> List[Dict]:
        del payload
        event_name = event.strip()
        workspace = workspace_id.strip() or "default"
        if not event_name:
            raise WebhookValidationError("Webhook event must be non-empty")

        current_delivery_id = delivery_id or str(uuid.uuid4())
        records: List[Dict] = []
        for subscription in self._subscriptions.values():
            if (
                not subscription.enabled
                or subscription.event != event_name
                or subscription.workspace_id != workspace
            ):
                continue
            delivery_key = (current_delivery_id, subscription.id)
            record = self._deliveries.get(delivery_key)
            if record is None:
                record = WebhookDeliveryRecord(
                    delivery_id=current_delivery_id,
                    subscription_id=subscription.id,
                    event=event_name,
                    callback_url=subscription.callback_url,
                    status="queued",
                    attempt=1,
                )
                self._deliveries[delivery_key] = record
            records.append(asdict(record))
        return records

    def list(self) -> List[Dict]:
        return [
            public_subscription(subscription)
            for subscription in self._subscriptions.values()
        ]

    def count(self) -> int:
        return len(self._subscriptions)

    def _require_subscription(
        self,
        subscription_id: str,
        workspace_id: str,
    ) -> WebhookSubscription:
        subscription = self._subscriptions.get(subscription_id)
        if not subscription or subscription.workspace_id != (workspace_id.strip() or "default"):
            raise WebhookValidationError("Webhook subscription was not found in this workspace")
        return subscription
