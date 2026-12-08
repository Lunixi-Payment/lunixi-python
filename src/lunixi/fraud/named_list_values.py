"""Named lists — wire values of ``/api/v1/fraud/named-lists``.

A named list is referenced in a rule value as ``@list:<slug>`` and resolved at
decision time, so a change reaches decisions without republishing the flow.
These values are identical to the lists every other Lunixi SDK publishes.
"""

from __future__ import annotations

import re
from typing import Dict, Tuple

__all__ = [
    "NAMED_LIST_VALUE_KINDS",
    "NAMED_LIST_PERSONAL_DATA_KINDS",
    "NAMED_LIST_ITEM_VERDICTS",
    "NAMED_LIST_ITEM_REASONS",
    "NAMED_LIST_SCOPES",
    "NAMED_LIST_STATUSES",
    "NAMED_LIST_CREATE_FIELDS",
    "NAMED_LIST_UPDATE_FIELDS",
    "NAMED_LIST_ITEM_FIELDS",
    "NAMED_LIST_REMOVE_FIELDS",
    "NAMED_LIST_REFERENCE_PREFIX",
    "NAMED_LIST_SLUG_PATTERN",
    "NAMED_LIST_LIMITS",
]

NAMED_LIST_VALUE_KINDS: Tuple[str, ...] = (
    "country",
    "currency",
    "mcc",
    "bin",
    "ip",
    "asn",
    "customer_id",
    "terminal_id",
    "text",
    "email",
    "phone",
    "tc_number",
    "card_fingerprint",
)

#: Stored only as a keyed digest plus a mask; returned masked.
NAMED_LIST_PERSONAL_DATA_KINDS: Tuple[str, ...] = (
    "email",
    "phone",
    "tc_number",
    "card_fingerprint",
)

#: Per-row result of ``add_items``.
NAMED_LIST_ITEM_VERDICTS: Tuple[str, ...] = (
    "new",
    "duplicate_in_request",
    "already_listed",
    "invalid",
)

#: ``reason`` of an ``invalid`` row.
NAMED_LIST_ITEM_REASONS: Tuple[str, ...] = ("invalid_value", "note_too_long", "invalid_expires_at")

NAMED_LIST_SCOPES: Tuple[str, ...] = ("platform", "merchant")
NAMED_LIST_STATUSES: Tuple[str, ...] = ("ACTIVE", "ARCHIVED")

NAMED_LIST_CREATE_FIELDS: Tuple[str, ...] = ("slug", "label", "valueKind", "description")
NAMED_LIST_UPDATE_FIELDS: Tuple[str, ...] = ("label", "description")
NAMED_LIST_ITEM_FIELDS: Tuple[str, ...] = ("value", "note", "expiresAt")
NAMED_LIST_REMOVE_FIELDS: Tuple[str, ...] = ("values", "itemIds")

NAMED_LIST_REFERENCE_PREFIX = "@list:"
NAMED_LIST_SLUG_PATTERN = re.compile(r"^[a-z][a-z0-9_]{1,63}$")

NAMED_LIST_LIMITS: Dict[str, int] = {
    "listsPerMerchant": 200,
    "itemsPerList": 100000,
    "itemsPerCall": 5000,
    "labelLength": 120,
    "descriptionLength": 500,
    "noteLength": 200,
    "valueLength": 256,
    "pageSizeMax": 500,
}
