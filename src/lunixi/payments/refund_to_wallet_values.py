"""Refund to wallet — ``POST /api/v1/payments/{id}/refund-to-wallet`` and the read-only ``…/eligibility``.

Permission ``payment:refund-to-wallet``, signed. Source of truth:
nest-payment-gateway ``apps/api-gateway/src/payments/controllers/refund-to-wallet.controller.ts``,
``apps/api-gateway/src/payments/dtos/refund-to-wallet.dto.ts`` and
``libs/proto/payment/payment-mgmt.proto`` (``RefundToWalletEligibilityResponse``).
"""

from __future__ import annotations

from typing import Any, Dict, Mapping, Tuple

from ..errors import ConfigurationError
from ..validation import amount_minor

__all__ = [
    "REFUND_TO_WALLET_FIELDS",
    "REFUND_TO_WALLET_ELIGIBILITY_FIELDS",
    "WALLET_PARTIAL_REFUND_UNSUPPORTED",
    "RefundToWalletMatchStrength",
    "RefundToWalletMatchedBy",
    "RefundToWalletEligibilityReason",
    "refund_to_wallet_body",
]

#: Body members of ``payments.refund_to_wallet()`` (gateway ``RefundToWalletDto``).
REFUND_TO_WALLET_FIELDS: Tuple[str, ...] = ("amount", "reason", "programId", "customerId")

#: Body members of ``payments.refund_to_wallet_eligibility()`` (gateway ``RefundToWalletEligibilityDto``).
REFUND_TO_WALLET_ELIGIBILITY_FIELDS: Tuple[str, ...] = ("customerId", "programId")

#: A payment paid with the wallet is refunded only in full: a partial ``refund()`` is answered with this code.
WALLET_PARTIAL_REFUND_UNSUPPORTED = "payment.refund.wallet_partial_unsupported"

_SNAKE = {"program_id": "programId", "customer_id": "customerId"}


class RefundToWalletMatchStrength:
    """``matchStrength`` of an eligibility answer."""

    #: Found by your ``customerId`` inside the wallet program.
    STRONG = "STRONG"
    #: Found only by the phone recorded on the order.
    WEAK = "WEAK"
    NONE = "NONE"


class RefundToWalletMatchedBy:
    """``matchedBy`` of an eligibility answer."""

    CUSTOMER_ID = "CUSTOMER_ID"
    PHONE = "PHONE"
    NONE = "NONE"


class RefundToWalletEligibilityReason:
    """``reason`` of an eligibility answer."""

    MATCHED = "MATCHED"
    #: No ``customerId`` and no phone on the order.
    NO_CANDIDATE = "NO_CANDIDATE"
    NOT_FOUND = "NOT_FOUND"
    #: The wallet could not be asked; the refund would go to the card.
    LOOKUP_UNAVAILABLE = "LOOKUP_UNAVAILABLE"
    #: Marketplace / split payments are refunded to the card.
    MARKETPLACE_EXCLUDED = "MARKETPLACE_EXCLUDED"
    #: Only a LIVE payment can be refunded to a wallet.
    WALLET_REQUIRES_LIVE_PAYMENT = "WALLET_REQUIRES_LIVE_PAYMENT"


def refund_to_wallet_body(
    request: Any, fields: Mapping[str, Any], allowed: Tuple[str, ...], operation: str
) -> Dict[str, str]:
    """Only ``allowed`` members (camelCase or snake_case), ``amount`` a positive minor-unit string, others non-empty text."""
    if request is not None and not isinstance(request, Mapping):
        raise ConfigurationError(f"{operation} request must be a mapping.")
    merged: Dict[str, Any] = {}
    for source in (request or {}, fields):
        for key, value in source.items():
            wire = _SNAKE.get(key, key)
            if wire in merged:
                raise ConfigurationError(f"{operation}: {wire} is given twice.")
            merged[wire] = value
    unknown = [key for key in merged if key not in allowed]
    if unknown:
        raise ConfigurationError(
            f"{operation} does not accept {', '.join(unknown)} "
            f"(only {', '.join(allowed)}; the gateway rejects unknown fields)."
        )
    body: Dict[str, str] = {}
    for field in allowed:
        value = merged.get(field)
        if value is None:
            continue
        if field == "amount":
            try:
                body["amount"] = amount_minor(value)
            except ConfigurationError:
                raise ConfigurationError(
                    f"{operation}.amount must be a positive canonical minor-unit string."
                ) from None
            continue
        if not isinstance(value, str) or value.strip() == "":
            raise ConfigurationError(f"{operation}.{field} must be a non-empty string.")
        body[field] = value
    return body
