"""The basket of a wallet payment, collection or merchant dynamic QR, checked before sending.

Checked here: the QR type rule, a non-empty list of at most 200 items, known
fields only, the required fields, minor-unit amounts, the ``itemType``,
``unit``, ``quantity`` and ``vatRate`` formats, the ``orderDescription``
length, and that the prices add up to ``amount``. The gateway also checks
``unitPrice`` x ``quantity`` - ``discountAmount`` = ``price``, barcode check
digits, https links and the 128 KB size (400 ``WALLET_BASKET_INVALID`` /
``WALLET_BASKET_TOO_LARGE``).
"""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Any, Dict, Mapping

from .._routes import compact, wire_fields
from ..errors import ConfigurationError
from ..validation import amount_minor
from .values import (
    WALLET_BASKET_AMOUNT_FIELDS,
    WALLET_BASKET_ITEM_FIELDS,
    WALLET_BASKET_MAX_ITEMS,
    WALLET_BASKET_QUANTITY_PATTERN,
    WALLET_BASKET_VAT_RATE_PATTERN,
    WALLET_ORDER_DESCRIPTION_MAX,
    WalletBasketUnit,
    WalletQrType,
)

__all__ = ["check_basket"]

_ITEM_TYPES = ("PHYSICAL", "VIRTUAL")
_REQUIRED = tuple(WALLET_BASKET_ITEM_FIELDS["required"])
_ALLOWED = (*_REQUIRED, *WALLET_BASKET_ITEM_FIELDS["optional"])
_QUANTITY = re.compile(WALLET_BASKET_QUANTITY_PATTERN)
_VAT_RATE = re.compile(WALLET_BASKET_VAT_RATE_PATTERN)


def check_basket(route_name: str, body: Dict[str, Any]) -> Dict[str, Any]:
    """``body`` with ``basketItems`` as plain dicts; a ``ConfigurationError`` names the field."""
    items = body.get("basketItems")
    has_description = "orderDescription" in body
    if route_name == "createQr":
        takes_basket = body.get("qrType") == WalletQrType.MERCHANT_DYNAMIC
        if not takes_basket and (items is not None or has_description):
            raise ConfigurationError(
                "createQr takes basketItems and orderDescription only with qrType "
                f"{WalletQrType.MERCHANT_DYNAMIC}."
            )
        if takes_basket and items is None:
            raise ConfigurationError(
                f"createQr requires basketItems with qrType {WalletQrType.MERCHANT_DYNAMIC}."
            )
    if items is None:
        if has_description:
            raise ConfigurationError(
                f"{route_name}.orderDescription is sent with basketItems only."
            )
        return body
    if not isinstance(items, (list, tuple)) or len(items) == 0:
        raise ConfigurationError(f"{route_name}.basketItems must be a non-empty list.")
    if len(items) > WALLET_BASKET_MAX_ITEMS:
        raise ConfigurationError(
            f"{route_name}.basketItems takes at most {WALLET_BASKET_MAX_ITEMS} items."
        )
    checked = [
        _check_item(f"{route_name}.basketItems[{index}]", item) for index, item in enumerate(items)
    ]
    if has_description:
        _check_description(route_name, body["orderDescription"])
    amount = body.get("amount")
    if isinstance(amount, str):
        total = sum(int(item["price"]) for item in checked)
        if total != int(amount):
            raise ConfigurationError(
                f"{route_name}: the basket item prices add up to {total}, not to amount "
                f"{amount}; they must be equal."
            )
    return {**body, "basketItems": checked}


def _check_item(label: str, item: Any) -> Dict[str, Any]:
    if not isinstance(item, Mapping):
        raise ConfigurationError(f"{label} must be a mapping.")
    plain = compact(wire_fields(item, label))
    unknown = [key for key in plain if key not in _ALLOWED]
    if unknown:
        raise ConfigurationError(
            f"{label} does not accept {', '.join(unknown)} (the gateway rejects unknown fields)."
        )
    missing = [key for key in _REQUIRED if plain.get(key) is None or plain.get(key) == ""]
    if missing:
        raise ConfigurationError(f"{label} requires {', '.join(missing)}.")
    for field in WALLET_BASKET_AMOUNT_FIELDS:
        if field in plain:
            plain[field] = _amount(f"{label}.{field}", plain[field])
    if plain["itemType"] not in _ITEM_TYPES:
        raise ConfigurationError(f"{label}.itemType must be one of {', '.join(_ITEM_TYPES)}.")
    if "unit" in plain and plain["unit"] not in WalletBasketUnit.ALL:
        raise ConfigurationError(f"{label}.unit must be one of {', '.join(WalletBasketUnit.ALL)}.")
    if "quantity" in plain and not _is_quantity(plain["quantity"]):
        raise ConfigurationError(
            f"{label}.quantity must be a positive decimal string with at most 3 fraction "
            'digits (e.g. "2", "0.75").'
        )
    if "vatRate" in plain and not _is_vat_rate(plain["vatRate"]):
        raise ConfigurationError(
            f'{label}.vatRate must be a percentage string between 0 and 100 (e.g. "20", "8.5").'
        )
    return plain


def _amount(label: str, value: Any) -> str:
    try:
        return amount_minor(value, positive=False)
    except ConfigurationError:
        raise ConfigurationError(
            f'{label} must be minor units as a digit string (e.g. "12550" for 125.50).'
        ) from None


def _is_quantity(value: Any) -> bool:
    if not isinstance(value, str) or _QUANTITY.fullmatch(value) is None:
        return False
    return Decimal(value) > 0


def _is_vat_rate(value: Any) -> bool:
    if not isinstance(value, str) or _VAT_RATE.fullmatch(value) is None:
        return False
    return Decimal(value) <= 100


def _check_description(route_name: str, text: Any) -> None:
    if (
        not isinstance(text, str)
        or text.strip() == ""
        or text.strip() != text
        or len(text) > WALLET_ORDER_DESCRIPTION_MAX
    ):
        raise ConfigurationError(
            f"{route_name}.orderDescription must be 1-{WALLET_ORDER_DESCRIPTION_MAX} characters "
            "without leading or trailing spaces."
        )
