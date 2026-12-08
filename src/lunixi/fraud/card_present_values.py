"""Card-present (physical POS) wire values.

Terminal, store, cashier and card-reading details travel with the decision
request in ``point_of_sale`` (wire ``pointOfSale``, with channel
``card_present``) and flat on an ingested event. Every field is optional.

* Decision request: a value outside a dictionary is dropped by the service and
  the decision still runs, so the SDK checks only the key set.
* Event ingest: a value outside a dictionary is a 400.

There is no field for a card number, track data, PIN block or CVV, and none
must be sent: identify the card with your own digest or token
(``payment.cardFingerprint``). Ids are letters, digits and ``. _ : @ / -``
(1-128 characters); the terminal software version is letters, digits and
``. _ + -`` (1-64); amounts are minor-unit integer strings with a currency.
Same lists as the Node SDK ``fraud/card-present-values.js``.
"""

from __future__ import annotations

from typing import Tuple

__all__ = [
    "CARD_PRESENT_CHANNEL",
    "POS_OPERATION_KINDS",
    "POS_PAYMENT_INSTRUMENTS",
    "POS_ENTRY_MODES",
    "POS_CARDHOLDER_VERIFICATIONS",
    "POS_CARD_TYPES",
    "POS_TERMINAL_EVENT_TYPES",
    "POS_CASHIER_EVENT_TYPES",
    "POS_SETTLEMENT_EVENT_TYPE",
    "POS_CONTEXT_EVENT_TYPES",
    "POINT_OF_SALE_FIELDS",
    "POINT_OF_SALE_LOCATION_FIELDS",
    "POINT_OF_SALE_ORIGINAL_FIELDS",
    "POS_EVENT_FIELDS",
    "POS_SETTLEMENT_FIELDS",
]

CARD_PRESENT_CHANNEL = "card_present"

POS_OPERATION_KINDS: Tuple[str, ...] = (
    "pos_sale",
    "pos_preauth",
    "pos_preauth_close",
    "pos_void",
    "pos_refund",
    "pos_unmatched_refund",
)

POS_PAYMENT_INSTRUMENTS: Tuple[str, ...] = (
    "card",
    "meal_card",
    "gift_card",
    "city_card",
    "qr",
    "wallet",
    "cash",
    "bank_transfer",
    "other",
)

POS_ENTRY_MODES: Tuple[str, ...] = ("chip", "contactless", "swipe", "manual", "qr", "other")

POS_CARDHOLDER_VERIFICATIONS: Tuple[str, ...] = ("pin", "signature", "consumer_device", "none")

POS_CARD_TYPES: Tuple[str, ...] = ("credit", "debit", "prepaid")

#: Terminal events at event ingest. Not money movements.
POS_TERMINAL_EVENT_TYPES: Tuple[str, ...] = (
    "terminal_relocated",
    "terminal_bank_list_changed",
    "terminal_software_changed",
    "terminal_went_offline",
    "terminal_came_online",
    "terminal_paired",
    "terminal_pairing_rejected",
    "terminal_key_rotated",
)

POS_CASHIER_EVENT_TYPES: Tuple[str, ...] = ("cashier_login_failed", "cashier_locked")

#: The bank's end-of-day versus your system; needs ``settlement.bankCount`` or
#: ``settlement.bankAmount``.
POS_SETTLEMENT_EVENT_TYPE = "settlement_reported"

POS_CONTEXT_EVENT_TYPES: Tuple[str, ...] = (
    *POS_TERMINAL_EVENT_TYPES,
    *POS_CASHIER_EVENT_TYPES,
    POS_SETTLEMENT_EVENT_TYPE,
)

#: Keys of ``pointOfSale`` (wire spelling; nested objects stay camelCase).
POINT_OF_SALE_FIELDS: Tuple[str, ...] = (
    "terminalId",
    "terminalLocation",
    "storeId",
    "registerId",
    "cashierId",
    "timezone",
    "paymentInstrument",
    "entryMode",
    "cardholderVerification",
    "offlineApproved",
    "fallbackUsed",
    "cardType",
    "cardDomestic",
    "terminalSoftwareVersion",
    "original",
)

POINT_OF_SALE_LOCATION_FIELDS: Tuple[str, ...] = ("country", "city", "district")

#: The original transaction of a refund, void or pre-authorization close.
POINT_OF_SALE_ORIGINAL_FIELDS: Tuple[str, ...] = (
    "paymentId",
    "transactionRef",
    "occurredAt",
    "amount",
    "currency",
    "terminalId",
    "storeId",
    "cashierId",
    "cardFingerprint",
)

#: Card-present fields that sit flat on an ingested event.
POS_EVENT_FIELDS: Tuple[str, ...] = (
    "terminalCountry",
    "terminalCity",
    "terminalDistrict",
    "terminalTimezone",
    "terminalSoftwareVersion",
    "storeId",
    "registerId",
    "cashierId",
    "paymentInstrument",
    "entryMode",
    "cardholderVerification",
    "offlineApproved",
    "fallbackUsed",
    "cardType",
    "cardDomestic",
    "cardCountry",
    "original",
    "settlement",
)

POS_SETTLEMENT_FIELDS: Tuple[str, ...] = (
    "businessDate",
    "bankCount",
    "bankAmount",
    "systemCount",
    "systemAmount",
    "currency",
)
