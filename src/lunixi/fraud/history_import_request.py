"""Local validation of the history import calls before they are sent.

A mistake fails with the offending key name instead of a 400. Rows are checked
to be mappings with known fields (event rows follow the live event contract and
are only checked to be mappings); everything else is checked by the server row
by row (a bad row is rejected with a code, not the batch).
"""

from __future__ import annotations

import re
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple

from ..errors import ConfigurationError
from ..http.transport import encode_path_segment
from .history_import_values import (
    HISTORY_IMPORT_CREATE_FIELDS,
    HISTORY_IMPORT_CUSTOMER_PROFILE_FIELDS,
    HISTORY_IMPORT_KINDS,
    HISTORY_IMPORT_LABEL_FIELDS,
    HISTORY_IMPORT_LIMITS,
    HISTORY_IMPORT_LIST_ENTRY_FIELDS,
    HISTORY_IMPORT_STATUSES,
    HISTORY_IMPORT_TIMESTAMP_PATTERN,
)

__all__ = [
    "BATCH_KINDS",
    "batch_spec",
    "to_job_id",
    "to_create_body",
    "to_batch_body",
    "to_batch_seq",
    "to_list_query",
    "to_rejections_query",
]

_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.IGNORECASE)
_NONNEGATIVE_MINOR = re.compile(r"^(0|[1-9][0-9]*)$")
_REJECTIONS_CURSOR = re.compile(r"^\d{1,19}$")

#: Per kind: (batch endpoint path segment, body key, batch size, checked row fields).
#: Event rows follow the live event contract and are only checked to be mappings.
BATCH_KINDS: Dict[str, Tuple[str, str, int, Optional[Tuple[str, ...]]]] = {
    "events": ("events", "events", HISTORY_IMPORT_LIMITS["eventsPerBatch"], None),
    "labels": (
        "labels",
        "labels",
        HISTORY_IMPORT_LIMITS["labelsPerBatch"],
        HISTORY_IMPORT_LABEL_FIELDS,
    ),
    "list_entries": (
        "list-entries",
        "entries",
        HISTORY_IMPORT_LIMITS["listEntriesPerBatch"],
        HISTORY_IMPORT_LIST_ENTRY_FIELDS,
    ),
    "customer_profiles": (
        "customer-profiles",
        "profiles",
        HISTORY_IMPORT_LIMITS["customerProfilesPerBatch"],
        HISTORY_IMPORT_CUSTOMER_PROFILE_FIELDS,
    ),
}


def _reject_unknown(mapping: Mapping[str, Any], allowed: Sequence[str], where: str) -> None:
    for key in mapping:
        if key not in allowed:
            raise ConfigurationError(
                f'Unknown {where} field "{key}"; the gateway rejects it with 400.'
            )


def _require_timestamp(value: Any, field: str) -> None:
    if not isinstance(value, str) or not HISTORY_IMPORT_TIMESTAMP_PATTERN.fullmatch(value):
        raise ConfigurationError(
            f"{field} must be an ISO-8601 timestamp with an explicit offset (Z or ±hh:mm)."
        )


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def batch_spec(kind: Any) -> Tuple[str, str, int, Optional[Tuple[str, ...]]]:
    """The batch spec of a kind; an unknown kind fails locally."""
    spec = BATCH_KINDS.get(kind) if isinstance(kind, str) else None
    if spec is None:
        raise ConfigurationError(f"kind must be one of: {', '.join(HISTORY_IMPORT_KINDS)}.")
    return spec


def to_job_id(job_id: Any) -> str:
    """Validates a job id (UUID) and returns it encoded for the path."""
    if not isinstance(job_id, str) or not _UUID.fullmatch(job_id):
        raise ConfigurationError("job_id must be the history import job's UUID.")
    return encode_path_segment(job_id)


def to_create_body(job: Any) -> Dict[str, Any]:
    """``POST /history-imports`` body."""
    if not isinstance(job, Mapping):
        raise ConfigurationError("History import job must be a mapping.")
    _reject_unknown(job, HISTORY_IMPORT_CREATE_FIELDS, "history import job")
    _require_timestamp(job.get("rangeFrom"), "rangeFrom")
    if "cutoverAt" in job:
        _require_timestamp(job["cutoverAt"], "cutoverAt")
    if "kinds" in job:
        kinds = job["kinds"]
        if (
            not isinstance(kinds, (list, tuple))
            or not kinds
            or len(kinds) > len(HISTORY_IMPORT_KINDS)
            or any(kind not in HISTORY_IMPORT_KINDS for kind in kinds)
        ):
            raise ConfigurationError(
                f"kinds must be a non-empty list of: {', '.join(HISTORY_IMPORT_KINDS)}."
            )
    if "label" in job:
        label = job["label"]
        limit = HISTORY_IMPORT_LIMITS["labelLength"]
        if not isinstance(label, str) or len(label) > limit:
            raise ConfigurationError(f"label must be a string of at most {limit} characters.")
    body = dict(job)
    if "kinds" in body:
        body["kinds"] = list(body["kinds"])
    return body


def to_batch_seq(batch_seq: Any) -> int:
    """Validates a ``batchSeq`` (1, 2, 3, … per kind)."""
    limit = HISTORY_IMPORT_LIMITS["batchSeqMax"]
    if not _is_int(batch_seq) or not 1 <= batch_seq <= limit:
        raise ConfigurationError(f"batch_seq must be an integer from 1 to {limit}.")
    return batch_seq


def _check_money(row: Mapping[str, Any], field: str, index: int) -> None:
    if field not in row:
        return
    money = row[field]
    if (
        not isinstance(money, Mapping)
        or not isinstance(money.get("amount"), str)
        or not _NONNEGATIVE_MINOR.fullmatch(money["amount"])
        or not isinstance(money.get("currency"), str)
        or money["currency"] == ""
    ):
        raise ConfigurationError(
            f"Row {index}: {field} must be {{ amount, currency }} with a minor-unit integer "
            'string amount (e.g. "2500000"), not a number.'
        )


def to_batch_body(kind: Any, batch_seq: Any, rows: Any) -> Dict[str, Any]:
    """Batch body for one kind: ``{batchSeq, <events|labels|entries|profiles>}``."""
    _, key, limit, fields = batch_spec(kind)
    if not isinstance(rows, (list, tuple)) or not rows or len(rows) > limit:
        raise ConfigurationError(f"A {kind} batch must hold 1-{limit} rows.")
    for index, row in enumerate(rows):
        if not isinstance(row, Mapping):
            raise ConfigurationError(f"Row {index} of the {kind} batch must be a mapping.")
        if fields is not None:
            _reject_unknown(row, fields, f"{kind} row {index}")
        if kind == "customer_profiles":
            _check_money(row, "declaredMonthlyIncome", index)
            _check_money(row, "expectedMonthlyVolume", index)
    return {"batchSeq": to_batch_seq(batch_seq), key: [dict(row) for row in rows]}


def _to_limit(value: Any, limit: int) -> int:
    if not _is_int(value) or not 1 <= value <= limit:
        raise ConfigurationError(f"limit must be an integer from 1 to {limit}.")
    return value


def to_list_query(limit: Any, cursor: Any, status: Any) -> Dict[str, Any]:
    """``GET /history-imports`` query."""
    query: Dict[str, Any] = {}
    if limit is not None:
        query["limit"] = _to_limit(limit, HISTORY_IMPORT_LIMITS["listPageSizeMax"])
    if cursor is not None and cursor != "":
        if not isinstance(cursor, str):
            raise ConfigurationError("cursor must be the next_cursor string.")
        query["cursor"] = cursor
    if status is not None:
        if status not in HISTORY_IMPORT_STATUSES:
            raise ConfigurationError(
                f"status must be one of: {', '.join(HISTORY_IMPORT_STATUSES)}."
            )
        query["status"] = status
    return query


def to_rejections_query(limit: Any, cursor: Any) -> Dict[str, Any]:
    """``GET /history-imports/{id}/rejections`` query."""
    query: Dict[str, Any] = {}
    if limit is not None:
        query["limit"] = _to_limit(limit, HISTORY_IMPORT_LIMITS["rejectionsPageSizeMax"])
    if cursor is not None and cursor != "":
        if not isinstance(cursor, str) or not _REJECTIONS_CURSOR.fullmatch(cursor):
            raise ConfigurationError("cursor must be the next_cursor string of the previous page.")
        query["cursor"] = cursor
    return query
