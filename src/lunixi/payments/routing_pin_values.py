"""Routing pin (``routing``) and provider connections (``GET /payments/connections``).

A payment can be pinned to a provider and/or one of your connections with
``routing: {"providerCode"?, "credentialId"?, "mode"?}`` on direct payments,
checkout and marketplace intents, marketplace card charges, split payment legs,
a payment link's ``checkout.routing``, subscriptions and the installment quote.

* ``PREFER`` (the gateway's default): the first attempt goes to the target;
  when it cannot take the payment the platform routes it as usual and the
  response says so (``routing.outcome: FALLBACK`` with a ``reason``).
* ``STRICT``: only the target is used. When it cannot take the payment the
  gateway answers 422 ``payment.routing.pin_not_eligible`` before any bank
  call; with a ``credentialId`` there is no failover to another connection.

On a method other than card the provider pin is always strict (the method
block's ``providerCode`` rule); ``mode`` then applies to the connection choice.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Tuple

from ..errors import ConfigurationError
from .payment_method_values import PaymentMethod, normalize_payment_method, require_provider_code

__all__ = [
    "RoutingPinMode",
    "RoutingPinOutcome",
    "RoutingPinReason",
    "RoutingPinErrorCode",
    "RoutingPinMismatch",
    "ROUTING_PIN_FIELDS",
    "ROUTING_PIN_RESULT_FIELDS",
    "PaymentConnectionStatus",
    "PaymentConnectionEnvironment",
    "PAYMENT_CONNECTION_FIELDS",
    "LIST_PAYMENT_CONNECTIONS_OPTIONS",
    "PaymentConnectionEvents",
    "PAYMENT_CONNECTION_STATUS_CHANGED_FIELDS",
    "RoutingPin",
    "RoutingPinResult",
    "PaymentConnection",
    "PaymentConnectionStatusChanged",
    "require_routing_pin",
    "assert_routing_pin_field",
    "list_payment_connections_query",
]


class RoutingPinMode:
    """``routing.mode``: what happens when the target cannot take the payment."""

    #: The target first, then normal routing (the default).
    PREFER = "PREFER"
    #: Only the target; 422 ``payment.routing.pin_not_eligible`` otherwise.
    STRICT = "STRICT"


class RoutingPinOutcome:
    """``routing.outcome`` of a pinned payment's response, detail and webhooks.

    Also of an installment quote's ``data.routing``: with a ``STRICT`` pin whose
    target does not offer the installment ``outcome`` is ``None`` (the
    installment is answered as not offered, ``offered: false``, and ``reason``
    says why).
    """

    #: The payment went to the pinned target.
    APPLIED = "APPLIED"
    #: ``PREFER`` only: the target could not take the payment (see ``reason``).
    FALLBACK = "FALLBACK"


class RoutingPinReason:
    """``routing.reason`` of a ``FALLBACK`` and ``details.reason`` of ``pin_not_eligible``.

    The list may grow; treat an unknown value as "not eligible".
    """

    INACTIVE = "INACTIVE"
    MAINTENANCE = "MAINTENANCE"
    CAPACITY = "CAPACITY"
    ENVIRONMENT_MISMATCH = "ENVIRONMENT_MISMATCH"
    CURRENCY_NOT_SUPPORTED = "CURRENCY_NOT_SUPPORTED"
    AMOUNT_OUT_OF_RANGE = "AMOUNT_OUT_OF_RANGE"
    INSTALLMENT_NOT_AUTHORIZED = "INSTALLMENT_NOT_AUTHORIZED"
    THREE_DS_NOT_SUPPORTED = "THREE_DS_NOT_SUPPORTED"
    TWO_D_NOT_SUPPORTED = "TWO_D_NOT_SUPPORTED"
    BANK_NOT_ENABLED = "BANK_NOT_ENABLED"
    #: A card reward selection is bound to another connection (``PREFER``: the pin is dropped).
    REWARD_BINDING = "REWARD_BINDING"


class RoutingPinErrorCode:
    """Error codes of the routing pin."""

    #: 400: ``credentialId`` is not one of your connections.
    CREDENTIAL_UNKNOWN = "payment.routing.credential_unknown"
    #: 400: ``providerCode`` is not connected to your account.
    PROVIDER_NOT_CONNECTED = "payment.routing.provider_not_connected"
    #: 400: the pin does not fit the request; ``details.mismatch`` is a :class:`RoutingPinMismatch` value.
    PIN_MISMATCH = "payment.routing.pin_mismatch"
    #: 422 (``STRICT``): the target cannot take this payment; ``details.reason``. Nothing was charged.
    PIN_NOT_ELIGIBLE = "payment.routing.pin_not_eligible"
    #: 422 (``STRICT``): the pin conflicts with a card reward selection bound elsewhere.
    PIN_CONFLICT = "payment.routing.pin_conflict"
    #: 500: the payment could not be completed; nothing was charged. Retry later.
    PIN_VIOLATION = "payment.routing.pin_violation"
    #: 422: the installment quote was made with another pin (or without one).
    INSTALLMENT_QUOTE_PIN_MISMATCH = "installment.quote.pin_mismatch"


class RoutingPinMismatch:
    """``details.mismatch`` of 400 ``payment.routing.pin_mismatch``: what does not fit."""

    #: The connection (``credentialId``) does not belong to ``routing.providerCode``.
    PROVIDER_CREDENTIAL = "PROVIDER_CREDENTIAL"
    #: The method block's ``providerCode`` differs from ``routing.providerCode``.
    BLOCK_PROVIDER = "BLOCK_PROVIDER"
    #: The target does not support this payment method (or none of the checkout's methods).
    PAYMENT_METHOD = "PAYMENT_METHOD"
    #: Payment link: the target has no connection in the link's environment (``details.environment``).
    ENVIRONMENT = "ENVIRONMENT"


#: Fields of the ``routing`` request object; at least one of the first two is required.
ROUTING_PIN_FIELDS: Tuple[str, ...] = ("providerCode", "credentialId", "mode")

#: Fields of the ``routing`` result of a pinned payment.
ROUTING_PIN_RESULT_FIELDS: Tuple[str, ...] = ("requested", "outcome", "reason")


class PaymentConnectionStatus:
    """``status`` of a connection in :meth:`PaymentConnectionsClient.list` and in
    the ``payment.connection.status_changed`` event (``status``,
    ``previousStatus``; also ``DELETED``)."""

    ACTIVE = "ACTIVE"
    #: Listed so you can see why a ``STRICT`` pin to it answers 422.
    MAINTENANCE = "MAINTENANCE"
    INACTIVE = "INACTIVE"
    #: Only in the event: the connection was deleted. A deleted connection is not listed.
    DELETED = "DELETED"


class PaymentConnectionEnvironment:
    """``environment`` of a connection."""

    LIVE = "LIVE"
    TEST = "TEST"


#: Fields of one row of ``GET /payments/connections``. Secrets are never returned.
PAYMENT_CONNECTION_FIELDS: Tuple[str, ...] = (
    "credentialId",
    "providerCode",
    "providerName",
    "displayName",
    "paymentMethods",
    "environment",
    "status",
    "supports2D",
    "supports3DS",
    "installment",
    "currencies",
)

#: Options of :meth:`PaymentConnectionsClient.list`.
LIST_PAYMENT_CONNECTIONS_OPTIONS: Tuple[str, ...] = ("paymentMethod",)


class PaymentConnectionEvents:
    """Webhook event of a connection (one of the ``payment.*`` events).

    Delivered when the status of one of your connections changes (put into or
    taken out of maintenance, deactivated, reactivated or deleted), so a
    ``STRICT`` integration learns about it before a payment is refused.
    """

    STATUS_CHANGED = "payment.connection.status_changed"


#: Fields of the ``payment.connection.status_changed`` event ``data``.
PAYMENT_CONNECTION_STATUS_CHANGED_FIELDS: Tuple[str, ...] = (
    "credentialId",
    "merchantId",
    "providerCode",
    "displayName",
    "environment",
    "status",
    "previousStatus",
)


_CREDENTIAL_ID = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)
_MODES = (RoutingPinMode.PREFER, RoutingPinMode.STRICT)


def require_routing_pin(value: Any, path: str = "routing") -> Dict[str, str]:
    """Checks a ``routing`` value and returns a copy with the given fields only.

    ``value`` is a :class:`RoutingPin` or a mapping of ``providerCode`` (a
    provider code), ``credentialId`` (a connection id from
    :meth:`PaymentConnectionsClient.list` or the panel) and ``mode``
    (:class:`RoutingPinMode`; left out = ``PREFER`` on the gateway). At least
    one of ``providerCode`` and ``credentialId`` is required. Whether the
    connection is yours and belongs to the provider is checked by the gateway.
    """
    if isinstance(value, RoutingPin):
        value = value.to_dict()
    if not isinstance(value, Mapping):
        raise ConfigurationError(
            f"{path} must be a mapping such as {{'credentialId': ..., 'mode': 'STRICT'}}."
        )
    unknown = sorted(str(key) for key in value if key not in ROUTING_PIN_FIELDS)
    if unknown:
        raise ConfigurationError(
            f"Unknown {path} field(s): {', '.join(unknown)}; {path} takes {', '.join(ROUTING_PIN_FIELDS)}."
        )
    pin: Dict[str, str] = {}
    if value.get("providerCode") is not None:
        pin["providerCode"] = require_provider_code(value["providerCode"])
    if value.get("credentialId") is not None:
        credential = value["credentialId"]
        if not isinstance(credential, str) or _CREDENTIAL_ID.fullmatch(credential) is None:
            raise ConfigurationError(
                f"{path}.credentialId must be a connection id (uuid) from payments.connections.list(); "
                f"got {credential!r}."
            )
        pin["credentialId"] = credential
    if "providerCode" not in pin and "credentialId" not in pin:
        raise ConfigurationError(f"{path} needs providerCode, credentialId or both.")
    if value.get("mode") is not None:
        if value["mode"] not in _MODES:
            raise ConfigurationError(
                f"{path}.mode must be PREFER or STRICT; got {value['mode']!r}."
            )
        pin["mode"] = value["mode"]
    return pin


def assert_routing_pin_field(
    body: Mapping[str, Any],
    path: str = "routing",
    *,
    payment_method: Optional[str] = None,
    block_provider_code: Optional[str] = None,
) -> None:
    """Checks the ``routing`` field of a raw body, if present.

    With a method block that names a ``providerCode`` both codes must be equal
    (the gateway answers otherwise with 400 ``payment.routing.pin_mismatch``).
    ``BANK_TRANSFER`` takes no ``routing`` (one provider; the gateway answers 400).
    In a raw body the value is the wire mapping (:meth:`RoutingPin.to_dict`).
    """
    if not isinstance(body, Mapping) or "routing" not in body:
        return
    if body["routing"] is None:
        raise ConfigurationError(f"{path} must be a mapping; leave it out for no pin.")
    if isinstance(body["routing"], RoutingPin):
        raise ConfigurationError(
            f"{path} in a raw body must be the wire mapping: use RoutingPin.to_dict()."
        )
    pin = require_routing_pin(body["routing"], path)
    method = None if payment_method is None else normalize_payment_method(payment_method)
    if method == PaymentMethod.BANK_TRANSFER:
        raise ConfigurationError(
            f"paymentMethod BANK_TRANSFER takes no {path}: the platform picks its single provider."
        )
    if (
        block_provider_code is not None
        and "providerCode" in pin
        and pin["providerCode"] != block_provider_code
    ):
        raise ConfigurationError(
            f"{path}.providerCode ({pin['providerCode']}) must equal the method block's "
            f"providerCode ({block_provider_code})."
        )


def list_payment_connections_query(payment_method: Optional[str]) -> Optional[Dict[str, str]]:
    """Query of ``GET /payments/connections`` (``QR`` is sent as ``QR_CODE``)."""
    if payment_method is None:
        return None
    return {"paymentMethod": normalize_payment_method(payment_method)}


@dataclass(frozen=True)
class RoutingPin:
    """The ``routing`` request object; ``None`` fields are left out."""

    provider_code: Optional[str] = None
    credential_id: Optional[str] = None
    mode: Optional[str] = None

    def to_dict(self) -> Dict[str, str]:
        raw = {
            "providerCode": self.provider_code,
            "credentialId": self.credential_id,
            "mode": self.mode,
        }
        return require_routing_pin({key: value for key, value in raw.items() if value is not None})


@dataclass(frozen=True)
class RoutingPinResult:
    """``data.routing`` of a pinned payment's response, detail and webhooks, and
    of an installment quote (:meth:`PaymentsClient.installment_options`)."""

    requested: Dict[str, Any] = field(default_factory=dict)
    #: :class:`RoutingPinOutcome` value; ``""`` only in an installment quote the
    #: ``STRICT`` target does not offer.
    outcome: str = ""
    #: :class:`RoutingPinReason` value when not applied; unknown values pass through.
    reason: Optional[str] = None

    @classmethod
    def from_response(cls, response: Mapping[str, Any]) -> Optional["RoutingPinResult"]:
        """Reads ``data.routing``; ``None`` when the request carried no pin."""
        data = response.get("data", response) if isinstance(response, Mapping) else None
        routing = data.get("routing") if isinstance(data, Mapping) else None
        if not isinstance(routing, Mapping):
            return None
        requested = routing.get("requested")
        reason = routing.get("reason")
        return cls(
            requested=dict(requested) if isinstance(requested, Mapping) else {},
            outcome=str(routing.get("outcome") or ""),
            reason=None if reason is None else str(reason),
        )


@dataclass(frozen=True)
class PaymentConnection:
    """One row of ``GET /payments/connections``."""

    credential_id: str
    provider_code: str
    provider_name: str = ""
    display_name: str = ""
    payment_methods: Tuple[str, ...] = ()
    environment: str = ""
    status: str = ""
    supports_2d: bool = False
    supports_3ds: bool = False
    installment: bool = False
    currencies: Tuple[str, ...] = ()

    @classmethod
    def from_dict(cls, row: Mapping[str, Any]) -> "PaymentConnection":
        return cls(
            credential_id=str(row.get("credentialId") or ""),
            provider_code=str(row.get("providerCode") or ""),
            provider_name=str(row.get("providerName") or ""),
            display_name=str(row.get("displayName") or ""),
            payment_methods=tuple(str(code) for code in row.get("paymentMethods") or ()),
            environment=str(row.get("environment") or ""),
            status=str(row.get("status") or ""),
            supports_2d=row.get("supports2D") is True,
            supports_3ds=row.get("supports3DS") is True,
            installment=row.get("installment") is True,
            currencies=tuple(str(code) for code in row.get("currencies") or ()),
        )

    @classmethod
    def list_from_response(cls, response: Mapping[str, Any]) -> List["PaymentConnection"]:
        """The rows of a :meth:`PaymentConnectionsClient.list` answer."""
        data = response.get("data", response) if isinstance(response, Mapping) else {}
        rows = data.get("connections") if isinstance(data, Mapping) else None
        return [cls.from_dict(row) for row in rows or () if isinstance(row, Mapping)]


@dataclass(frozen=True)
class PaymentConnectionStatusChanged:
    """The connection of a verified ``payment.connection.status_changed`` webhook
    (:data:`PAYMENT_CONNECTION_STATUS_CHANGED_FIELDS`)."""

    credential_id: str
    provider_code: str
    #: The new status (a :class:`PaymentConnectionStatus` value; ``DELETED`` when deleted).
    status: str
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)
    merchant_id: str = ""
    display_name: str = ""
    #: The connection's environment (:class:`PaymentConnectionEnvironment`).
    environment: str = ""
    #: The status before the change.
    previous_status: str = ""

    @classmethod
    def from_event(
        cls, event_type: str, data: Mapping[str, Any]
    ) -> "PaymentConnectionStatusChanged":
        """``event_type`` and ``data`` of the verified event; another type raises."""
        if event_type != PaymentConnectionEvents.STATUS_CHANGED:
            raise ConfigurationError(
                f"Expected a '{PaymentConnectionEvents.STATUS_CHANGED}' event, got {event_type!r}."
            )
        payload = dict(data) if isinstance(data, Mapping) else {}
        return cls(
            credential_id=str(payload.get("credentialId") or ""),
            provider_code=str(payload.get("providerCode") or ""),
            status=str(payload.get("status") or ""),
            raw=payload,
            merchant_id=str(payload.get("merchantId") or ""),
            display_name=str(payload.get("displayName") or ""),
            environment=str(payload.get("environment") or ""),
            previous_status=str(payload.get("previousStatus") or ""),
        )
