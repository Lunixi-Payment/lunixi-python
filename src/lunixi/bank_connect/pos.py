"""POS accounts — your merchant (acquiring) records at a connected bank: ``bank_connect().pos_accounts``.

``/api/v1/bank-connect/pos-accounts``: merchant accounts, terminals, POS
transactions, the value date calendar and the end-of-day summary. These are
the bank's records: every terminal of yours at the bank is included (other
devices, virtual POS, e-commerce). They are read only while the connection's
``capabilities`` has ``POS_ACQUIRING`` (it can be turned off in the Lunixi
dashboard; records already read stay readable). Card numbers are masked; amounts are
minor-unit strings; a field without a value is ``None``.

Scopes: ``bank-connect:view`` for accounts, terminals and
:meth:`BankPosClient.request_sync`; ``bank-connect:transactions:view`` for
transactions, the statement and the day summary. Every call is signed, reads
included. 404 ``bank_connect.acquiring_account.not_found`` for an unknown POS
account; 400 ``bank_connect.acquiring.range_invalid`` for a range the service
rejects.

Filters are checked against
:data:`~lunixi.bank_connect.values.BANK_POS_FILTERS` before anything is sent;
names may be camelCase or snake_case (``from_`` for ``from``).
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterator, Mapping, Optional

from .._routes import (
    cursor_text,
    data_of,
    epoch_seconds,
    iso_time,
    items_page,
    page_limit,
    paginate,
    path_segment,
    present,
    text,
    wire_fields,
)
from ..api_client import ApiClient
from ..errors import ConfigurationError
from ..http.envelope import Page
from ..validation import amount_minor
from .values import (
    BANK_CONNECT_CURSOR_MAX_LENGTH,
    BANK_CONNECT_MAX_LIMIT,
    BANK_POS_CARD_BRAND_PATTERN,
    BANK_POS_FILTERS,
    BANK_POS_TRANSACTION_RANGE_MAX_DAYS,
    BankPosTransactionType,
)

__all__ = ["BankPosClient"]

_BASE = "/api/v1/bank-connect/pos-accounts"
_DAY_SECONDS = 24 * 60 * 60
_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_CARD_BRAND = re.compile(BANK_POS_CARD_BRAND_PATTERN)


class BankPosClient:
    """POS accounts, terminals, POS transactions, value date calendar and day summary."""

    def __init__(self, api: ApiClient) -> None:
        self._api = api

    def list_accounts(self, **filters: Any) -> Page:
        """Your POS accounts. ``connectionId`` narrows to one connection."""
        return items_page(self._read("", _pos_query(filters, "listPosAccounts")))

    def iterate_accounts(self, **filters: Any) -> Iterator[Any]:
        return paginate(lambda page: self.list_accounts(**page), filters)

    def get_account(self, pos_account_id: str) -> Any:
        """One POS account. 404 ``bank_connect.acquiring_account.not_found`` for an unknown id."""
        return data_of(self._read(_account_path(pos_account_id)))

    def list_terminals(self, pos_account_id: str, **filters: Any) -> Page:
        """The terminals of one POS account."""
        path = f"{_account_path(pos_account_id)}/terminals"
        return items_page(self._read(path, _pos_query(filters, "listPosTerminals")))

    def iterate_terminals(self, pos_account_id: str, **filters: Any) -> Iterator[Any]:
        return paginate(lambda page: self.list_terminals(pos_account_id, **page), filters)

    def list_transactions(self, pos_account_id: str, **filters: Any) -> Page:
        """POS transactions (scope ``bank-connect:transactions:view``).

        ``from`` (inclusive; pass it as ``from_``) / ``to`` (exclusive) filter
        on the transaction time: an aware datetime or an ISO-8601 string with
        a time zone, at most 92 days apart; without them the last 30 days.
        ``type`` takes one value or a list of
        :class:`~lunixi.bank_connect.values.BankPosTransactionType`.
        ``minAmountMinor`` / ``maxAmountMinor`` are non-negative canonical
        minor-unit strings. ``provisional`` ``True`` returns only intraday
        rows, ``False`` only final ones; an intraday row is updated in place
        by the bank's end-of-day record.
        """
        query = _pos_query(filters, "listPosTransactions")
        _assert_time_range(wire_fields(filters, "POS account filters"))
        low, high = query.get("minAmountMinor"), query.get("maxAmountMinor")
        if low is not None and high is not None and int(low) > int(high):
            raise ConfigurationError("'minAmountMinor' must not be greater than 'maxAmountMinor'.")
        return items_page(self._read(f"{_account_path(pos_account_id)}/transactions", query))

    def iterate_transactions(self, pos_account_id: str, **filters: Any) -> Iterator[Any]:
        return paginate(lambda page: self.list_transactions(pos_account_id, **page), filters)

    def list_statement(self, pos_account_id: str, **filters: Any) -> Page:
        """The value date calendar: amounts to be credited per value date, oldest first.

        Each row carries gross, commission, service fee and net amounts.
        ``from`` (pass it as ``from_``) / ``to`` are ``YYYY-MM-DD`` value
        dates, both inclusive; without ``from`` today, without ``to`` 60 days
        after today.
        """
        path = f"{_account_path(pos_account_id)}/statement"
        return items_page(self._read(path, _pos_query(filters, "listPosStatement")))

    def iterate_statement(self, pos_account_id: str, **filters: Any) -> Iterator[Any]:
        return paginate(lambda page: self.list_statement(pos_account_id, **page), filters)

    def get_day_summary(self, pos_account_id: str, business_date: str) -> Any:
        """End-of-day status and totals of one day (``YYYY-MM-DD``, Turkey time)."""
        day = _require_day(business_date, "business_date")
        return data_of(self._read(f"{_account_path(pos_account_id)}/days/{day}"))

    def request_sync(self, pos_account_id: str) -> Any:
        """Brings the intraday read forward (no body, no ``Idempotency-Key``).

        ``SCHEDULED`` with ``scheduledAt`` when the bank's read interval has
        not passed; a request while one is waiting joins it
        (``coalesced: True``). 409 ``bank_connect.capability.disabled`` when
        ``POS_ACQUIRING`` is turned off on the connection.
        """
        path = f"{_BASE}{_account_path(pos_account_id)}/sync"
        return data_of(self._api.request("POST", path, None, step_up=True))

    def _read(self, path: str, query: Optional[Mapping[str, Any]] = None) -> Any:
        return self._api.request("GET", f"{_BASE}{path}", query=query or None, step_up=True)


def _pos_query(filters: Mapping[str, Any], route: str) -> Dict[str, Any]:
    """Checks the filters of one POS list against :data:`BANK_POS_FILTERS`."""
    allowed = BANK_POS_FILTERS[route]
    given = wire_fields(filters, "POS account filters")
    unknown = [key for key in given if key not in allowed]
    if unknown:
        raise ConfigurationError(
            f"Unknown POS account filter(s): {', '.join(unknown)}. Allowed: "
            f"{', '.join(allowed)}. The gateway rejects unknown query fields with 400."
        )
    query: Dict[str, Any] = {}
    for key in allowed:
        value = given.get(key)
        if present(value):
            query[key] = _filter_value(key, value, route)
    return query


def _filter_value(key: str, value: Any, route: str) -> Any:
    if key == "limit":
        return page_limit(value, BANK_CONNECT_MAX_LIMIT)
    if key == "cursor":
        return cursor_text(value, BANK_CONNECT_CURSOR_MAX_LENGTH)
    if key in ("connectionId", "terminalId"):
        return text(value, key)
    if key in ("from", "to"):
        return _require_day(value, key) if route == "listPosStatement" else iso_time(value, key)
    if key == "type":
        values = list(value) if isinstance(value, (list, tuple)) else [value]
        for entry in values:
            if not isinstance(entry, str) or entry not in BankPosTransactionType.ALL:
                raise ConfigurationError(
                    f"'type' must be one of {', '.join(BankPosTransactionType.ALL)}."
                )
        return ",".join(values)
    if key == "cardBrand":
        if not isinstance(value, str) or not _CARD_BRAND.fullmatch(value.strip()):
            raise ConfigurationError(
                "'cardBrand' must be a card brand such as VISA, MASTERCARD, TROY or AMEX."
            )
        return value.strip()
    if key in ("minAmountMinor", "maxAmountMinor"):
        return amount_minor(value, positive=False)
    if key == "provisional":
        if not isinstance(value, bool):
            raise ConfigurationError("'provisional' must be True or False.")
        return "true" if value else "false"
    raise ConfigurationError(f"Unknown POS account filter '{key}'.")  # pragma: no cover


def _assert_time_range(filters: Mapping[str, Any]) -> None:
    """``from`` <= ``to``, at most 92 days apart, checked when both ends are readable."""
    start = epoch_seconds(filters.get("from"))
    end = epoch_seconds(filters.get("to"))
    if start is None or end is None:
        return
    if start > end:
        raise ConfigurationError("'from' must not be after 'to'.")
    if end - start > BANK_POS_TRANSACTION_RANGE_MAX_DAYS * _DAY_SECONDS:
        raise ConfigurationError(
            f"'from' and 'to' may be at most {BANK_POS_TRANSACTION_RANGE_MAX_DAYS} days apart."
        )


def _require_day(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _DAY.fullmatch(value.strip()):
        raise ConfigurationError(f"'{field}' must be a date in YYYY-MM-DD form.")
    return value.strip()


def _account_path(pos_account_id: str) -> str:
    return f"/{path_segment(pos_account_id, 'pos_account_id')}"
