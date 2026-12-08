"""Local validation of the named list calls before they are sent.

A mistake fails with the offending key name instead of a 400. The value format
of each kind is checked by the gateway and reported per row
(``verdict: "invalid"``), not here.
"""

from __future__ import annotations

import datetime as _dt
import re
from typing import Any, Dict, Mapping, Optional, Sequence

from ..errors import ConfigurationError
from ..http.transport import encode_path_segment
from .named_list_values import (
    NAMED_LIST_CREATE_FIELDS,
    NAMED_LIST_ITEM_FIELDS,
    NAMED_LIST_LIMITS,
    NAMED_LIST_SLUG_PATTERN,
    NAMED_LIST_UPDATE_FIELDS,
    NAMED_LIST_VALUE_KINDS,
)

__all__ = [
    "to_list_id",
    "to_create_body",
    "to_update_body",
    "to_add_items_body",
    "to_remove_items_body",
    "to_items_query",
]

_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.IGNORECASE)


def _reject_unknown(mapping: Mapping[str, Any], allowed: Sequence[str], where: str) -> None:
    for key in mapping:
        if key not in allowed:
            raise ConfigurationError(
                f'Unknown {where} field "{key}"; the gateway rejects it with 400.'
            )


def _optional_text(
    mapping: Mapping[str, Any], key: str, limit: int, field: Optional[str] = None
) -> None:
    if key not in mapping:
        return
    value = mapping[key]
    if not isinstance(value, str) or len(value) > limit:
        raise ConfigurationError(f"{field or key} must be a string of at most {limit} characters.")


def _is_iso(value: Any) -> bool:
    if not isinstance(value, str) or not value:
        return False
    try:
        _dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def _require_call_size(count: int, what: str) -> None:
    limit = NAMED_LIST_LIMITS["itemsPerCall"]
    if count < 1 or count > limit:
        raise ConfigurationError(f"{what} must hold 1 to {limit} entries per call.")


def to_list_id(list_id: Any) -> str:
    """Validates a list id (UUID) and returns it encoded for the path."""
    if not isinstance(list_id, str) or not _UUID.fullmatch(list_id):
        raise ConfigurationError("list_id must be the list's UUID.")
    return encode_path_segment(list_id)


def to_create_body(named_list: Any) -> Dict[str, Any]:
    """``POST /named-lists`` body. The slug and value kind cannot be changed later."""
    if not isinstance(named_list, Mapping):
        raise ConfigurationError("Named list must be a mapping.")
    _reject_unknown(named_list, NAMED_LIST_CREATE_FIELDS, "named list")
    slug = named_list.get("slug")
    if not isinstance(slug, str) or not NAMED_LIST_SLUG_PATTERN.fullmatch(slug):
        raise ConfigurationError(
            "slug must start with a lowercase letter and hold 2-64 lowercase letters, digits or underscores."
        )
    label = named_list.get("label")
    if not isinstance(label, str) or not label.strip():
        raise ConfigurationError("label is required.")
    _optional_text(named_list, "label", NAMED_LIST_LIMITS["labelLength"])
    if named_list.get("valueKind") not in NAMED_LIST_VALUE_KINDS:
        raise ConfigurationError(f"valueKind must be one of: {', '.join(NAMED_LIST_VALUE_KINDS)}.")
    _optional_text(named_list, "description", NAMED_LIST_LIMITS["descriptionLength"])
    return dict(named_list)


def to_update_body(changes: Any) -> Dict[str, Any]:
    """``PATCH /named-lists/{id}`` body: ``label`` and/or ``description``."""
    if not isinstance(changes, Mapping):
        raise ConfigurationError("Named list changes must be a mapping.")
    _reject_unknown(changes, NAMED_LIST_UPDATE_FIELDS, "named list update")
    if not changes:
        raise ConfigurationError("Pass label and/or description to change.")
    _optional_text(changes, "label", NAMED_LIST_LIMITS["labelLength"])
    _optional_text(changes, "description", NAMED_LIST_LIMITS["descriptionLength"])
    return dict(changes)


def to_add_items_body(items: Any, dry_run: Optional[bool]) -> Dict[str, Any]:
    """``POST /named-lists/{id}/items`` body."""
    if not isinstance(items, (list, tuple)):
        raise ConfigurationError("items must be a list.")
    _require_call_size(len(items), "items")
    value_limit = NAMED_LIST_LIMITS["valueLength"]
    for index, item in enumerate(items):
        where = f"items[{index}]"
        if not isinstance(item, Mapping):
            raise ConfigurationError(f"{where} must be a mapping.")
        _reject_unknown(item, NAMED_LIST_ITEM_FIELDS, where)
        value = item.get("value")
        if not isinstance(value, str) or not value or len(value) > value_limit:
            raise ConfigurationError(
                f"{where}.value must be a non-empty string of at most {value_limit} characters."
            )
        _optional_text(item, "note", NAMED_LIST_LIMITS["noteLength"], f"{where}.note")
        if "expiresAt" in item and not _is_iso(item["expiresAt"]):
            raise ConfigurationError(f"{where}.expiresAt must be an ISO 8601 date-time string.")
    if dry_run is not None and not isinstance(dry_run, bool):
        raise ConfigurationError("dry_run must be a boolean.")
    body: Dict[str, Any] = {"items": [dict(item) for item in items]}
    if dry_run is not None:
        body["dryRun"] = dry_run
    return body


def to_remove_items_body(values: Any, item_ids: Any) -> Dict[str, Any]:
    """``POST /named-lists/{id}/items/remove`` body: ``values`` and/or ``itemIds``."""
    body: Dict[str, Any] = {}
    count = 0
    for key, entries in (("values", values), ("itemIds", item_ids)):
        if entries is None:
            continue
        if not isinstance(entries, (list, tuple)) or any(
            not isinstance(e, str) or not e for e in entries
        ):
            raise ConfigurationError(f"{key} must be a list of non-empty strings.")
        if key == "itemIds" and any(not _UUID.fullmatch(e) for e in entries):
            raise ConfigurationError("itemIds must hold item UUIDs.")
        body[key] = list(entries)
        count += len(entries)
    _require_call_size(count, "values and item_ids together")
    return body


def to_items_query(limit: Any, offset: Any, search: Any) -> Dict[str, Any]:
    """``GET /named-lists/{id}/items`` query."""
    query: Dict[str, Any] = {}
    page_max = NAMED_LIST_LIMITS["pageSizeMax"]
    if limit is not None:
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= page_max:
            raise ConfigurationError(f"limit must be an integer from 1 to {page_max}.")
        query["limit"] = limit
    if offset is not None:
        if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
            raise ConfigurationError("offset must be a non-negative integer.")
        query["offset"] = offset
    if search is not None and search != "":
        if not isinstance(search, str) or len(search) > NAMED_LIST_LIMITS["valueLength"]:
            raise ConfigurationError(
                f"search must be a string of at most {NAMED_LIST_LIMITS['valueLength']} characters."
            )
        query["search"] = search
    return query
