"""Wallet portal for one customer: ``/api/portal/v1/wallet/me/*`` (and ``/auth/email-change*``) with a merchant-vouched session.

Reach it as ``client.wallet().portal(customer_key, token_store)``; see
:class:`WalletPortalClient`.
"""

from __future__ import annotations

import time
from typing import Any, Dict, Iterator, Mapping, Optional

from .._routes import compact, data_of, fill_path, merge_request, paginate
from ..api_client import ApiClient
from ..errors import ApiError, ConfigurationError, WalletCustomerSessionError
from ..http.envelope import Page
from ._checks import (
    apply_rules,
    check_fields,
    pick_query,
    require_amount,
    require_end_user_ip,
    require_idempotency_key,
)
from .customer_tokens import WalletCustomerTokens, to_customer_session_error
from .portal_values import WALLET_PORTAL_AMOUNT_FIELDS, WALLET_PORTAL_ROUTES
from .values import WalletCustomerSessionErrorCode as Code

__all__ = ["WalletPortalClient", "DEFAULT_REFRESH_SKEW_SECONDS"]

DEFAULT_REFRESH_SKEW_SECONDS = 30
_CUSTOMER_KEY_MAX = 512


class WalletPortalClient:
    """The customer's own wallet routes with the session stored under ``customer_key``.

    Every call sends ``Authorization: Bearer <accessToken>`` and the Ed25519
    signature of this client's key; the merchant access token is never sent.
    The access token is refreshed when it expires within
    ``refresh_skew_seconds`` (default 30) or when the gateway answers 401
    ``AUTH_CUSTOMER_SESSION_INVALID`` (the request is then sent once more with
    the new token: it was refused before any work was done).

    Errors: :class:`~lunixi.errors.WalletCustomerSessionExpiredError` /
    :class:`~lunixi.errors.WalletCustomerRefreshReusedError` (``session_ended``:
    the stored tokens are deleted; start a new session),
    :class:`~lunixi.errors.WalletCustomerSessionBindingError` (signed with
    another key than the one that opened the session), otherwise the gateway's
    :class:`~lunixi.errors.ApiError`.

    Money moves in two steps as on the merchant API: :meth:`initiate_w2w` /
    :meth:`pay_qr` return ``{operationId, integrityHash, nonce, otpRequired,
    stepUpRequired, …}``; when a step-up is required,
    :meth:`start_operation_step_up` sends a code bound to the operation and
    :meth:`verify_operation_step_up` returns the single-use
    ``trustedActionToken`` for :meth:`complete_w2w` / :meth:`complete_qr_pay`.
    Body fields may be given as a mapping or as keyword arguments, in camelCase
    or snake_case.

    ``end_user_ip`` (optional): the customer's IP as your server saw it (IPv4
    or IPv6), sent on every portal call as ``X-Lunixi-End-User-Ip`` — a signal
    for 3-D Secure and fraud checks, never signed. Create the portal client per
    request to send the current IP.
    """

    def __init__(
        self,
        api: ApiClient,
        tokens: WalletCustomerTokens,
        customer_key: str,
        token_store: Any,
        *,
        refresh_skew_seconds: int = DEFAULT_REFRESH_SKEW_SECONDS,
        end_user_ip: Optional[str] = None,
    ) -> None:
        if (
            not isinstance(customer_key, str)
            or customer_key.strip() == ""
            or len(customer_key) > _CUSTOMER_KEY_MAX
        ):
            raise ConfigurationError(
                f"customer_key must be a non-empty string of at most {_CUSTOMER_KEY_MAX} characters."
            )
        if token_store is None or any(
            not callable(getattr(token_store, name, None)) for name in ("get", "set", "delete")
        ):
            raise ConfigurationError(
                "token_store must implement get(customer_key), set(customer_key, record) "
                "and delete(customer_key)."
            )
        if (
            isinstance(refresh_skew_seconds, bool)
            or not isinstance(refresh_skew_seconds, int)
            or not 0 <= refresh_skew_seconds <= 600
        ):
            raise ConfigurationError("refresh_skew_seconds must be an integer 0-600.")
        self._api = api
        self._tokens = tokens
        self._store = token_store
        self.customer_key = customer_key
        self.refresh_skew_seconds = refresh_skew_seconds
        self.end_user_ip: Optional[str] = (
            None if end_user_ip is None else require_end_user_ip(end_user_ip)
        )

    # ── Session record ─────────────────────────────────────────────────────

    def save_session(self, issued: Mapping[str, Any]) -> Dict[str, Any]:
        """Stores the answer of ``customer_sessions.complete()`` (or of a refresh you made yourself).

        Returns ``{sessionId, expiresAt, refreshExpiresAt}`` (epoch seconds).
        """
        record = self._tokens.save(self.customer_key, self._store, issued)
        return {
            "sessionId": record["sessionId"],
            "expiresAt": record["expiresAt"],
            "refreshExpiresAt": record["refreshExpiresAt"],
        }

    def has_session(self) -> bool:
        """``True`` when a session is stored whose refresh token has not expired."""
        record = self._store.get(self.customer_key)
        if not isinstance(record, Mapping):
            return False
        expires = record.get("refreshExpiresAt")
        return (
            isinstance(expires, (int, float))
            and not isinstance(expires, bool)
            and expires > int(time.time())
        )

    def forget_session(self) -> None:
        """Deletes the stored tokens (your logout).

        It does not revoke anything at the gateway; revoke this installation's
        access with ``client.wallet().customer_sessions.revoke()``.
        """
        self._store.delete(self.customer_key)

    # ── Account ────────────────────────────────────────────────────────────

    def get_me(self) -> Any:
        """Identity, program and wallet provisioning state."""
        return data_of(self._send("getMe"))

    def get_balances(self) -> Any:
        return data_of(self._send("getBalances"))

    def list_wallets(self) -> Any:
        return data_of(self._send("listWallets"))

    def get_limits(self, **filters: Any) -> Any:
        """Filters: ``operationType``, ``currency``."""
        return data_of(self._send("getLimits", {"query": filters}))

    def get_kyc_level(self) -> Any:
        """Current and effective KYC level and what each level unlocks."""
        return data_of(self._send("getKycLevel"))

    # ── Operations ─────────────────────────────────────────────────────────

    def list_operations(self, **filters: Any) -> Page:
        """Filters: ``operationType``, ``createdFrom``, ``createdTo``, ``search``,
        ``statuses`` (a list or comma-separated), ``walletAccountId``, ``status``,
        ``limit``, ``cursor``."""
        from .client import to_page

        return to_page(self._send("listOperations", {"query": filters}))

    def iterate_operations(self, **filters: Any) -> Iterator[Any]:
        return paginate(lambda page: self.list_operations(**page), filters)

    def get_operation(self, operation_id: str) -> Any:
        return data_of(self._send("getOperation", {"operationId": operation_id}))

    def get_operation_receipt(self, operation_id: str) -> Any:
        return data_of(self._send("getOperationReceipt", {"operationId": operation_id}))

    # ── Top-up ─────────────────────────────────────────────────────────────

    def start_card_topup(
        self,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Card top-up into one of the customer's accounts.

        Render the answer's form or follow its 3-D Secure redirect; the wallet
        is credited when the card payment completes.
        """
        body = merge_request(request, fields)
        return data_of(self._send("startCardTopup", None, body, idempotency_key))

    def get_topup(self, operation_id: str) -> Any:
        return data_of(self._send("getTopup", {"operationId": operation_id}))

    # ── Wallet-to-wallet transfer ──────────────────────────────────────────

    def quote_w2w(self, request: Optional[Mapping[str, Any]] = None, **fields: Any) -> Any:
        return data_of(self._send("quoteW2W", None, merge_request(request, fields)))

    def initiate_w2w(
        self,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        body = merge_request(request, fields)
        return data_of(self._send("initiateW2W", None, body, idempotency_key))

    def complete_w2w(
        self,
        operation_id: str,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """``integrityHash`` and ``nonce`` from :meth:`initiate_w2w`, plus ``otpCode`` and/or ``trustedActionToken``."""
        params = {"operationId": operation_id}
        body = merge_request(request, fields)
        return data_of(self._send("completeW2W", params, body, idempotency_key))

    # ── Step-up (wallet password + operation code) ─────────────────────────

    def start_operation_step_up(
        self,
        operation_id: str,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Checks the wallet password (``password``, optional ``locale``) and sends a code bound to the operation.

        The key (8-100 of ``[A-Za-z0-9_-]``) is required. Answer:
        ``{requiresOtp, otpPurpose, otpChallengeId, otpExpiresAt,
        otpCodeLength, otpResendAvailableAt, destinationMasked}``.
        """
        params = {"operationId": operation_id}
        body = merge_request(request, fields)
        return data_of(self._send("startOperationStepUp", params, body, idempotency_key))

    def verify_operation_step_up(
        self,
        operation_id: str,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """``challengeId`` and ``code`` → ``{operationId, trustedActionToken, expiresAt}`` (single-use, short-lived)."""
        params = {"operationId": operation_id}
        body = merge_request(request, fields)
        return data_of(self._send("verifyOperationStepUp", params, body, idempotency_key))

    # ── QR payment ─────────────────────────────────────────────────────────

    def price_qr_pay(self, request: Optional[Mapping[str, Any]] = None, **fields: Any) -> Any:
        """Instant discount offer for a scanned merchant DYNAMIC QR (no Idempotency-Key).

        Fields: ``payload`` (at most 2048), ``sourceWalletAccountId`` (uuid). A
        printed static QR is refused. Same answer as the merchant's basket pricing:
        ``quoteId``, ``currency``, ``amount``, ``discountTotal``, ``payableAmount``,
        ``expiresAt``, ``discounts``. Pass ``quoteId`` to :meth:`pay_qr` as
        ``priceQuoteId``.
        """
        body = merge_request(request, fields)
        return data_of(self._send("priceQrPay", None, body))

    def pay_qr(
        self,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Pays a scanned QR: ``amount`` only for a static QR; optional ``locale``,
        ``priceQuoteId`` (from :meth:`price_qr_pay`, at most 128)."""
        body = merge_request(request, fields)
        return data_of(self._send("payQr", None, body, idempotency_key))

    def complete_qr_pay(
        self,
        qr_id: str,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """``operationId``, ``integrityHash`` and ``nonce`` from :meth:`pay_qr`, plus ``otpCode`` and/or ``trustedActionToken``."""
        params = {"qrId": qr_id}
        body = merge_request(request, fields)
        return data_of(self._send("completeQrPay", params, body, idempotency_key))

    # ── Payment code (shown at the till) ───────────────────────────────────

    def mint_payment_code(self, currency: str) -> Any:
        """The plain code is only in this answer; a new code revokes the previous one."""
        return data_of(self._send("mintPaymentCode", None, {"currency": currency}))

    def revoke_payment_code(self) -> Any:
        return data_of(self._send("revokePaymentCode"))

    # ── Loyalty, cashback, tier ────────────────────────────────────────────

    def list_loyalty_programs(self) -> Any:
        return data_of(self._send("listLoyaltyPrograms"))

    def get_loyalty_balance(self, loyalty_program_id: str, *, lot_limit: Any = None) -> Any:
        query = compact({"loyaltyProgramId": loyalty_program_id, "lotLimit": lot_limit})
        return data_of(self._send("getLoyaltyBalance", {"query": query}))

    def get_loyalty_history(self, loyalty_program_id: str, *, limit: Any = None) -> Any:
        query = compact({"loyaltyProgramId": loyalty_program_id, "limit": limit})
        return data_of(self._send("getLoyaltyHistory", {"query": query}))

    def redeem_loyalty_points(
        self,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Redeems points (``loyaltyProgramId``, ``walletAccountId``, ``points``) into a wallet account.

        The key (8-128 characters) is required and travels in the body
        (``idempotencyKey``), not as a header.
        """
        key = require_idempotency_key("redeemLoyaltyPoints", idempotency_key)
        body = merge_request(request, fields)
        if "idempotencyKey" in body or "idempotency_key" in body:
            raise ConfigurationError(
                "redeemLoyaltyPoints takes its key as idempotency_key=, not in the body."
            )
        body["idempotencyKey"] = key
        return data_of(self._send("redeemLoyaltyPoints", None, body))

    def get_cashback(self, *, limit: Any = None) -> Any:
        return data_of(self._send("getCashback", {"query": compact({"limit": limit})}))

    def get_tier(self) -> Any:
        return data_of(self._send("getTier"))

    # ── Phone verification (SMS) ───────────────────────────────────────────

    def start_phone_verification(
        self,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Sends a code by SMS to the identity's phone (optional ``locale``).

        Answer: ``{phoneVerified: False, challengeId, destinationMasked,
        deliveryChannel: "SMS", expiresAt, codeLength, resendAvailableAt}``, or
        ``{phoneVerified: True, phoneVerifiedAt}`` when it is already verified
        (no code is sent). 503 ``AUTH_OTP_CHANNEL_UNAVAILABLE`` while the SMS
        channel is off. The optional key is 16-64 of ``[A-Za-z0-9_-]``.
        """
        body = merge_request(request, fields)
        return data_of(self._send("startPhoneVerification", None, body, idempotency_key))

    def complete_phone_verification(
        self,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """``challengeId`` and ``code`` → ``{phoneVerified: True, phoneVerifiedAt}``.

        Only the session that started the verification can complete it. The
        route takes no key (``idempotency_key`` is refused).
        """
        body = merge_request(request, fields)
        return data_of(self._send("completePhoneVerification", None, body, idempotency_key))

    # ── Wallet e-mail change ───────────────────────────────────────────────

    def start_email_change(
        self,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Starts changing the wallet's e-mail address (the address codes go to).

        ``newEmail``, ``password`` (the wallet password), optional ``locale``:
        the password is checked and a code goes to the CURRENT address. The key
        (16-64 of ``[A-Za-z0-9_-]``) is required: a repeated start with the
        same key is the same request. Answer: ``{changeId, phase: "CURRENT",
        targetMasked, destinationMasked, otpChallengeId, otpExpiresAt,
        otpCodeLength, otpResendAvailableAt, expiresAt, reauthRequired}``.
        """
        body = merge_request(request, fields)
        return data_of(self._send("startEmailChange", None, body, idempotency_key))

    def get_email_change(self, change_id: str) -> Any:
        """The change request: ``changeId``, ``phase`` (``CURRENT`` | ``NEW`` | ``COMPLETED`` | ``CANCELLED`` | ``EXPIRED``), masks."""
        return data_of(self._send("getEmailChange", {"changeId": change_id}))

    def resend_email_change(
        self, change_id: str, request: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """A new code to the address of the current phase (optional ``locale``)."""
        body = merge_request(request, fields)
        return data_of(self._send("resendEmailChange", {"changeId": change_id}, body))

    def verify_current_email_change(
        self, change_id: str, request: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """``code`` (optional ``locale``) sent to the current address; then a code goes to the new address (``phase: NEW``)."""
        body = merge_request(request, fields)
        return data_of(self._send("verifyCurrentEmailChange", {"changeId": change_id}, body))

    def complete_email_change(
        self, change_id: str, request: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """``code`` (optional ``locale``) sent to the new address.

        On success the answer carries ``reauthRequired: True``: the platform
        ends the customer's sessions, so the stored tokens are deleted here and
        the customer signs in again (codes now go to the new address).
        """
        body = merge_request(request, fields)
        answer = data_of(self._send("completeEmailChange", {"changeId": change_id}, body))
        if isinstance(answer, Mapping) and answer.get("reauthRequired") is True:
            self._store.delete(self.customer_key)
        return answer

    # ── the caller ─────────────────────────────────────────────────────────

    def _send(
        self,
        route_name: str,
        params: Optional[Mapping[str, Any]] = None,
        body: Optional[Mapping[str, Any]] = None,
        idempotency_key: Optional[str] = None,
    ) -> Any:
        """Sends one route of :data:`WALLET_PORTAL_ROUTES` with the customer's bearer token and the signature.

        Checked before sending like the merchant wallet routes. A 401
        ``AUTH_CUSTOMER_SESSION_INVALID`` (access token expired or rotated
        elsewhere) refreshes once and re-sends; if the fresh token is refused
        too, the session was revoked: the record is deleted.
        """
        route = WALLET_PORTAL_ROUTES[route_name]
        params = params or {}
        path = fill_path(route["path"], params)
        query = pick_query(route_name, route, params["query"]) if "query" in params else {}
        has_body = route["method"] == "POST" and ("required" in route or "optional" in route)
        payload = (
            _check_portal_body(route_name, route, body if body is not None else {})
            if has_body
            else None
        )
        key: Optional[str] = None
        if route["idempotencyKey"]:
            key = require_idempotency_key(
                route_name, idempotency_key, route.get("idempotencyKeyPattern")
            )
        elif idempotency_key is not None:
            if not route.get("idempotencyKeyOptional"):
                raise ConfigurationError(f"{route_name} does not take an Idempotency-Key.")
            key = require_idempotency_key(
                route_name, idempotency_key, route.get("idempotencyKeyPattern")
            )

        token = self._tokens.access_token(self.customer_key, self._store, self.refresh_skew_seconds)
        attempt = 0
        while True:
            try:
                return self._api.request(
                    route["method"],
                    path,
                    payload,
                    query=query or None,
                    step_up=True,
                    idempotency_key=key,
                    bearer=token,
                    end_user_ip=self.end_user_ip,
                )
            except ApiError as error:
                expired = error.status_code == 401 and error.code == Code.CUSTOMER_SESSION_INVALID
                if expired and attempt == 0:
                    attempt += 1
                    token = self._tokens.refresh(self.customer_key, self._store, token)[
                        "accessToken"
                    ]
                    continue
                typed = to_customer_session_error(
                    error, customer_key=self.customer_key, session_ended=True if expired else None
                )
                if isinstance(typed, WalletCustomerSessionError) and typed.session_ended:
                    self._store.delete(self.customer_key)
                if typed is error:
                    raise
                raise typed from error


def _check_portal_body(route_name: str, route: Mapping[str, Any], body: Any) -> Dict[str, Any]:
    plain = check_fields(route_name, body, route.get("required", ()), route.get("optional", ()))
    rules = route.get("rules")
    if rules:
        plain = apply_rules(route_name, rules, plain)
    for field in route.get("passThrough", ()):
        if field in plain and not isinstance(plain[field], Mapping):
            raise ConfigurationError(f"{route_name}.{field} must be a mapping.")
    for field in WALLET_PORTAL_AMOUNT_FIELDS:
        if field in plain:
            plain[field] = require_amount(f"{route_name}.{field}", plain[field])
    return plain
