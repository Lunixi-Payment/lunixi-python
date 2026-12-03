"""The routing pin of a subscription (``routing`` of the read model) and the
``subscription.routing_pin_blocked`` webhook."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Mapping, Optional

from ..errors import ConfigurationError
from .values import SubscriptionEvents

__all__ = ["SubscriptionRouting", "SubscriptionRoutingPinBlocked"]


def _text(value: Any) -> Optional[str]:
    return value if isinstance(value, str) and value != "" else None


def _pin(value: Any) -> Dict[str, str]:
    """The given fields of a pin (``providerCode``, ``credentialId``, ``mode``)."""
    if not isinstance(value, Mapping):
        return {}
    return {
        key: value[key] for key in ("providerCode", "credentialId", "mode") if _text(value.get(key))
    }


@dataclass(frozen=True)
class SubscriptionRouting:
    """``routing`` of a subscription with a pin (:data:`SUBSCRIPTION_ROUTING_FIELDS`)."""

    #: The pin of the charges (given fields only).
    requested: Dict[str, str] = field(default_factory=dict)
    #: ``True`` while the charges are stopped by the pin.
    blocked: bool = False
    #: ``payment.routing.*`` error code of the block.
    block_code: Optional[str] = None
    #: A ``RoutingPinReason`` value, or ``None``.
    block_reason: Optional[str] = None
    #: ISO-8601 time the block was first seen.
    blocked_at: Optional[str] = None

    @classmethod
    def from_subscription(cls, subscription: Mapping[str, Any]) -> Optional["SubscriptionRouting"]:
        """Reads ``routing`` of a subscription (or of a response's ``data``); ``None`` without a pin."""
        data = subscription.get("data", subscription) if isinstance(subscription, Mapping) else None
        routing = data.get("routing") if isinstance(data, Mapping) else None
        if not isinstance(routing, Mapping):
            return None
        block = routing.get("blocked")
        block = block if isinstance(block, Mapping) else None
        return cls(
            requested=_pin(routing.get("requested")),
            blocked=block is not None,
            block_code=_text(block.get("code")) if block else None,
            block_reason=_text(block.get("reason")) if block else None,
            blocked_at=_text(block.get("at")) if block else None,
        )


@dataclass(frozen=True)
class SubscriptionRoutingPinBlocked:
    """``data`` of a verified ``subscription.routing_pin_blocked`` webhook
    (:data:`SUBSCRIPTION_ROUTING_PIN_BLOCKED_FIELDS`)."""

    subscription_id: str
    invoice_id: str
    #: The pin (given fields only).
    routing: Dict[str, str]
    #: ``payment.routing.*`` error code.
    code: str
    reason: Optional[str] = None
    blocked_at: Optional[str] = None
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_event(
        cls, event_type: str, data: Mapping[str, Any]
    ) -> "SubscriptionRoutingPinBlocked":
        """``event_type`` and ``data`` of the verified event; another type raises."""
        if event_type != SubscriptionEvents.ROUTING_PIN_BLOCKED:
            raise ConfigurationError(
                f"Expected a '{SubscriptionEvents.ROUTING_PIN_BLOCKED}' event, got {event_type!r}."
            )
        payload = dict(data) if isinstance(data, Mapping) else {}
        return cls(
            subscription_id=str(payload.get("subscriptionId") or ""),
            invoice_id=str(payload.get("invoiceId") or ""),
            routing=_pin(payload.get("routing")),
            code=str(payload.get("code") or ""),
            reason=_text(payload.get("reason")),
            blocked_at=_text(payload.get("blockedAt")),
            raw=payload,
        )
