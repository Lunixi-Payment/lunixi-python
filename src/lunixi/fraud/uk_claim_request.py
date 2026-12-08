"""Local validation of a UK APP reimbursement claim before it is sent.

The claim body is checked against the gateway contract so a mistake fails with
the offending key name instead of a 400. Currency is GBP only; amounts are
canonical minor-unit strings, never JSON numbers.
"""

from __future__ import annotations

import datetime as _dt
import re
from typing import Any, Dict, Mapping, Sequence

from ..errors import ConfigurationError
from .uk_claim_values import (
    UK_CLAIM_FIELDS,
    UK_CLAIM_PAYER_TYPES,
    UK_CLAIM_PAYMENT_FIELDS,
    UK_CLAIM_REPORTED_BY,
    UK_CLAIM_ROLES,
    UK_CLAIM_SCAM_TYPES,
    UK_CLAIM_SCHEMES,
)

__all__ = ["ACTOR_ID_PATTERN", "to_actor_id", "to_uk_claim_body"]

#: ``X-Actor-Id``: the analyst recording the claim (1-64 characters, no ``:``).
ACTOR_ID_PATTERN = re.compile(r"^[A-Za-z0-9._@+-]{1,64}$")

_POSITIVE_MINOR = re.compile(r"^[1-9][0-9]*$")
_NONNEGATIVE_MINOR = re.compile(r"^(0|[1-9][0-9]*)$")
_MAX_PAYMENTS = 200
_MAX_LINKED_CLAIMS = 20


def to_actor_id(actor_id: Any, who: str = "the analyst recording the claim") -> str:
    """Validates the ``X-Actor-Id`` value and returns it trimmed."""
    value = actor_id.strip() if isinstance(actor_id, str) else ""
    if not ACTOR_ID_PATTERN.fullmatch(value):
        raise ConfigurationError(
            f"actor_id (X-Actor-Id) is required: {who}, "
            "1-64 characters of letters, digits and . _ @ + -"
        )
    return value


def to_uk_claim_body(claim: Any) -> Dict[str, Any]:
    """Validates a claim body and returns a copy of it, keys unchanged.

    Raises:
        ConfigurationError: for an unknown field, a missing ``role`` /
            ``reportedAt``, a value outside its list, a numeric amount, a
            non-GBP currency or a ``payments`` list outside 1-200 entries.
    """
    if not isinstance(claim, Mapping):
        raise ConfigurationError("UK claim must be a mapping.")
    _reject_unknown(claim, UK_CLAIM_FIELDS, "UK claim")
    _require_one_of(claim, "role", UK_CLAIM_ROLES, "role")
    if "role" not in claim:
        raise ConfigurationError("role is required (sending | receiving).")
    _require_iso(claim.get("reportedAt"), "reportedAt")
    _require_one_of(claim, "payerType", UK_CLAIM_PAYER_TYPES, "payerType")
    _require_one_of(claim, "reportedBy", UK_CLAIM_REPORTED_BY, "reportedBy")
    _require_one_of(claim, "scamType", UK_CLAIM_SCAM_TYPES, "scamType")
    if "currency" in claim and claim["currency"] != "GBP":
        raise ConfigurationError("UK reimbursement claims are GBP only.")
    if "payerStaffCount" in claim:
        staff = claim["payerStaffCount"]
        if isinstance(staff, bool) or not isinstance(staff, int) or staff < 0:
            raise ConfigurationError("payerStaffCount must be a non-negative integer.")
    _require_minor(
        claim,
        "payerTurnoverOrBalanceEurMinor",
        _NONNEGATIVE_MINOR,
        "payerTurnoverOrBalanceEurMinor",
    )
    _require_minor(
        claim, "payerAnnualIncomeGbpMinor", _NONNEGATIVE_MINOR, "payerAnnualIncomeGbpMinor"
    )
    if "linkedClaimIds" in claim:
        linked = claim["linkedClaimIds"]
        if not isinstance(linked, (list, tuple)) or len(linked) > _MAX_LINKED_CLAIMS:
            raise ConfigurationError(
                f"linkedClaimIds must be a list of at most {_MAX_LINKED_CLAIMS} ids."
            )

    payments = claim.get("payments")
    if not isinstance(payments, (list, tuple)) or not 1 <= len(payments) <= _MAX_PAYMENTS:
        raise ConfigurationError(f"payments must be a list of 1 to {_MAX_PAYMENTS} payments.")
    for index, payment in enumerate(payments):
        where = f"payments[{index}]"
        if not isinstance(payment, Mapping):
            raise ConfigurationError(f"{where} must be a mapping.")
        _reject_unknown(payment, UK_CLAIM_PAYMENT_FIELDS, where)
        _require_iso(payment.get("executedAt"), f"{where}.executedAt")
        if "amountMinor" not in payment:
            raise ConfigurationError(f"{where}.amountMinor is required.")
        _require_minor(payment, "amountMinor", _POSITIVE_MINOR, f"{where}.amountMinor")
        _require_one_of(payment, "scheme", UK_CLAIM_SCHEMES, f"{where}.scheme")

    body = dict(claim)
    body["payments"] = [dict(payment) for payment in payments]
    if "linkedClaimIds" in body:
        body["linkedClaimIds"] = list(body["linkedClaimIds"])
    return body


def _reject_unknown(values: Mapping[str, Any], allowed: Sequence[str], where: str) -> None:
    for key in values:
        if key not in allowed:
            raise ConfigurationError(
                f'Unknown {where} field "{key}"; the gateway rejects it with 400.'
            )


def _require_one_of(
    values: Mapping[str, Any], key: str, allowed: Sequence[str], field: str
) -> None:
    if key in values and values[key] not in allowed:
        raise ConfigurationError(f"{field} must be one of: {', '.join(allowed)}.")


def _require_iso(value: Any, field: str) -> None:
    if not isinstance(value, str) or value.strip() == "":
        raise ConfigurationError(f"{field} must be an ISO 8601 date-time string.")
    stamp = value.strip()
    if stamp.endswith(("Z", "z")):
        stamp = stamp[:-1] + "+00:00"
    try:
        _dt.datetime.fromisoformat(stamp)
    except ValueError:
        raise ConfigurationError(f"{field} must be an ISO 8601 date-time string.") from None


def _require_minor(
    values: Mapping[str, Any], key: str, pattern: "re.Pattern[str]", field: str
) -> None:
    if key not in values:
        return
    value = values[key]
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ConfigurationError(
            f'{field} must be a minor-unit integer string (e.g. "250000"), not a number.'
        )
