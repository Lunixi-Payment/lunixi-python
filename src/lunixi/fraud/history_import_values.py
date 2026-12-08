"""History import — wire values of ``/api/v1/fraud/history-imports``.

A job imports up to 13 months of past events, outcome labels, block / trusted
list entries and declared customer profiles, in batches. Imported rows are not
billed and raise no alerts; counters are built once the job is sealed. These
values are identical to the lists every other Lunixi SDK publishes.
"""

from __future__ import annotations

import re
from typing import Dict, Tuple

__all__ = [
    "HISTORY_IMPORT_KINDS",
    "HISTORY_IMPORT_STATUSES",
    "HISTORY_IMPORT_LABEL_OUTCOMES",
    "HISTORY_IMPORT_LIST_TYPES",
    "HISTORY_IMPORT_CREATE_FIELDS",
    "HISTORY_IMPORT_LABEL_FIELDS",
    "HISTORY_IMPORT_LIST_ENTRY_FIELDS",
    "HISTORY_IMPORT_CUSTOMER_PROFILE_FIELDS",
    "HISTORY_IMPORT_TIMESTAMP_PATTERN",
    "HISTORY_IMPORT_LIMITS",
]

HISTORY_IMPORT_KINDS: Tuple[str, ...] = ("events", "labels", "list_entries", "customer_profiles")

HISTORY_IMPORT_STATUSES: Tuple[str, ...] = (
    "OPEN",
    "SEALED",
    "REBUILDING",
    "DONE",
    "FAILED",
    "CANCELLED",
    "ROLLED_BACK",
)

#: ``label`` of an outcome label row.
HISTORY_IMPORT_LABEL_OUTCOMES: Tuple[str, ...] = ("fraud", "legit", "loss_non_fraud")

#: ``listType`` of a list entry row.
HISTORY_IMPORT_LIST_TYPES: Tuple[str, ...] = ("block", "trusted")

HISTORY_IMPORT_CREATE_FIELDS: Tuple[str, ...] = ("rangeFrom", "cutoverAt", "kinds", "label")
HISTORY_IMPORT_LABEL_FIELDS: Tuple[str, ...] = (
    "eventId",
    "paymentId",
    "label",
    "labeledAt",
    "reasonCode",
)
HISTORY_IMPORT_LIST_ENTRY_FIELDS: Tuple[str, ...] = (
    "ref",
    "listType",
    "dataType",
    "value",
    "description",
    "expiresAt",
)
HISTORY_IMPORT_CUSTOMER_PROFILE_FIELDS: Tuple[str, ...] = (
    "ref",
    "customerId",
    "declaredMonthlyIncome",
    "expectedMonthlyVolume",
    "declaredAt",
)

#: ISO-8601 with an explicit offset (``Z`` or ``±hh:mm``); a timestamp without one is rejected.
HISTORY_IMPORT_TIMESTAMP_PATTERN = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d{1,9})?)?(?:Z|[+-]\d{2}:?\d{2})$",
    re.IGNORECASE,
)

HISTORY_IMPORT_LIMITS: Dict[str, int] = {
    "eventsPerBatch": 500,
    "labelsPerBatch": 1000,
    "listEntriesPerBatch": 1000,
    "customerProfilesPerBatch": 1000,
    "maxDepthMonths": 13,
    "labelLength": 120,
    "batchSeqMax": 2147483647,
    "listPageSizeMax": 100,
    "rejectionsPageSizeMax": 500,
}
