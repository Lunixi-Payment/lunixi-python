"""Customer session tokens of the merchant-vouched wallet session.

Token store contract (``token_store`` of ``client.wallet().portal()``), one
record per customer key:

* ``get(customer_key)`` → record mapping or ``None``
* ``set(customer_key, record)``
* ``delete(customer_key)``
* optional ``with_lock(customer_key, work)`` → ``work()``'s result, run while
  holding a lock that other processes sharing the store respect

``record`` is ``{"accessToken", "refreshToken", "sessionId", "expiresAt",
"refreshExpiresAt"}`` (``expiresAt`` / ``refreshExpiresAt``: epoch seconds) —
the same keys as the other Lunixi SDKs, so one store can serve several of
them. The tokens are secrets: encrypt them at rest. Each portal call and each
refresh also carries the signature of the key that opened the session, so a
leaked token alone does not open the wallet; keep them encrypted all the same.

Refresh is single-flight per customer key inside this process (threads
included). Implement ``with_lock`` when several processes or servers share the
store (gunicorn / uWSGI workers, a cluster): a refresh token sent twice revokes
the whole session (401 ``AUTH_REFRESH_REUSED``).
"""

from __future__ import annotations

import math
import threading
import time
from typing import Any, Callable, Dict, Mapping, Optional, Sequence, TypeVar

try:  # Python 3.8+
    from typing import Protocol
except ImportError:  # pragma: no cover - unreachable on supported versions
    from typing_extensions import Protocol  # type: ignore[assignment]

from ..errors import (
    ApiError,
    ConfigurationError,
    ServiceUnavailableError,
    WalletCustomerRefreshReusedError,
    WalletCustomerRevokeIncompleteError,
    WalletCustomerSessionBindingError,
    WalletCustomerSessionError,
    WalletCustomerSessionExpiredError,
    WalletCustomerSessionNotIssuedError,
    WalletCustomerUpstreamError,
)
from .values import WalletCustomerSessionErrorCode as Code

__all__ = [
    "WalletCustomerTokenStore",
    "InMemoryWalletCustomerTokenStore",
    "WalletCustomerTokens",
    "to_customer_session_error",
    "session_record",
    "REFRESH_IN_PROGRESS_WAITS_MS",
    "RECORD_FIELDS",
]

T = TypeVar("T")

#: The keys of a stored record.
RECORD_FIELDS = ("accessToken", "refreshToken", "sessionId", "expiresAt", "refreshExpiresAt")

#: How long to wait for another process's refresh (gateway lock: 5 s).
REFRESH_IN_PROGRESS_WAITS_MS = (250, 500, 1000, 1500)

#: Codes after which the session cannot be used any more (start a new one).
_SESSION_ENDED_CODES = frozenset(
    {
        Code.SESSION_EXPIRED,
        Code.REFRESH_INVALID,
        Code.CUSTOMER_REAUTH_REQUIRED,
        Code.DEVICE_REVERIFY_REQUIRED,
    }
)
_BINDING_CODES = frozenset({Code.SESSION_BINDING_MISMATCH, Code.SESSION_BINDING_REQUIRED})


class WalletCustomerTokenStore(Protocol):
    """Where the customer session records live (you encrypt them at rest).

    ``with_lock(customer_key, work)`` is optional: implement it when more than
    one process shares the store.
    """

    def get(self, customer_key: str) -> Optional[Mapping[str, Any]]:
        """The record of the customer, or ``None``."""
        ...  # pragma: no cover - protocol declaration

    def set(self, customer_key: str, record: Mapping[str, Any]) -> None:
        """Stores the record of the customer (replacing the previous one)."""
        ...  # pragma: no cover - protocol declaration

    def delete(self, customer_key: str) -> None:
        """Drops the record of the customer."""
        ...  # pragma: no cover - protocol declaration


class InMemoryWalletCustomerTokenStore:
    """Process-local store for tests and single-process servers; hands out copies, thread-safe."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._records: Dict[str, Dict[str, Any]] = {}

    def get(self, customer_key: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            record = self._records.get(customer_key)
            return dict(record) if record is not None else None

    def set(self, customer_key: str, record: Mapping[str, Any]) -> None:
        with self._lock:
            self._records[customer_key] = dict(record)

    def delete(self, customer_key: str) -> None:
        with self._lock:
            self._records.pop(customer_key, None)


def to_customer_session_error(
    error: BaseException,
    *,
    customer_key: Optional[str] = None,
    session_ended: Optional[bool] = None,
) -> BaseException:
    """The typed session error of a gateway error; other errors are returned unchanged."""
    if isinstance(error, WalletCustomerSessionError):
        if customer_key is not None and error.customer_key is None:
            error.customer_key = customer_key
        return error
    if isinstance(
        error, (WalletCustomerSessionNotIssuedError, WalletCustomerRevokeIncompleteError)
    ):
        return error
    if not isinstance(error, ApiError):
        return error
    base: Dict[str, Any] = {
        "status_code": error.status_code,
        "code": error.code,
        "response": error.response,
        "request_id": error.request_id,
        "details": error.details,
        "idempotency_key": error.idempotency_key,
    }
    typed: Optional[BaseException] = None
    if error.code in (Code.SESSION_NOT_ISSUED, Code.REVOKE_INCOMPLETE):
        unavailable = isinstance(error, ServiceUnavailableError)
        kind = (
            WalletCustomerSessionNotIssuedError
            if error.code == Code.SESSION_NOT_ISSUED
            else WalletCustomerRevokeIncompleteError
        )
        typed = kind(
            error.message,
            retry_after=error.retry_after if unavailable else None,  # type: ignore[attr-defined]
            quota=error.quota if unavailable else None,  # type: ignore[attr-defined]
            **base,
        )
    elif error.code == Code.UPSTREAM_ERROR:
        typed = WalletCustomerUpstreamError(
            error.message, session_ended=False, customer_key=customer_key, **base
        )
    elif error.code in _BINDING_CODES:
        typed = WalletCustomerSessionBindingError(
            error.message, session_ended=False, customer_key=customer_key, **base
        )
    elif error.code == Code.REFRESH_REUSED:
        typed = WalletCustomerRefreshReusedError(
            error.message, session_ended=True, customer_key=customer_key, **base
        )
    elif error.code in _SESSION_ENDED_CODES or session_ended is True:
        typed = WalletCustomerSessionExpiredError(
            error.message, session_ended=True, customer_key=customer_key, **base
        )
    if typed is None:
        return error
    typed.__cause__ = error
    return typed


def session_record(
    issued: Any, previous: Optional[Mapping[str, Any]] = None, now: Optional[int] = None
) -> Dict[str, Any]:
    """The stored record of a complete / refresh answer."""
    data = issued if isinstance(issued, Mapping) else {}
    now = _now() if now is None else now
    access = data.get("accessToken")
    refresh = data.get("refreshToken")
    expires_in = _number(data.get("expiresIn"))
    refresh_expires_at = _number(data.get("refreshExpiresAt"))
    if (
        not isinstance(access, str)
        or not access.startswith("at_cust_")
        or not isinstance(refresh, str)
        or not refresh.startswith("at_custr_")
        or expires_in is None
        or expires_in <= 0
        or refresh_expires_at is None
    ):
        raise ApiError("The customer session answer did not carry customer tokens.")
    session_id = data.get("sessionId")
    if not isinstance(session_id, str):
        session_id = previous.get("sessionId") if previous is not None else None
    return {
        "accessToken": access,
        "refreshToken": refresh,
        "sessionId": session_id,
        "expiresAt": now + math.floor(expires_in),
        "refreshExpiresAt": math.floor(refresh_expires_at),
    }


class _Flight:
    """One running refresh; the other callers for the same customer wait for its outcome."""

    def __init__(self) -> None:
        self.done = threading.Event()
        self.record: Optional[Dict[str, Any]] = None
        self.error: Optional[BaseException] = None


class WalletCustomerTokens:
    """Hands out a usable access token per customer and refreshes it.

    One refresh at a time per customer key: every portal client of one
    ``LunixiClient`` shares this object (and its in-process single flight).

    Args:
        refresh: ``refresh(refresh_token) -> issued`` — the signed refresh
            call (``customer_sessions.refresh``), sent once.
        sleep: Waits the given seconds (injectable for tests).
        clock: Current epoch seconds (injectable for tests).
    """

    def __init__(
        self,
        refresh: Callable[[str], Any],
        *,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], int] = lambda: _now(),
    ) -> None:
        self._refresh_call = refresh
        self._sleep = sleep
        self._clock = clock
        self._guard = threading.Lock()
        self._inflight: Dict[str, _Flight] = {}

    def read(self, customer_key: str, store: Any) -> Mapping[str, Any]:
        """The stored record; a missing session is :class:`WalletCustomerSessionExpiredError` (``status_code`` 0)."""
        record = store.get(customer_key)
        if record is None:
            raise _missing_session(customer_key)
        if (
            not isinstance(record, Mapping)
            or not isinstance(record.get("accessToken"), str)
            or not isinstance(record.get("refreshToken"), str)
            or _number(record.get("expiresAt")) is None
            or _number(record.get("refreshExpiresAt")) is None
        ):
            raise ConfigurationError(
                "token_store.get() returned a record without accessToken, refreshToken, "
                "expiresAt and refreshExpiresAt."
            )
        return record

    def save(self, customer_key: str, store: Any, issued: Any) -> Dict[str, Any]:
        record = session_record(issued, None, self._clock())
        store.set(customer_key, record)
        return record

    def access_token(self, customer_key: str, store: Any, skew_seconds: int) -> str:
        """An access token valid for at least ``skew_seconds`` more; refreshed first otherwise."""
        record = self.read(customer_key, store)
        if _number(record["expiresAt"]) - skew_seconds > self._clock():  # type: ignore[operator]
            return record["accessToken"]
        return self.refresh(customer_key, store, record["accessToken"])["accessToken"]

    def refresh(self, customer_key: str, store: Any, stale_access_token: str) -> Mapping[str, Any]:
        """Refreshes the customer's session once, however many callers ask at the same time.

        ``stale_access_token`` is the token the caller found unusable: when the
        store already holds another, unexpired one (refreshed meanwhile, here
        or by another process), that one is used and no refresh is sent.
        """
        with self._guard:
            flight = self._inflight.get(customer_key)
            leader = flight is None
            if leader:
                flight = _Flight()
                self._inflight[customer_key] = flight
        if flight is None:  # unreachable: set above under the lock
            raise RuntimeError("refresh flight missing")
        if not leader:
            flight.done.wait()
            if flight.error is not None:
                raise flight.error
            if flight.record is None:
                raise RuntimeError("refresh flight finished without a record")
            return flight.record
        try:
            flight.record = self._locked(
                customer_key, store, lambda: self._rotate(customer_key, store, stale_access_token)
            )
            return flight.record
        except BaseException as error:
            flight.error = error
            raise
        finally:
            with self._guard:
                self._inflight.pop(customer_key, None)
            flight.done.set()

    @staticmethod
    def _locked(customer_key: str, store: Any, work: Callable[[], T]) -> T:
        with_lock = getattr(store, "with_lock", None)
        return with_lock(customer_key, work) if callable(with_lock) else work()

    def _rotate(self, customer_key: str, store: Any, stale_access_token: str) -> Dict[str, Any]:
        current = self.read(customer_key, store)
        now = self._clock()
        if current["accessToken"] != stale_access_token and _number(current["expiresAt"]) > now:  # type: ignore[operator]
            return dict(current)
        if _number(current["refreshExpiresAt"]) <= now:  # type: ignore[operator]
            store.delete(customer_key)
            raise _missing_session(
                customer_key, "The customer session has expired; start a new session."
            )
        try:
            issued = self._refresh_call(current["refreshToken"])
        except ApiError as error:
            if error.code == Code.REFRESH_IN_PROGRESS:
                return self._await_other_refresh(
                    customer_key, store, current["refreshToken"], error
                )
            typed = to_customer_session_error(error, customer_key=customer_key)
            if isinstance(typed, WalletCustomerSessionError) and typed.session_ended:
                store.delete(customer_key)
            if typed is error:
                raise
            raise typed from error
        record = session_record(issued, current, self._clock())
        store.set(customer_key, record)
        return record

    def _await_other_refresh(
        self, customer_key: str, store: Any, old_refresh_token: str, error: ApiError
    ) -> Dict[str, Any]:
        """Another process holds the gateway's refresh lock for this session.

        Never re-send the same refresh token (it may already be rotated, which
        would revoke the session): wait for the other process to store the
        new tokens.
        """
        waits: Sequence[int] = REFRESH_IN_PROGRESS_WAITS_MS
        for wait in waits:
            self._sleep(wait / 1000)
            record = store.get(customer_key)
            expires_at = _number(record.get("expiresAt")) if isinstance(record, Mapping) else None
            if (
                isinstance(record, Mapping)
                and record.get("refreshToken") != old_refresh_token
                and expires_at is not None
                and expires_at > self._clock()
            ):
                return dict(record)
        typed = WalletCustomerSessionError(
            "Another refresh of this customer session is in progress; retry shortly.",
            status_code=error.status_code,
            code=error.code,
            response=error.response,
            request_id=error.request_id,
            details=error.details,
            customer_key=customer_key,
            session_ended=False,
        )
        typed.__cause__ = error
        raise typed


def _missing_session(
    customer_key: str,
    message: str = "No customer session is stored for this customer; start a new session.",
) -> WalletCustomerSessionExpiredError:
    return WalletCustomerSessionExpiredError(
        message, status_code=0, code=None, customer_key=customer_key, session_ended=True
    )


def _number(value: Any) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value if math.isfinite(value) else None


def _now() -> int:
    return int(time.time())
