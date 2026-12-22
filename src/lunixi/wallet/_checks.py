"""Checks shared by the wallet merchant client and the wallet portal client.

Every check runs before anything leaves the process and fails with a
:class:`~lunixi.errors.ConfigurationError` that names the field, never its
value (passwords and codes included).
"""

from __future__ import annotations

import ipaddress
import re
from typing import Any, Dict, Mapping, Optional

from .._routes import compact, wire_fields
from ..errors import ConfigurationError
from ..validation import amount_minor
from .values import (
    AMOUNT_PATTERN,
    WALLET_CUSTOMER_CONTACT_EMAIL_MAX,
    WALLET_CUSTOMER_CONTACT_FIELDS,
    WALLET_IDEMPOTENCY_KEY_MAX,
    WalletAccountType,
)

__all__ = [
    "apply_rules",
    "check_fields",
    "check_customer_contact",
    "check_end_user_phone",
    "pick_query",
    "require_amount",
    "require_idempotency_key",
    "require_end_user_ip",
    "utf16_length",
]

_AMOUNT = re.compile(AMOUNT_PATTERN)
_EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")
_DIGITS = re.compile(r"\d+")
_SAFE_INTEGER = 2**53 - 1


def utf16_length(text: str) -> int:
    """The length the gateway counts: UTF-16 code units."""
    return len(text.encode("utf-16-le")) // 2


def check_fields(label: str, value: Any, required: Any, optional: Any) -> Dict[str, Any]:
    """Known fields only (unknown ones are refused), required fields present; ``None`` values dropped."""
    plain = compact(wire_fields(value, label))
    allowed = (*required, *optional)
    unknown = [key for key in plain if key not in allowed]
    if unknown:
        raise ConfigurationError(
            f"{label} does not accept {', '.join(unknown)} (the gateway rejects unknown fields)."
        )
    missing = [key for key in required if plain.get(key) is None or plain.get(key) == ""]
    if missing:
        raise ConfigurationError(f"{label} requires {', '.join(missing)}.")
    return plain


def pick_query(route_name: str, route: Mapping[str, Any], filters: Any) -> Dict[str, Any]:
    """The accepted query parameters of a route.

    Unknown filters are refused, ``requiredQuery`` must be present and the
    route's ``rules`` are applied.
    """
    allowed = route.get("query", ())
    given = compact(wire_fields(filters, f"{route_name} filters"))
    unknown = [key for key in given if key not in allowed]
    if unknown:
        raise ConfigurationError(
            f"{route_name} does not accept the filter(s) {', '.join(unknown)}."
        )
    picked = {key: given[key] for key in allowed if key in given}
    missing = [key for key in route.get("requiredQuery", ()) if picked.get(key) in (None, "")]
    if missing:
        raise ConfigurationError(f"{route_name} requires {', '.join(missing)}.")
    rules = route.get("rules")
    return apply_rules(route_name, rules, picked) if rules else picked


def apply_rules(
    route_name: str, rules: Mapping[str, Mapping[str, Any]], values: Mapping[str, Any]
) -> Dict[str, Any]:
    """Applies per-field rules to the fields that are present and returns the values to send.

    ``pattern``  a compiled expression the whole string must match, or a predicate
    ``min``/``max``  string length (UTF-16 code units, as the gateway counts)
    ``trim``     the gateway trims the value; the trimmed value is checked and sent
    ``oneOf``    one of the listed strings
    ``int``      ``{min, max}``: an integer (number or digit string), sent as a number
    ``list``     ``{max, pattern}``: a list of strings, sent comma-separated
    """
    out = dict(values)
    for field, rule in rules.items():
        if out.get(field) is None:
            continue
        out[field] = _check_rule(f"{route_name}.{field}", rule, out[field])
    return out


def _check_rule(label: str, rule: Mapping[str, Any], value: Any) -> Any:
    if "int" in rule:
        return _check_integer(label, rule["int"], value)
    if "list" in rule:
        return _check_list(label, rule["list"], value)
    if not isinstance(value, str):
        raise ConfigurationError(f"{label} must be a string.")
    text = value.strip() if rule.get("trim") else value
    length = utf16_length(text)
    if "min" in rule and length < rule["min"]:
        raise ConfigurationError(f"{label} must be at least {rule['min']} characters.")
    if "max" in rule and length > rule["max"]:
        raise ConfigurationError(f"{label} must be at most {rule['max']} characters.")
    if "oneOf" in rule and text not in rule["oneOf"]:
        raise ConfigurationError(f"{label} must be one of {', '.join(rule['oneOf'])}.")
    if "pattern" in rule and not _matches(rule["pattern"], text):
        raise ConfigurationError(f"{label} has an invalid format.")
    return text


def _matches(pattern: Any, text: str) -> bool:
    if callable(pattern):
        return bool(pattern(text))
    return pattern.fullmatch(text) is not None


def _check_integer(label: str, spec: Mapping[str, Any], value: Any) -> int:
    number: Any = value
    if isinstance(value, str) and _DIGITS.fullmatch(value):
        number = int(value)
    low = spec.get("min")
    high = spec.get("max")
    if (
        isinstance(number, bool)
        or not isinstance(number, int)
        or abs(number) > _SAFE_INTEGER
        or (low is not None and number < low)
        or (high is not None and number > high)
    ):
        bounds = (f" {low}" if low is not None else "") + (f"-{high}" if high is not None else "")
        raise ConfigurationError(f"{label} must be an integer{bounds}.")
    return number


def _check_list(label: str, spec: Mapping[str, Any], value: Any) -> str:
    items = value.split(",") if isinstance(value, str) else value
    limit = spec.get("max")
    if (
        not isinstance(items, (list, tuple))
        or len(items) == 0
        or (limit is not None and len(items) > limit)
    ):
        raise ConfigurationError(f"{label} must be a list of 1-{limit} values.")
    pattern = spec.get("pattern")
    for item in items:
        if not isinstance(item, str) or (pattern is not None and not _matches(pattern, item)):
            raise ConfigurationError(f"{label} has an invalid value.")
    return ",".join(items)


def require_amount(label: str, value: Any) -> str:
    """Minor units only, as a canonical digit string; a number or a decimal is refused."""
    if not isinstance(value, str) or not _AMOUNT.match(value):
        raise ConfigurationError(
            f'{label} must be minor units as a digit string (e.g. "12550" for 125.50).'
        )
    return amount_minor(value)


def require_idempotency_key(
    route_name: str, key: Any, pattern: Optional["re.Pattern[str]"] = None
) -> str:
    """The trimmed key: 1-128 printable ASCII characters, or ``pattern`` when the route has one."""
    value = key.strip() if isinstance(key, str) else ""
    if not value:
        raise ConfigurationError(
            f"A stable Idempotency-Key is required for {route_name}. "
            "Reuse the same key when retrying the same operation."
        )
    if pattern is not None:
        if pattern.fullmatch(value) is None:
            raise ConfigurationError(f"Idempotency-Key for {route_name} has an invalid format.")
        return value
    if len(value) > WALLET_IDEMPOTENCY_KEY_MAX or any(ord(c) < 32 or ord(c) > 126 for c in value):
        raise ConfigurationError(
            f"Idempotency-Key must be 1-{WALLET_IDEMPOTENCY_KEY_MAX} printable ASCII characters."
        )
    return value


def require_end_user_ip(value: Any) -> str:
    """``X-Lunixi-End-User-Ip``: the end user's IP as you saw it (IPv4 or IPv6), a signal only."""
    text = value.strip() if isinstance(value, str) else ""
    try:
        ipaddress.ip_address(text)
    except ValueError:
        raise ConfigurationError("end_user_ip must be an IPv4 or IPv6 address.") from None
    return text


def check_end_user_phone(route_name: str, plain: Mapping[str, Any]) -> None:
    """``phone`` is required for PERSONAL. A BUSINESS end user may be opened without
    it; then ``externalCustomerId`` is required (the wallet cannot be found by phone)."""
    phone = plain.get("phone")
    if isinstance(phone, str) and phone.strip():
        return
    account_type = plain.get("accountType")
    if account_type != WalletAccountType.BUSINESS:
        raise ConfigurationError(f"{route_name} requires phone for accountType {account_type}.")
    external = plain.get("externalCustomerId")
    if not isinstance(external, str) or external.strip() == "":
        raise ConfigurationError(
            f"{route_name} requires externalCustomerId for a BUSINESS end user without phone."
        )


def check_customer_contact(route_name: str, plain: Mapping[str, Any]) -> Dict[str, str]:
    """``customerContact: {email}`` pins the address the customer session code goes to.

    It cannot be changed through the API later. The gateway requires
    ``externalCustomerId`` and ``accountType: PERSONAL`` with it (400
    ``WALLET_VALIDATION``). The e-mail syntax itself is the gateway's call.
    """
    contact = plain.get("customerContact")
    if not isinstance(contact, Mapping):
        raise ConfigurationError(f"{route_name}.customerContact must be a mapping.")
    fields = compact(wire_fields(contact, f"{route_name}.customerContact"))
    unknown = [key for key in fields if key not in WALLET_CUSTOMER_CONTACT_FIELDS]
    if unknown:
        raise ConfigurationError(
            f"{route_name}.customerContact does not accept {', '.join(unknown)} "
            f"(only {', '.join(WALLET_CUSTOMER_CONTACT_FIELDS)})."
        )
    email = fields.get("email")
    email = email.strip() if isinstance(email, str) else ""
    if (
        not email
        or utf16_length(email) > WALLET_CUSTOMER_CONTACT_EMAIL_MAX
        or _EMAIL.fullmatch(email) is None
    ):
        raise ConfigurationError(
            f"{route_name}.customerContact.email must be an e-mail address of at most "
            f"{WALLET_CUSTOMER_CONTACT_EMAIL_MAX} characters."
        )
    external = plain.get("externalCustomerId")
    if not isinstance(external, str) or external.strip() == "":
        raise ConfigurationError(f"{route_name} requires externalCustomerId with customerContact.")
    if plain.get("accountType") != WalletAccountType.PERSONAL:
        raise ConfigurationError(
            f"{route_name} takes customerContact only with accountType PERSONAL."
        )
    return {"email": email}
