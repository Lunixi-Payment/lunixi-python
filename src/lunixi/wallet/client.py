"""Wallet — ``/api/v1/wallet/*``, the merchant server-to-server surface of the closed-loop wallet.

Every route is authenticated by the API key's per-request Ed25519 signature,
so every call is sent signed (reads included); the merchant, its programs and
its end users come from the signing key. The key also needs the
``WALLET_SERVICE`` product (otherwise 403 ``PRODUCT_NOT_ENABLED``) and the
wallet permission behind the route (otherwise 403
``WALLET_INSUFFICIENT_SCOPE``): ``wallet:*:read`` for reads,
``wallet:program|enduser|limit|fee:manage`` for set-up,
``wallet:operation:intervene`` for moving money inside the wallet,
``wallet:bank-payout:operate`` for IBAN transfers and bank withdrawals,
``wallet:qr:manage``, ``wallet:bulk:create``, ``wallet:bulk:approve`` and
``wallet:enduser:kyc-override`` for the KYC level.

Amounts are minor units as digit strings (``"12550"`` = 125.50 TRY). A call
that moves money for an end user names that end user (``endUserId``,
``buyerEndUserId``); the source account must belong to them or the answer is
404 ``WALLET_NOT_FOUND``.

Every call is checked against :data:`~lunixi.wallet.values.WALLET_ROUTES`
before anything is sent: an unknown field, a missing required field, an
amount that is not a digit string or a missing ``Idempotency-Key`` raises
:class:`~lunixi.errors.ConfigurationError`. Body fields may be given as a
mapping or as keyword arguments, in camelCase or snake_case.

Single-record answers are the envelope's ``data``; list calls return a
:class:`~lunixi.http.envelope.Page`.

Customer sessions: ``customer_sessions`` opens a merchant-vouched session for
an end user created with ``customerContact`` (permission
``wallet:customer-session:create``); :meth:`WalletClient.portal` then calls the
customer's own portal routes with that session.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, Iterator, List, Mapping, Optional

from .._routes import (
    compact,
    cursor_page,
    data_of,
    fill_path,
    merge_request,
    paginate,
)
from ..api_client import ApiClient, BinaryResponse
from ..errors import ApiError, ConfigurationError
from ..http.envelope import Page, page_info_of
from ._basket import check_basket
from ._checks import (
    apply_rules,
    check_customer_contact,
    check_end_user_phone,
    check_fields,
    pick_query,
    require_amount,
    require_end_user_ip,
    require_idempotency_key,
)
from .customer_tokens import WalletCustomerTokens, to_customer_session_error
from .portal import DEFAULT_REFRESH_SKEW_SECONDS, WalletPortalClient
from .values import (
    WALLET_AMOUNT_FIELDS,
    WALLET_NESTED_FIELDS,
    WALLET_QR_SCALE_MAX,
    WALLET_QR_SCALE_MIN,
    WALLET_ROUTES,
    WalletQrImageFormat,
)

__all__ = [
    "WalletClient",
    "WalletPrograms",
    "WalletEndUsers",
    "WalletAccounts",
    "WalletDeposits",
    "WalletCorporate",
    "WalletFees",
    "WalletTransfers",
    "WalletWithdrawals",
    "WalletOperations",
    "WalletTopups",
    "WalletPayments",
    "WalletQr",
    "WalletBulkPayouts",
    "WalletRewards",
    "WalletPromoCredits",
    "WalletSegments",
    "WalletLoyalty",
    "WalletReferrals",
    "WalletCoupons",
    "WalletQuests",
    "WalletLeaderboards",
    "WalletCampaigns",
    "WalletCustomerSessions",
    "WalletPortalClient",
]

_IMAGE_ACCEPT = "image/svg+xml, image/png, application/json"

Call = Callable[..., Any]


class WalletClient:
    """The wallet surface; money movement and records live on the sub-clients."""

    def __init__(self, api: ApiClient) -> None:
        self._api = api

        def call(
            route: str,
            params: Optional[Mapping[str, Any]] = None,
            body: Optional[Mapping[str, Any]] = None,
            idempotency_key: Optional[str] = None,
            **extra: Any,
        ) -> Any:
            return invoke(api, route, params, body, idempotency_key, **extra)

        self.programs = WalletPrograms(call)
        self.end_users = WalletEndUsers(call)
        self.wallets = WalletAccounts(call)
        self.deposits = WalletDeposits(call)
        self.corporate = WalletCorporate(call)
        self.fees = WalletFees(call)
        self.transfers = WalletTransfers(call)
        self.withdrawals = WalletWithdrawals(call)
        self.operations = WalletOperations(call)
        self.topups = WalletTopups(call)
        self.payments = WalletPayments(call)
        self.qr = WalletQr(call)
        self.bulk_payouts = WalletBulkPayouts(call)
        self.rewards = WalletRewards(call)
        self.promo_credits = WalletPromoCredits(call)
        self.segments = WalletSegments(call)
        self.loyalty = WalletLoyalty(call)
        self.referrals = WalletReferrals(call)
        self.coupons = WalletCoupons(call)
        self.quests = WalletQuests(call)
        self.leaderboards = WalletLeaderboards(call)
        self.campaigns = WalletCampaigns(call)
        self.customer_sessions = WalletCustomerSessions(call)
        # One refresher per client: the single-flight lock is per customer
        # across every portal client this LunixiClient hands out.
        self._customer_tokens = WalletCustomerTokens(self.customer_sessions.refresh)

    def ping(self) -> Any:
        """Checks the key reaches the wallet (signature, product, a ``wallet:*:manage`` permission)."""
        return data_of(invoke(self._api, "ping"))

    def portal(
        self,
        customer_key: str,
        token_store: Any,
        *,
        refresh_skew_seconds: int = DEFAULT_REFRESH_SKEW_SECONDS,
        end_user_ip: Optional[str] = None,
    ) -> WalletPortalClient:
        """The customer's own portal routes (``/api/portal/v1/wallet/me/*``) with a merchant-vouched session.

        Every call carries ``Authorization: Bearer <accessToken>`` and the
        Ed25519 signature of this client's key (the key that opened the
        session). ``customer_key`` names the customer in ``token_store`` (for
        example ``f"{program_id}:{external_customer_id}"``); ``token_store``
        keeps the session tokens (``get`` / ``set`` / ``delete``, optional
        ``with_lock``; encrypted at rest by you). The access token is refreshed
        when it is about to expire or the gateway reports it expired, one
        refresh at a time per customer. ``end_user_ip`` (the customer's IP as
        your server saw it, IPv4 or IPv6) is sent on every portal call as
        ``X-Lunixi-End-User-Ip``, a signal only (3-D Secure, fraud).
        """
        return WalletPortalClient(
            self._api,
            self._customer_tokens,
            customer_key,
            token_store,
            refresh_skew_seconds=refresh_skew_seconds,
            end_user_ip=end_user_ip,
        )


class _Section:
    def __init__(self, call: Call) -> None:
        self._call = call


class WalletPrograms(_Section):
    def list_mine(self) -> Page:
        """The wallet programs of the signing merchant."""
        return to_page(self._call("listMyPrograms"))

    def set_collection_anchor(
        self, program_id: str, request: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """Sets the end user whose wallet collects the program's merchant payments.

        Fields: ``collectionEndUserId``, ``reason``, ``expectedVersion``.
        Leaving ``collectionEndUserId`` out clears the anchor.
        """
        params = {"programId": program_id}
        return data_of(self._call("setCollectionAnchor", params, merge_request(request, fields)))


class WalletEndUsers(_Section):
    def create(
        self,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Creates an end user and their default wallet (``programId``, ``accountType``, ``phone`` …).

        ``phone`` is required for PERSONAL. A BUSINESS end user may be opened without
        it; then ``externalCustomerId`` is required, ``phoneMasked`` is ``None`` and
        the wallet cannot be found by phone.
        """
        body = merge_request(request, fields)
        return data_of(self._call("createEndUser", None, body, idempotency_key))

    def list(self, **filters: Any) -> Page:
        """Filters: ``programId``, ``accountType``, ``status``, ``corporateAccountId``,
        ``merchantCategoryState``, ``limit``, ``cursor``."""
        return to_page(self._call("listEndUsers", {"query": filters}))

    def iterate(self, **filters: Any) -> Iterator[Any]:
        return paginate(lambda page: self.list(**page), filters)

    def get(self, end_user_id: str) -> Any:
        return data_of(self._call("getEndUser", {"endUserId": end_user_id}))

    def get_by_external_id(
        self, external_customer_id: str, program_id: Optional[str] = None
    ) -> Any:
        """Finds an end user by the merchant's own customer id."""
        params = {
            "externalCustomerId": external_customer_id,
            "query": compact({"programId": program_id}),
        }
        return data_of(self._call("getEndUserByExternalId", params))

    def freeze(
        self,
        end_user_id: str,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Freezes the end user (optional ``reason``)."""
        params = {"endUserId": end_user_id}
        body = merge_request(request, fields)
        return data_of(self._call("freezeEndUser", params, body, idempotency_key))

    def close(
        self,
        end_user_id: str,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Closes the end user (optional ``reason``). Every balance must be zero (409
        ``WALLET_BALANCE_NOT_ZERO``) and nothing may be pending (409
        ``WALLET_ENDUSER_PENDING_OPERATIONS``); pending rewards are taken back. The idempotency
        key is required. Returns ``endUser``."""
        params = {"endUserId": end_user_id}
        body = merge_request(request, fields)
        return data_of(self._call("closeEndUser", params, body, idempotency_key))

    def reopen(
        self,
        end_user_id: str,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Reopens a CLOSED end user, a returning customer. Optional ``reason`` and
        ``externalCustomerId`` (the customer's new number at your business; kept when omitted).
        When another end user has that number the gateway answers 409 ``WALLET_ENDUSER_EXISTS``
        with ``details`` ``{endUserId, status, matchedBy}`` (``ApiError.details``). The
        idempotency key is required. Returns ``endUser``."""
        params = {"endUserId": end_user_id}
        body = merge_request(request, fields)
        return data_of(self._call("reopenEndUser", params, body, idempotency_key))

    def get_balances(self, end_user_id: str) -> Any:
        """The balances of the end user's accounts. Each balance row carries
        ``rewardScopes`` (``[{amountMinor, categories[], merchantIds[], storeCodes[],
        earliestExpiresAt}]``, included in ``rewardSpendableMinor``; empty: the reward
        is spendable on any payment)."""
        return data_of(self._call("getBalances", {"endUserId": end_user_id}))

    def get_kyc_level(self, end_user_id: str) -> Any:
        return data_of(self._call("getKycLevel", {"endUserId": end_user_id}))

    def update_kyc_level(
        self,
        end_user_id: str,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Records the KYC level from your own verification (``sourceRef`` = your KYC session id)."""
        params = {"endUserId": end_user_id}
        body = merge_request(request, fields)
        return data_of(self._call("updateKycLevel", params, body, idempotency_key))

    def get_limits(self, end_user_id: str, **filters: Any) -> Any:
        """Limit usage per operation type; ``operationType`` and ``currency`` narrow the answer."""
        return data_of(self._call("getLimits", {"endUserId": end_user_id, "query": filters}))

    def create_wallet(
        self,
        end_user_id: str,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Adds a wallet to the end user (optional ``name``, ``currencies``)."""
        params = {"endUserId": end_user_id}
        body = merge_request(request, fields)
        return data_of(self._call("createWallet", params, body, idempotency_key))

    def start_funding_card_setup(
        self,
        end_user_id: str,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Starts saving a funding card for the end user (permission ``wallet:enduser:manage``).

        Fields: ``buyer``, ``billingAddress``; optional ``returnUrl`` (https only, at
        most 2048, no fragment), ``shippingAddress``. Same buyer / billing rule as the
        card top-up (a missing field is 400 ``payment.order.field_required``). The key
        is required. Returns ``setupId``, ``endUserId``, ``status``, ``url`` (send the
        customer there; valid 30 minutes), ``expiresAt``, ``cardId``, ``card``,
        ``alreadySaved``, ``failureReason``, ``createdAt``, ``completedAt``. The result
        comes as ``wallet.funding_card.added`` (``programId``, ``endUserId``,
        ``externalCustomerId``, ``setupId``, ``cardId``, ``card``, ``alreadySaved``,
        ``occurredAt``) or ``wallet.funding_card.failed`` (``reason``).
        """
        params = {"endUserId": end_user_id}
        body = merge_request(request, fields)
        return data_of(self._call("startFundingCardSetup", params, body, idempotency_key))

    def get_funding_card_setup(self, end_user_id: str, setup_id: str) -> Any:
        """A funding card setup, as :meth:`start_funding_card_setup` returns it
        (permission ``wallet:enduser:read``)."""
        params = {"endUserId": end_user_id, "setupId": setup_id}
        return data_of(self._call("getFundingCardSetup", params))

    def list_funding_cards(self, end_user_id: str) -> Any:
        """The end user's saved funding cards (permission ``wallet:enduser:read``):
        ``items`` (``id``, ``name``, ``maskedNumber``, ``lastFour``, ``expireMonth``,
        ``expireYear``, ``brand``, ``bankName``, ``createdAt``) and
        ``cardStorageEnabled``."""
        return data_of(self._call("listFundingCards", {"endUserId": end_user_id}))

    def delete_funding_card(self, end_user_id: str, card_id: str) -> Any:
        """Deletes a saved funding card (permission ``wallet:enduser:manage``):
        ``{deleted: True}``."""
        params = {"endUserId": end_user_id, "cardId": card_id}
        return data_of(self._call("deleteFundingCard", params))


class WalletAccounts(_Section):
    def create_account(
        self, wallet_id: str, currency: str, *, idempotency_key: Optional[str] = None
    ) -> Any:
        """Adds a currency account to a wallet."""
        params = {"walletId": wallet_id}
        body = {"currency": currency}
        return data_of(self._call("createWalletAccount", params, body, idempotency_key))

    def lookup(self, request: Optional[Mapping[str, Any]] = None, **fields: Any) -> Any:
        """Resolves a wallet number or phone to ``{exists, walletNo, maskedName}`` before a transfer."""
        return data_of(self._call("lookupWallet", None, merge_request(request, fields)))


class WalletDeposits(_Section):
    def list_instructions(self, end_user_id: str) -> Any:
        """Bank transfer details the end user pays into to top up."""
        return data_of(self._call("listDepositInstructions", {"endUserId": end_user_id}))

    def create_instruction(
        self, end_user_id: str, request: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """``walletAccountId``, optional ``currency``."""
        params = {"endUserId": end_user_id}
        body = merge_request(request, fields)
        return data_of(self._call("createDepositInstruction", params, body))

    def simulate_inbound_credit(
        self, request: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """Test only: books an incoming bank transfer as the bank rail would."""
        return data_of(self._call("simulateInboundCredit", None, merge_request(request, fields)))


class WalletCorporate(_Section):
    def create(
        self,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        body = merge_request(request, fields)
        return data_of(self._call("createCorporateAccount", None, body, idempotency_key))

    def list(self, **filters: Any) -> Page:
        """Filters: ``programId``, ``status``, ``limit``, ``cursor``."""
        return to_page(self._call("listCorporateAccounts", {"query": filters}))

    def iterate(self, **filters: Any) -> Iterator[Any]:
        return paginate(lambda page: self.list(**page), filters)

    def import_employees(
        self,
        corporate_account_id: str,
        rows: List[Mapping[str, Any]],
        *,
        idempotency_key: Optional[str] = None,
    ) -> Any:
        """Imports up to 1000 employees at once; all or nothing (422 writes nothing).

        Each row: ``phone``, optional ``displayName``, ``externalCustomerId``, ``kycRef``.
        """
        params = {"corporateAccountId": corporate_account_id}
        body = {"rows": rows}
        return data_of(self._call("importCorporateEmployees", params, body, idempotency_key))

    def offboard_employees(
        self,
        corporate_account_id: str,
        rows: List[Mapping[str, Any]],
        *,
        reason: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> Any:
        """Each row: ``endUserId`` or ``externalCustomerId``."""
        params = {"corporateAccountId": corporate_account_id}
        body = compact({"rows": rows, "reason": reason})
        return data_of(self._call("offboardCorporateEmployees", params, body, idempotency_key))


class WalletFees(_Section):
    def quote(self, request: Optional[Mapping[str, Any]] = None, **fields: Any) -> Any:
        """The fee, tax and total charge an operation would cost, and why.

        Optional ``endUserId``, ``rail``, ``recipientType``,
        ``merchantEndUserId`` apply the customer's fee rules. The answer adds
        ``appliedRuleKey``, ``appliedRuleName``, ``resultKind``
        (:class:`WalletFeeResultKind`), ``tariffFee``, ``clamp``, ``allowance``
        and, with ``endUserId``, a signed ``feeQuoteToken`` to send back when
        starting the operation.

        Card spending (``operationType`` ``CARD_AUTH``): the optional
        ``merchantCode`` (4 digits), ``spendRegion``
        (:class:`WalletFeeSpendRegion`) and ``cardEntryMode``
        (:class:`WalletFeeCardEntryMode`) give the fee a real card spend would
        be charged; a field left out counts as not provided with the spend.
        With another ``operationType`` the gateway refuses them (400
        ``WALLET_VALIDATION``).

        Card top-up (``TOPUP_CARD``): ``amountTooLow`` is ``True`` when fee +
        tax is not less than the amount; starting that top-up is refused (422
        ``WALLET_TOPUP_AMOUNT_TOO_LOW``, the card is not charged).
        """
        return data_of(self._call("quoteFees", None, merge_request(request, fields)))


class WalletTransfers(_Section):
    """Money moves in two steps.

    ``initiate_*`` reserves the limit and returns ``{operationId,
    integrityHash, nonce, otpRequired, …}``; ``complete_*`` with the same
    ``integrityHash`` and ``nonce`` (and the OTP when ``otpRequired``) commits
    it. Quote first to show the fee; send its ``feeQuoteToken`` back to
    ``initiate_*`` to hold that fee (``scheduleVersionId`` keeps working). If
    the fee changed before the customer confirmed, ``initiate_*`` is refused
    (:func:`is_wallet_fee_requote_required`): quote again, show the new fee
    and ask again.
    """

    def quote_w2w(self, request: Optional[Mapping[str, Any]] = None, **fields: Any) -> Any:
        """Quotes a wallet-to-wallet transfer."""
        return data_of(self._call("quoteW2W", None, merge_request(request, fields)))

    def initiate_w2w(
        self,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        body = merge_request(request, fields)
        return data_of(self._call("initiateW2W", None, body, idempotency_key))

    def complete_w2w(
        self,
        operation_id: str,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        body = with_operation_id(operation_id, merge_request(request, fields))
        params = {"operationId": operation_id}
        return data_of(self._call("completeW2W", params, body, idempotency_key))

    def resend_w2w_otp(
        self, operation_id: str, request: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """Sends the code of a wallet-to-wallet transfer again (no Idempotency-Key).

        Body: ``endUserId``; optional ``otpDestination`` (the first send's) and
        ``locale``. Only for a transfer started with the merchant API that is still
        waiting for the code; the channel and the destination stay as on the first
        send. Refused before ``resendAvailableAt`` and after the most sends; the
        previous code stops working. Answer: ``operationId``, ``otpChannel``,
        ``destinationMasked``, ``expiresAt``, ``resendAvailableAt``.
        """
        params = {"operationId": operation_id}
        return data_of(self._call("resendW2WOtp", params, merge_request(request, fields)))

    def cancel_w2w(
        self, operation_id: str, request: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """Cancels a wallet-to-wallet transfer (no Idempotency-Key).

        Body: ``endUserId``. Only for a transfer started with the merchant API that
        is not completed (``INITIALIZED``, ``CHALLENGED``); a completed or held one is
        refused (``WALLET_OPERATION_STATE_INVALID``). The transfer becomes ``FAILED``
        (``failureCode`` ``WALLET_TRANSFER_CANCELLED``), the reserved limit is
        released and ``wallet.transfer.failed`` is sent; no money moves. A repeat
        returns the same answer: ``operationId``, ``status``, ``failureCode``.
        """
        params = {"operationId": operation_id}
        return data_of(self._call("cancelW2W", params, merge_request(request, fields)))

    def quote_w2_iban(self, request: Optional[Mapping[str, Any]] = None, **fields: Any) -> Any:
        """Quotes a transfer to an IBAN."""
        return data_of(self._call("quoteW2Iban", None, merge_request(request, fields)))

    def initiate_w2_iban(
        self,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        body = merge_request(request, fields)
        return data_of(self._call("initiateW2Iban", None, body, idempotency_key))

    def complete_w2_iban(
        self,
        operation_id: str,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        body = with_operation_id(operation_id, merge_request(request, fields))
        params = {"operationId": operation_id}
        return data_of(self._call("completeW2Iban", params, body, idempotency_key))


class WalletWithdrawals(_Section):
    """Withdrawal to the end user's own bank account (the same two steps as transfers)."""

    def quote(self, request: Optional[Mapping[str, Any]] = None, **fields: Any) -> Any:
        return data_of(self._call("quoteBankWithdrawal", None, merge_request(request, fields)))

    def initiate(
        self,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        body = merge_request(request, fields)
        return data_of(self._call("initiateBankWithdrawal", None, body, idempotency_key))

    def complete(
        self,
        operation_id: str,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        body = with_operation_id(operation_id, merge_request(request, fields))
        params = {"operationId": operation_id}
        return data_of(self._call("completeBankWithdrawal", params, body, idempotency_key))

    def get(self, operation_id: str) -> Any:
        """``{operation, history}``."""
        return data_of(self._call("getWithdrawal", {"operationId": operation_id}))


class WalletOperations(_Section):
    def list(self, **filters: Any) -> Page:
        """Filters: ``endUserId``, ``walletAccountId``, ``status``, ``operationType``,
        ``destinationWalletAccountId``, ``participantWalletAccountId`` (source OR
        destination account, one cursor), ``createdFrom`` (inclusive) / ``createdTo``
        (exclusive) ISO 8601, ``orderRefPrefix`` (case-sensitive, at most 128),
        ``idempotencyKey`` (the exact key of the request that opened the operation;
        an empty list: none yet, the request may still be running), ``limit``,
        ``cursor``."""
        return to_page(self._call("listOperations", {"query": filters}))

    def iterate(self, **filters: Any) -> Iterator[Any]:
        return paginate(lambda page: self.list(**page), filters)

    def get(self, operation_id: str) -> Any:
        """``{operation, history}``."""
        return data_of(self._call("getOperation", {"operationId": operation_id}))

    def get_receipt(self, operation_id: str) -> Any:
        return data_of(self._call("getOperationReceipt", {"operationId": operation_id}))


class WalletTopups(_Section):
    def start_card(
        self,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Starts a card top-up.

        Render ``checkoutFormContent`` (or follow ``redirectUrl`` /
        ``threeDsHtml``); the wallet is credited when the payment completes
        (``wallet.topup.completed``). Optional ``paymentMethods``
        (:class:`~lunixi.wallet.values.WalletTopupFormMethod`, at most 16) narrows
        the program's top-up form setting only; a method it does not offer is a 400.

        Optional ``fundingCardId`` pays with a saved funding card of the credited
        account's owner (``end_users.list_funding_cards``): not with the ``saved*``
        fields (400 ``WALLET_VALIDATION``), the key also needs
        ``wallet:enduser:manage`` (403), an unknown or removed card is 404
        ``WALLET_NOT_FOUND``. Optional ``endUserId`` names the owner (another end
        user is a 400). A new card always goes through 3-D Secure; a saved funding
        card may be 2D when the POS limits allow it. ``force3D: true`` forces 3-D
        Secure (``false``: 400). On the form path the answer also carries
        ``checkoutToken`` (the form session), ``checkoutTokenExpiresAt`` (ISO-8601;
        start a new top-up after it), ``threeDsRequired`` (true: send the card to
        ``payments/form/3d``, false: ``payments/form/2d``) and ``cvcRequired`` (ask
        for the CVC unless it is false).
        """
        body = merge_request(request, fields)
        return data_of(self._call("startCardTopup", None, body, idempotency_key))

    def get(self, operation_id: str) -> Any:
        """``{operation, history}``. A refused top-up carries the bank's reason as
        ``operation.declineCode`` (a normalized key such as ``INSUFFICIENT_FUNDS``;
        ``None`` otherwise); ``failureCode`` stays as it was."""
        return data_of(self._call("getTopup", {"operationId": operation_id}))

    def refund(
        self, operation_id: str, request: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """Refunds a card top-up to the card.

        Four eyes: ``approverPrincipal`` is required and must differ from
        ``requesterPrincipal``; binding them to two real people is your
        approval flow's job.
        """
        params = {"operationId": operation_id}
        return data_of(self._call("refundTopup", params, merge_request(request, fields)))

    def agent(
        self,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Cash top-up through an agent of the program."""
        body = merge_request(request, fields)
        return data_of(self._call("agentTopup", None, body, idempotency_key))

    def get_methods(self, program_id: str) -> Any:
        """The top-up methods of a program: ``{topupMethods, topupFormMethods}``.

        ``topupMethods`` are the methods :meth:`start_method` opens
        (``OPEN_BANKING``, ``REQUEST_TO_PAY``, ``SHOPPING_LOAN``; empty when none);
        ``topupFormMethods`` the methods the card top-up form opens
        (:class:`~lunixi.wallet.values.WalletTopupFormMethod`; ``["CARD"]``
        without a setting)."""
        return data_of(self._call("getProgramTopupMethods", {"programId": program_id}))

    def list_method_banks(self, **filters: Any) -> Any:
        """Banks the customer can choose for a method top-up:
        ``{items: [{bankCode, bankName}]}``, empty when the program does not offer
        the method. Filters: ``programId``, ``method`` (both required)."""
        return data_of(self._call("listMethodTopupBanks", {"query": filters}))

    def start_method(
        self,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Starts a top-up by open banking, request-to-pay or shopping loan (method). Fields:
        ``method``, ``creditWalletAccountId``, ``amount``, ``currency``; optional
        ``returnUrl``, ``bankCode``, ``iban``, ``accountHolderName``, ``buyer``,
        ``billingAddress``, ``shippingAddress``. The idempotency key is required."""
        body = merge_request(request, fields)
        return data_of(self._call("startMethodTopup", None, body, idempotency_key))

    def start_loan_verification(
        self, operation_id: str, request: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """Shopping-loan top-up: starts the customer's verification (a code is sent). Fields:
        ``identityNumber``, ``birthDate``, ``phone``."""
        params = {"operationId": operation_id}
        body = merge_request(request, fields)
        return data_of(self._call("startLoanTopupVerification", params, body))

    def resend_loan_verification(self, operation_id: str) -> Any:
        """Shopping-loan top-up: sends the started verification's code again (no
        body): ``{verificationId, maskedPhone, expiresAt, resendAvailableAt}``.
        Within 60 seconds 429 ``WALLET_OTP_COOLDOWN``
        (``details.retryAfterSeconds``); after five codes 429
        ``WALLET_OTP_RESEND_LIMIT``."""
        return data_of(self._call("resendLoanTopupVerification", {"operationId": operation_id}))

    def get_loan_offers(
        self, operation_id: str, request: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """Shopping-loan top-up: the loan offers after the code. Fields: ``verificationId``,
        ``code``."""
        params = {"operationId": operation_id}
        body = merge_request(request, fields)
        return data_of(self._call("getLoanTopupOffers", params, body))

    def start_loan(
        self,
        operation_id: str,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Shopping-loan top-up: starts the chosen offer. Fields: ``offerId``; optional
        ``consent`` (``{textId, version, acceptedAt}``: the consent text the customer
        accepted, ``acceptedAt`` ISO-8601 with a time zone). The idempotency key is
        required. Errors of the loan steps:
        :class:`~lunixi.wallet.values.WalletLoanTopupErrorCode`."""
        params = {"operationId": operation_id}
        body = merge_request(request, fields)
        return data_of(self._call("startLoanTopupOffer", params, body, idempotency_key))


class WalletPayments(_Section):
    """The end user pays the merchant.

    The creditor is the wallet terminal bound to the signing key
    (``WALLET_TERMINAL_*`` 403 without one); a ``businessAccountId`` in the
    body is refused.
    """

    def request(
        self,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Asks the buyer (by wallet number or phone) to pay; approve with :meth:`approve`.

        ``basketItems`` is required: what the buyer pays for, line by line (1-200
        items, see :data:`~lunixi.wallet.values.WALLET_BASKET_ITEM_FIELDS`). ``price``
        is the line total in minor units and the prices add up to ``amount``;
        ``orderDescription`` (at most 140 characters) is the order title the buyer sees.

        Optional ``couponCode`` and ``pointsToUse`` (positive integer string) apply a
        coupon and loyalty points at payment; the answer adds ``discountTotal``,
        ``customerCharge`` (taken from the buyer's balance: ``buyerTotalCharge`` −
        ``discountTotal``) and ``discounts``. The business receives the full ``amount``.

        Optional ``priceQuoteId``: the ``quoteId`` of :meth:`price_basket` (same
        customer, terminal, basket and amount); the instant discount is taken off
        what the customer pays.
        """
        body = merge_request(request, fields)
        return data_of(self._call("requestPayment", None, body, idempotency_key))

    def platform_buy(
        self,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Platform payment (``POST /payments/platform/buy``, key permission ``wallet:payment:platform``).

        Asks the buyer to pay any business wallet of the program, named by the
        business's own customer id (``businessExternalCustomerId``, required; a
        business wallet in the buyer's program). The buyer is
        ``buyerExternalCustomerId``, ``buyerWalletNo`` or ``buyerPhone``. Same body
        as :meth:`request` without ``cashierRef`` (400), ``priceQuoteId`` included;
        same answer. Approve with
        :meth:`approve`; with this permission :meth:`refund` works only on payments
        started here.
        """
        body = merge_request(request, fields)
        return data_of(self._call("requestPlatformPayment", None, body, idempotency_key))

    def quote(self, request: Optional[Mapping[str, Any]] = None, **fields: Any) -> Any:
        """Coupon / points preview at payment: coupon discount, points used and their value,
        remaining amount and the most points usable. Fields: ``amount``, ``currency``; optional
        ``buyerWalletNo``, ``buyerPhone``, ``couponCode``, ``pointsToUse`` (omit it to read only
        ``maxUsablePoints``). Reserves nothing; fees and tax are not part of it."""
        body = merge_request(request, fields)
        return data_of(self._call("quotePaymentDiscount", None, body))

    def price_basket(self, request: Optional[Mapping[str, Any]] = None, **fields: Any) -> Any:
        """Instant discount at the till before the payment (no Idempotency-Key).

        Prices the basket with the INSTANT campaigns. Fields: ``amount``,
        ``currency``, ``basketItems``; optional ``buyerWalletNo``, ``buyerPhone``,
        ``paymentCode`` (only read, not used up), ``orderDescription``. The basket
        is checked as for :meth:`request`; a ``businessAccountId`` is refused.
        Returns ``quoteId`` (valid 2 minutes, single use; ``None`` when no campaign
        applies), ``currency``, ``amount``, ``discountTotal``, ``payableAmount``,
        ``expiresAt``, ``discounts`` (``[{campaignId, amount, lines: [{lineNo,
        amount}]}]``). Send ``quoteId`` to :meth:`request`, :meth:`platform_buy` or
        :meth:`collect` as ``priceQuoteId``; errors are
        :class:`~lunixi.wallet.values.WalletPriceQuoteErrorCode`.
        """
        body = merge_request(request, fields)
        return data_of(self._call("priceBasket", None, body))

    def approve(
        self,
        operation_id: str,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        params = {"operationId": operation_id}
        body = merge_request(request, fields)
        return data_of(self._call("approvePayment", params, body, idempotency_key))

    def collect(
        self,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Collects with the payment code the buyer shows (customer-presented).

        ``basketItems`` is required, as for :meth:`request`. Optional ``couponCode``
        applies a coupon at payment; points are chosen by the customer when creating the
        code (``pointsToUse`` here is refused, 400 ``WALLET_POINTS_NOT_ACCEPTED``). The
        answer carries ``discountTotal``, ``customerCharge`` and ``discounts``.
        Optional ``priceQuoteId`` from :meth:`price_basket`.
        """
        body = merge_request(request, fields)
        return data_of(self._call("collectByCode", None, body, idempotency_key))

    def get(self, operation_id: str) -> Any:
        """``{operation, history}``; ``operation`` carries the basket (``basketItems`` with
        ``lineNo``, ``orderDescription``, ``basketItemCount``, ``basketDigest``) and the
        coupon / points discount (``discountAmount``, ``discounts``)."""
        return data_of(self._call("getPayment", {"operationId": operation_id}))

    def refund(
        self,
        operation_id: str,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Refunds a completed payment in full or in part.

        Without ``amount`` and ``items`` the remaining amount is refunded;
        ``items`` (``lineNo``, ``amount?``, ``quantity?``) names the returned
        basket lines. The payment becomes ``REVERSED`` with the last refund.
        ``currency`` and ``orderRef`` are optional checks. The key is required
        and is the refund's identity: retry a timeout or 5xx with the same key;
        a new key is a new refund.

        ``refundedAmount`` is the refund's principal (discount included);
        ``customerRefundAmount`` is what goes back to the customer
        (``customerCashAmount`` to the main balance + ``customerRewardAmount`` to
        the reward balance), ``discountRefundAmount`` the share returned to the
        discount's payer, ``totalCustomerRefunded`` the running total (minor-unit
        strings, ``None`` for an older refund that cannot be split).
        """
        params = {"operationId": operation_id}
        body = merge_request(request, fields)
        return data_of(self._call("refundPayment", params, body, idempotency_key))

    def get_commission(self, business_account_id: str) -> Any:
        params = {"businessAccountId": business_account_id}
        return data_of(self._call("getBusinessCommission", params))


class WalletQr(_Section):
    def create(
        self,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Static QR codes carry no amount; dynamic ones require it.

        A ``MERCHANT_DYNAMIC`` QR requires ``basketItems`` (and takes
        ``orderDescription``); the other types refuse a basket.
        """
        body = merge_request(request, fields)
        return data_of(self._call("createQr", None, body, idempotency_key))

    def list(self, **filters: Any) -> Page:
        """Filters: ``programId``, ``qrType``, ``status``, ``targetEndUserId``, ``limit``, ``cursor``."""
        return to_page(self._call("listQr", {"query": filters}))

    def iterate(self, **filters: Any) -> Iterator[Any]:
        return paginate(lambda page: self.list(**page), filters)

    def get(self, qr_id: str) -> Any:
        return data_of(self._call("getQr", {"qrId": qr_id}))

    def image(
        self, qr_id: str, *, format: Optional[str] = None, scale: Optional[int] = None
    ) -> BinaryResponse:
        """The QR as an image (``BinaryResponse``): ``format`` ``svg`` (default) or ``png``, ``scale`` 1–20."""
        if format is not None and format not in WalletQrImageFormat.ALL:
            raise ConfigurationError(
                f"QR image format must be one of {', '.join(WalletQrImageFormat.ALL)}."
            )
        if scale is not None and (
            isinstance(scale, bool)
            or not isinstance(scale, int)
            or not WALLET_QR_SCALE_MIN <= scale <= WALLET_QR_SCALE_MAX
        ):
            raise ConfigurationError(
                f"QR image scale must be an integer {WALLET_QR_SCALE_MIN}-{WALLET_QR_SCALE_MAX}."
            )
        query = compact({"format": format, "scale": scale})
        return self._call("getQrImage", {"qrId": qr_id, "query": query})

    def revoke(self, qr_id: str) -> Any:
        return data_of(self._call("revokeQr", {"qrId": qr_id}))

    def parse(self, payload: str) -> Any:
        """Decodes a scanned QR payload."""
        return data_of(self._call("parseQr", None, {"payload": payload}))


class WalletBulkPayouts(_Section):
    """Bulk payouts follow maker-checker.

    The approver must be a DIFFERENT key than the creator (the principal is
    the signing key id). Creating needs ``wallet:bulk:create``; submit,
    approve, process and retry-failed need ``wallet:bulk:approve`` — so the
    maker key holds both, the checker key holds ``wallet:bulk:approve``.
    """

    def create(
        self,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """``programId``, ``sourceWalletAccountId``, ``currency``, ``items`` (each ``targetType``,
        ``targetRef``, ``amount``, optional ``beneficiaryName``), optional ``reason``."""
        body = merge_request(request, fields)
        return data_of(self._call("createBulkPayout", None, body, idempotency_key))

    def list(self, **filters: Any) -> Page:
        """Filters: ``programId``, ``status``, ``limit``."""
        return to_page(self._call("listBulkPayouts", {"query": filters}))

    def get(self, batch_id: str) -> Any:
        return data_of(self._call("getBulkPayout", {"batchId": batch_id}))

    def list_items(self, batch_id: str, **filters: Any) -> Page:
        """Filters: ``status``, ``limit``."""
        return to_page(self._call("listBulkPayoutItems", {"batchId": batch_id, "query": filters}))

    def submit(self, batch_id: str) -> Any:
        return data_of(self._call("submitBulkPayout", {"batchId": batch_id}))

    def approve(self, batch_id: str, *, approve: bool = True, reason: Optional[str] = None) -> Any:
        """``approve=False`` declines the batch with ``reason``."""
        body = compact({"approve": approve, "reason": reason})
        return data_of(self._call("approveBulkPayout", {"batchId": batch_id}, body))

    def reject(self, batch_id: str, *, reason: Optional[str] = None) -> Any:
        body = compact({"reason": reason})
        return data_of(self._call("rejectBulkPayout", {"batchId": batch_id}, body))

    def process(self, batch_id: str) -> Any:
        return data_of(self._call("processBulkPayout", {"batchId": batch_id}))

    def retry_failed(self, batch_id: str) -> Any:
        return data_of(self._call("retryFailedBulkPayout", {"batchId": batch_id}))


class WalletRewards(_Section):
    """Event rewards: report customer events, read the rewards they earned, export grants."""

    def list_event_types(self, **filters: Any) -> Page:
        """Reward event types defined for your program. Filters: ``programId``, ``status``
        (``ACTIVE``, ``DISABLED``, ``ARCHIVED``; all, archived included, when omitted)."""
        params = {"query": filters}
        return to_page(self._call("listRewardEventTypes", params))

    def submit_event(self, request: Optional[Mapping[str, Any]] = None, **fields: Any) -> Any:
        """Reports a customer event that may earn a reward. The same eventId again earns nothing
        new (replayed: true). Fields: ``programId``, ``eventTypeCode``, ``eventId``,
        ``endUserId``, ``occurredAt``; optional ``attributes``, ``triggeringOperationId``,
        ``deviceRef``, ``attestation``."""
        body = merge_request(request, fields)
        return data_of(self._call("submitRewardEvent", None, body))

    def dry_run_event(self, request: Optional[Mapping[str, Any]] = None, **fields: Any) -> Any:
        """Previews which rewards an event would earn; nothing is written. Fields: ``programId``,
        ``eventTypeCode``, ``eventId``, ``endUserId``, ``occurredAt``; optional
        ``attributes``, ``triggeringOperationId``, ``deviceRef``, ``attestation``."""
        body = merge_request(request, fields)
        return data_of(self._call("dryRunRewardEvent", None, body))

    def attest_event(
        self, reward_event_id: str, request: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """Sends the verifier attestation of an event whose type is verified by a signed
        attestation (written once). Fields: ``attestation``."""
        params = {"rewardEventId": reward_event_id}
        body = merge_request(request, fields)
        return data_of(self._call("attestRewardEvent", params, body))

    def list_events(self, **filters: Any) -> Page:
        """Reported reward events. Filters: ``programId``, ``endUserId``, ``status``,
        ``eventTypeCode``, ``limit``."""
        params = {"query": filters}
        return to_page(self._call("listRewardEvents", params))

    def get_event(self, reward_event_id: str) -> Any:
        """One reward event."""
        params = {"rewardEventId": reward_event_id}
        return data_of(self._call("getRewardEvent", params))

    def cancel_event(
        self, reward_event_id: str, request: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """Cancels a reward event (its pending rewards are not paid). Optional: ``reason``."""
        params = {"rewardEventId": reward_event_id}
        body = merge_request(request, fields)
        return data_of(self._call("cancelRewardEvent", params, body))

    def list_awards(self, **filters: Any) -> Page:
        """Rewards earned from events. Filters: ``campaignId``, ``status``, ``endUserId``,
        ``beneficiaryRole``, ``limit``."""
        params = {"query": filters}
        return to_page(self._call("listRewardAwards", params))

    def list_grants(self, **filters: Any) -> Page:
        """Rewards granted to end users (every source). Filters: ``campaignId``, ``endUserId``,
        ``status``, ``sourceKind``, ``limit``."""
        params = {"query": filters}
        return to_page(self._call("listRewardGrants", params))

    def export_grants(self, **filters: Any) -> Any:
        """Granted rewards as export rows (rows, nextCursor). Filters: ``from``, ``to``,
        ``campaignId``, ``limit``, ``cursor``."""
        params = {"query": filters}
        return data_of(self._call("exportRewardGrants", params))

    def export_ledger(self, **filters: Any) -> Any:
        """The unified reward ledger: every reward type (cashback, event, referral, promo credit,
        coupon, quest, leaderboard, badge) in one stream, oldest first, as rows and nextCursor;
        amounts are minor-unit strings. Filters: ``from``, ``to`` (window at most 366 days),
        ``campaignId``, ``endUserId``, ``types`` (comma-separated, e.g. ``CASHBACK,BADGE``),
        ``limit`` (1-1000), ``cursor``. Permission ``wallet:report:read``."""
        params = {"query": filters}
        return data_of(self._call("exportRewardLedger", params))

    def get_earn_opportunities(self, end_user_id: str, **filters: Any) -> Any:
        """What the end user can earn now (campaigns open to them). Filters: ``programId``,
        ``language`` (``programId`` required)."""
        params = {"endUserId": end_user_id, "query": filters}
        return data_of(self._call("getEarnOpportunities", params))

    def list_history(self, end_user_id: str, **filters: Any) -> Page:
        """The end user's reward movements (cashback, event reward, referral, promo credit,
        coupon, quest, leaderboard), newest first. Filters: ``language``, ``limit`` (1-100),
        ``cursor``, ``kinds`` (comma-separated, e.g. ``CASHBACK,EVENT,REFERRAL``; at most 10).
        Items carry ``rewardKind``, ``amountMinor``, ``asset``, ``status``, ``campaignId``,
        ``campaignName``, ``title``, ``description``. Permission ``wallet:enduser:read``."""
        params = {"endUserId": end_user_id, "query": filters}
        return to_page(self._call("listEndUserRewardHistory", params))


class WalletPromoCredits(_Section):
    """Promo credit: grant a campaign credit to an end user, list and reverse it."""

    def grant(
        self,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Grants promo credit to an end user from a campaign budget. The same externalRef never
        grants twice. Fields: ``programId``, ``campaignId``, ``endUserId``, ``amountMinor``,
        ``reasonCode``, ``externalRef``; optional ``reasonText``. The idempotency key is
        required."""
        body = merge_request(request, fields)
        return data_of(self._call("grantPromoCredit", None, body, idempotency_key))

    def list(self, **filters: Any) -> Page:
        """Promo credits. Filters: ``campaignId``, ``endUserId``, ``status``, ``limit``."""
        params = {"query": filters}
        return to_page(self._call("listPromoCredits", params))

    def reverse(
        self, promo_credit_id: str, request: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """Reverses a promo credit. Optional: ``reason``."""
        params = {"promoCreditId": promo_credit_id}
        body = merge_request(request, fields)
        return data_of(self._call("reversePromoCredit", params, body))


class WalletSegments(_Section):
    """Customer groups (segments): list groups and members, add or remove up to 1000 customers
    per request on a manually managed group. Permissions ``wallet:segment:read`` /
    ``wallet:segment:write``."""

    def list(self, **filters: Any) -> Page:
        """Customer groups. Filter: ``programId``."""
        params = {"query": filters}
        return to_page(self._call("listSegments", params))

    def list_members(self, segment_id: str, **filters: Any) -> Page:
        """Members of a group, cursor paged. Filters: ``limit`` (1-200), ``cursor``."""
        params = {"segmentId": segment_id, "query": filters}
        return to_page(self._call("listSegmentMembers", params))

    def add_members(
        self,
        segment_id: str,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Adds customers to a manually managed group. Fields: ``endUserIds`` (1-1000),
        ``reason`` (3-400 characters). Row results ``ADDED``, ``ALREADY_MEMBER``,
        ``NOT_FOUND``. The idempotency key is required."""
        params = {"segmentId": segment_id}
        body = merge_request(request, fields)
        return data_of(self._call("addSegmentMembers", params, body, idempotency_key))

    def remove_members(
        self,
        segment_id: str,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Removes customers from a manually managed group. Fields: ``endUserIds`` (1-1000),
        ``reason``. Row results ``REMOVED``, ``NOT_MEMBER``. The idempotency key is required."""
        params = {"segmentId": segment_id}
        body = merge_request(request, fields)
        return data_of(self._call("removeSegmentMembers", params, body, idempotency_key))


class WalletLoyalty(_Section):
    """Loyalty of an end user: points, points about to expire, tier and distance to the next
    tier, badges, the points ledger, and converting points into balance on the customer's own
    wallet account. Permissions ``wallet:loyalty:read`` / ``wallet:loyalty:redeem``."""

    def get_summary(self, end_user_id: str, **filters: Any) -> Any:
        """Points balance per loyalty program with the points expiring soon, tier with
        ``nextTier``, and badges. Filters: ``loyaltyProgramId``, ``expiringWithinDays`` (1-366,
        default 30)."""
        params = {"endUserId": end_user_id, "query": filters}
        return data_of(self._call("getLoyaltySummary", params))

    def list_ledger(self, end_user_id: str, **filters: Any) -> Page:
        """Points movements, newest first. Filters: ``loyaltyProgramId`` (required when there
        are several loyalty programs), ``limit`` (1-200), ``cursor``."""
        params = {"endUserId": end_user_id, "query": filters}
        return to_page(self._call("listLoyaltyLedger", params))

    def redeem(
        self,
        end_user_id: str,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Converts points into balance on the customer's own wallet account, at the program's
        rate. Fields: ``loyaltyProgramId``, ``walletAccountId``, ``points`` (positive integer
        string). The idempotency key is required."""
        params = {"endUserId": end_user_id}
        body = merge_request(request, fields)
        return data_of(self._call("redeemLoyaltyPoints", params, body, idempotency_key))


class WalletReferrals(_Section):
    """Referrals (invite and earn): referral codes, invites, attaching a referee, funnel and
    lists."""

    def get_or_create_code(self, end_user_id: str) -> Any:
        """The end user's referral code; created on first call."""
        params = {"endUserId": end_user_id}
        return data_of(self._call("getOrCreateReferralCode", params))

    def set_custom_code(
        self, end_user_id: str, request: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """Sets a custom referral code for the end user. Fields: ``referralCode``; optional
        ``campaignId``."""
        params = {"endUserId": end_user_id}
        body = merge_request(request, fields)
        return data_of(self._call("setCustomReferralCode", params, body))

    def get_summary(self, end_user_id: str, **filters: Any) -> Any:
        """The end user's referral summary (code, invites, rewards). ``rewardAvailable``: the
        referral campaign is live and its budget is not used up. Filters: ``language``."""
        params = {"endUserId": end_user_id, "query": filters}
        return data_of(self._call("getEndUserReferral", params))

    def create_invite(
        self, end_user_id: str, request: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """Invites a phone number on behalf of the end user. Fields: ``phone``; optional
        ``sendSms`` (``True``: Lunixi sends the invite SMS with the SMS provider your business set
        up in the panel; without one, 422 and no invite is recorded) and ``language`` (of the SMS
        text). Returns ``invite`` and ``smsStatus`` (``None`` without ``sendSms``, else
        ``QUEUED``; the outcome arrives as ``wallet.referral.invite_sms_sent`` /
        ``wallet.referral.invite_sms_failed``)."""
        params = {"endUserId": end_user_id}
        body = merge_request(request, fields)
        return data_of(self._call("createReferralInvite", params, body))

    def list_invites(self, end_user_id: str, **filters: Any) -> Page:
        """The end user's invites. Filters: ``limit``."""
        params = {"endUserId": end_user_id, "query": filters}
        return to_page(self._call("listReferralInvites", params))

    def validate_code(self, code: str, **filters: Any) -> Any:
        """Checks a referral code before sign-up (an invalid code says only valid: false).
        Filters: ``programId``, ``language`` (``programId`` required)."""
        params = {"code": code, "query": filters}
        return data_of(self._call("validateReferralCode", params))

    def attach(self, request: Optional[Mapping[str, Any]] = None, **fields: Any) -> Any:
        """Attaches a new end user (referee) to the referrer, by code or by referrer id. Fields:
        ``refereeEndUserId``; optional ``referralCode``, ``referrerEndUserId``, ``deviceRef``."""
        body = merge_request(request, fields)
        return data_of(self._call("attachReferral", None, body))

    def get_funnel(self, **filters: Any) -> Any:
        """Referral funnel counts. Filters: ``programId``, ``campaignId``, ``from``, ``to``."""
        params = {"query": filters}
        return data_of(self._call("getReferralFunnel", params))

    def list_top_referrers(self, **filters: Any) -> Page:
        """Referrers ranked by referral count. Filters: ``programId``, ``campaignId``, ``from``,
        ``to``, ``limit`` (``programId`` required)."""
        params = {"query": filters}
        return to_page(self._call("listTopReferrers", params))

    def list(self, **filters: Any) -> Page:
        """Referrals. Filters: ``programId``, ``campaignId``, ``status``, ``reason``,
        ``referrerEndUserId``, ``refereeEndUserId``, ``from``, ``to``, ``cursor``, ``limit``."""
        params = {"query": filters}
        return to_page(self._call("listReferrals", params))

    def get(self, referral_id: str) -> Any:
        """One referral."""
        params = {"referralId": referral_id}
        return data_of(self._call("getReferral", params))


class WalletCoupons(_Section):
    """Coupons: redeem, "get the code", the end user's coupons, campaign coupon codes,
    redemptions and partner coupons. Coupon and campaign reads carry
    ``redemptionChannel`` and ``partnerName``."""

    def redeem(
        self,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Redeems a coupon code (or coupon QR) for an end user. Fields: ``programId``,
        ``endUserId``; optional ``couponCode``, ``qrPayload``, ``channel``, ``requestRef``.
        The idempotency key is required."""
        body = merge_request(request, fields)
        return data_of(self._call("redeemCoupon", None, body, idempotency_key))

    def claim_code(
        self, campaign_id: str, request: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """Claims a coupon code ("get the code") for an end user (no Idempotency-Key).

        Permission ``wallet:reward:event``. Fields: ``programId``, ``endUserId``;
        optional ``requestRef`` (at most 128 printable ASCII, no spaces; the same
        value returns the same code),
        ``language`` (at most 16). Returns ``coupon`` (``code``, ``campaignId``,
        ``title``, ``description``, ``imageUrl``, ``validUntil``,
        ``redemptionChannel``, ``partnerName``) or ``None``, and ``alreadyClaimed``.
        No code left: 409 ``WALLET_COUPON_OUT_OF_STOCK``. A claim sends
        ``wallet.coupon.claimed`` (without the code itself).
        """
        params = {"campaignId": campaign_id}
        body = merge_request(request, fields)
        return data_of(self._call("claimCouponCode", params, body))

    def list_for_end_user(self, end_user_id: str, **filters: Any) -> Page:
        """The end user's coupons. Filters: ``programId``, ``language`` (``programId`` required)."""
        params = {"endUserId": end_user_id, "query": filters}
        return to_page(self._call("listEndUserCoupons", params))

    def create_code(
        self, campaign_id: str, request: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """Adds a coupon code to a coupon campaign. Fields: ``code``; optional
        ``maxRedemptions``, ``validFrom``, ``validUntil``."""
        params = {"campaignId": campaign_id}
        body = merge_request(request, fields)
        return data_of(self._call("createCouponCode", params, body))

    def generate_codes(
        self,
        campaign_id: str,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Generates a batch of coupon codes. The same key never generates a second batch.
        Fields: ``count``; optional ``length``, ``prefix``, ``validFrom``, ``validUntil``. The
        idempotency key is required."""
        params = {"campaignId": campaign_id}
        body = merge_request(request, fields)
        return data_of(self._call("generateCouponCodes", params, body, idempotency_key))

    def list_codes(self, campaign_id: str, **filters: Any) -> Page:
        """The coupon codes of a campaign. Filters: ``status``, ``batchId``, ``beforeId``,
        ``limit``."""
        params = {"campaignId": campaign_id, "query": filters}
        return to_page(self._call("listCouponCodes", params))

    def set_code_status(
        self, coupon_code_id: str, request: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """Activates or deactivates a coupon code. Fields: ``status``."""
        params = {"couponCodeId": coupon_code_id}
        body = merge_request(request, fields)
        return data_of(self._call("setCouponCodeStatus", params, body))

    def get_code_qr(self, coupon_code_id: str) -> Any:
        """The QR payload of a coupon code."""
        params = {"couponCodeId": coupon_code_id}
        return data_of(self._call("getCouponCodeQr", params))

    def list_redemptions(self, **filters: Any) -> Page:
        """Coupon redemptions. Filters: ``campaignId``, ``endUserId``, ``status``, ``limit``,
        ``channel`` (``APP``, ``QR``, ``API``, ``PANEL``, ``PAYMENT``, ``PARTNER``)."""
        params = {"query": filters}
        return to_page(self._call("listCouponRedemptions", params))

    def verify_partner(self, request: Optional[Mapping[str, Any]] = None, **fields: Any) -> Any:
        """Checks a partner coupon (a partner key, permission ``wallet:coupon:partner``;
        no Idempotency-Key).

        Fields: ``programId``, ``couponCode`` (4-40 of ``[A-Za-z0-9 -]``; spaces and
        dashes are dropped). Returns ``coupon`` (``couponCode``, ``campaignId``,
        ``campaignName``, ``partnerName``, ``status``
        (:class:`~lunixi.wallet.values.WalletPartnerCouponStatus`), ``validUntil``,
        ``claimedAt``, ``redemptionId``, ``redeemedAt``, ``partnerReference``) or
        ``None``.
        """
        body = merge_request(request, fields)
        return data_of(self._call("verifyPartnerCoupon", None, body))

    def redeem_partner(
        self,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Redeems a partner coupon (a partner key, permission ``wallet:coupon:partner``).

        Fields: ``programId``, ``couponCode``; optional ``partnerReference`` (at most
        128). The key is required. Sent again with the same ``partnerReference`` it
        returns the same redemption with ``replayed: True``; with another reference
        409 ``WALLET_COUPON_ALREADY_REDEEMED``. Returns ``coupon`` (as
        :meth:`verify_partner`) and ``replayed``.
        """
        body = merge_request(request, fields)
        return data_of(self._call("redeemPartnerCoupon", None, body, idempotency_key))


class WalletQuests(_Section):
    """Quests: an end user's quests and quest progress."""

    def list_for_end_user(self, end_user_id: str, **filters: Any) -> Page:
        """The end user's quests and their progress. Filters: ``programId``, ``language``
        (``programId`` required)."""
        params = {"endUserId": end_user_id, "query": filters}
        return to_page(self._call("listEndUserQuests", params))

    def list_progress(self, **filters: Any) -> Page:
        """Quest progress across end users. Filters: ``campaignId``, ``endUserId``, ``status``,
        ``limit``."""
        params = {"query": filters}
        return to_page(self._call("listQuestProgress", params))


class WalletLeaderboards(_Section):
    """Leaderboards: standings, periods and period standings of a campaign."""

    def get(self, campaign_id: str, **filters: Any) -> Any:
        """The leaderboard of a campaign (current period unless periodId). Filters: ``periodId``,
        ``endUserId``."""
        params = {"campaignId": campaign_id, "query": filters}
        return data_of(self._call("getLeaderboard", params))

    def list_periods(self, campaign_id: str, **filters: Any) -> Page:
        """The leaderboard periods of a campaign. Filters: ``limit``."""
        params = {"campaignId": campaign_id, "query": filters}
        return to_page(self._call("listLeaderboardPeriods", params))

    def list_standings(self, period_id: str, **filters: Any) -> Page:
        """The standings of a leaderboard period (afterRank pages). Filters: ``afterRank``,
        ``limit``."""
        params = {"periodId": period_id, "query": filters}
        return to_page(self._call("listLeaderboardStandings", params))


class WalletCampaigns(_Section):
    """Campaigns (``wallet:campaign:api``): templates, versions, status, display, business-funded
    budget and reports."""

    def list_templates(self) -> Page:
        """Ready campaign templates."""
        return to_page(self._call("listCampaignTemplates"))

    def create_from_template(
        self, request: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """Creates a campaign (and its first DRAFT version) from a template. Fields:
        ``templateKey``, ``programId``, ``name``, ``asset``, ``rewardQuantity``; optional
        ``eventTypeCode``, ``minAmountMinor``, ``rewardType``, ``rewardOptions``,
        ``payerType``, ``payerAccountRef``, ``totalBudgetMinor``, ``startsAt``, ``endsAt``,
        ``displayMetadata``, ``refereeRewardQuantity``, ``bonusQuantity``, ``tierEveryN``,
        ``basketMatch`` (``{anyOf: {productCategory?, category1?, sku?, barcode?},
        minLineAmount?, minQuantity?}``: NTH_ITEM_DISCOUNT, FIXED_PRICE and BUNDLE
        templates), ``rewardBasketMatch`` (the BUNDLE reward product).
        ``rewardQuantity`` is the bps for NTH_ITEM_DISCOUNT, the price of a group of 2
        for FIXED_PRICE and the reward product's price for BUNDLE (``"0"``: free,
        BUNDLE only)."""
        body = merge_request(request, fields)
        return data_of(self._call("createCampaignFromTemplate", None, body))

    def list(self, **filters: Any) -> Page:
        """Campaigns. Filters: ``programId``, ``kind``."""
        params = {"query": filters}
        return to_page(self._call("listCampaigns", params))

    def create(self, request: Optional[Mapping[str, Any]] = None, **fields: Any) -> Any:
        """Creates a campaign with its first DRAFT version. Fields: ``programId``, ``name``,
        ``asset``; optional ``payerType``, ``payerAccountRef``, ``accrualTiming``,
        ``accrualDelayDays``, ``startsAt``, ``endsAt``, ``stackable``, ``priority``,
        ``exclusiveGroup``, ``perOperationCapMinor``, ``minTransactionAmountMinor``,
        ``totalBudgetMinor``, ``perUserCapMinor``, ``displayMetadata``, ``ruleSet``,
        ``calculatorType``, ``calculatorParams``, ``kind``, ``rewardForm``,
        ``rewardTransferable``, ``rewardExpiryDays``, ``rewardConfig``, ``rewardLimits``,
        ``reviewTimeoutHours``, ``reviewTimeoutAction``, ``budgetAlertPercent``,
        ``paidRewardOnReversal``, ``rewardType``, ``rewardOptions``, ``variants``,
        ``rewardSpendScope`` (``{categories?, merchants?, storeCodes?}``, SPENDABLE
        rewards only: the lists AND, the values in a list OR), ``applyMode``
        (:class:`~lunixi.wallet.values.WalletCampaignApplyMode`),
        ``redemptionChannel``
        (:class:`~lunixi.wallet.values.WalletCouponRedemptionChannel`, COUPON only,
        fixed at creation), ``partnerName`` (at most 80, required with PARTNER).
        ``calculatorType``: :class:`~lunixi.wallet.values.WalletCampaignCalculatorType`."""
        body = merge_request(request, fields)
        return data_of(self._call("createCampaign", None, body))

    def get(self, campaign_id: str) -> Any:
        """One campaign with its versions."""
        params = {"campaignId": campaign_id}
        return data_of(self._call("getCampaign", params))

    def copy(
        self, campaign_id: str, request: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """Copies a campaign as a new DRAFT. Optional: ``name``, ``startsAt``, ``endsAt``."""
        params = {"campaignId": campaign_id}
        body = merge_request(request, fields)
        return data_of(self._call("copyCampaign", params, body))

    def create_version(
        self, campaign_id: str, request: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """Adds a DRAFT version to a campaign. Optional: ``ruleSet``, ``calculatorType``,
        ``calculatorParams``, ``rewardConfig``, ``rewardSpendScope`` (not carried over
        from the previous version), ``applyMode``."""
        params = {"campaignId": campaign_id}
        body = merge_request(request, fields)
        return data_of(self._call("createCampaignVersion", params, body))

    def update_version(
        self, version_id: str, request: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """Changes a DRAFT version. Optional: ``ruleSet``, ``calculatorType``,
        ``calculatorParams``, ``rewardConfig``, ``rewardSpendScope`` (left out: the
        draft's scope stays; ``{}``: removed), ``applyMode``."""
        params = {"versionId": version_id}
        body = merge_request(request, fields)
        return data_of(self._call("updateCampaignVersion", params, body))

    def submit_version(self, version_id: str) -> Any:
        """Submits a DRAFT version for approval (a different person approves it in the panel)."""
        params = {"versionId": version_id}
        return data_of(self._call("submitCampaignVersion", params))

    def set_status(
        self, campaign_id: str, request: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """Pauses or ends a campaign (targetStatus PAUSED or ENDED). Fields: ``targetStatus``."""
        params = {"campaignId": campaign_id}
        body = merge_request(request, fields)
        return data_of(self._call("setCampaignStatus", params, body))

    def resume(self, campaign_id: str) -> Any:
        """Resumes a paused campaign on its approved version (PAUSED to ACTIVE); not a new
        go-live, which stays four-eyes. Refused when the end date has passed (409
        ``WALLET_CAMPAIGN_ENDS_AT_PASSED``) or the budget is used up (409
        ``WALLET_CAMPAIGN_BUDGET_EXHAUSTED``)."""
        params = {"campaignId": campaign_id}
        return data_of(self._call("resumeCampaign", params))

    def update_display(
        self, campaign_id: str, request: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """Replaces what the customer sees (displayMetadata). Fields: ``displayMetadata``.

        Besides the texts: ``i18n.<lang>.terms[]`` (at most 20 x 200), ``banner``
        (``{enabled, order, imageUrl?}``), ``actions`` (``[{type, label?, url?}]``),
        ``locations`` (``[{name, address?}]``); 16 KB in all.
        """
        params = {"campaignId": campaign_id}
        body = merge_request(request, fields)
        return data_of(self._call("updateCampaignDisplay", params, body))

    def update_engagement_settings(
        self, campaign_id: str, request: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """Changes the reward type, reward options and variants. Optional: ``rewardType``,
        ``rewardOptions``, ``variants``."""
        params = {"campaignId": campaign_id}
        body = merge_request(request, fields)
        return data_of(self._call("updateCampaignEngagementSettings", params, body))

    def update_coupon_payment_settings(
        self, campaign_id: str, request: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """Turns payment-time use of a coupon campaign's coupons on or off, also on a live
        campaign. Fields: ``usableAtPayment`` (bool); optional ``minPaymentAmountMinor``
        (positive integer string, only when on; omitted = no minimum). Turning it on needs a
        cash reward and a named payer account. Returns ``campaign`` and ``couponPayment``."""
        params = {"campaignId": campaign_id}
        body = merge_request(request, fields)
        return data_of(self._call("updateCampaignCouponPaymentSettings", params, body))

    def request_sponsor_activation(self, version_id: str) -> Any:
        """Asks the funding business to approve a business-funded campaign with a one-time code
        (answer: masked target)."""
        params = {"versionId": version_id}
        return data_of(self._call("requestSponsorActivation", params))

    def resend_sponsor_code(self, request_id: str) -> Any:
        """Resends the business approval code."""
        params = {"requestId": request_id}
        return data_of(self._call("resendSponsorCode", params))

    def confirm_sponsor_code(
        self, request_id: str, request: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """Confirms with the code the business received; the budget is held and the campaign goes
        live. Fields: ``code``."""
        params = {"requestId": request_id}
        body = merge_request(request, fields)
        return data_of(self._call("confirmSponsorCode", params, body))

    def cancel_sponsor_request(self, request_id: str) -> Any:
        """Cancels a pending business approval."""
        params = {"requestId": request_id}
        return data_of(self._call("cancelSponsorRequest", params))

    def get_sponsor_budget(self, campaign_id: str) -> Any:
        """The budget held from the business wallet and its usage."""
        params = {"campaignId": campaign_id}
        return data_of(self._call("getSponsorBudget", params))

    def increase_sponsor_budget(
        self, campaign_id: str, request: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """Raises the business-funded budget to newTotalBudgetMinor. Fields:
        ``newTotalBudgetMinor``."""
        params = {"campaignId": campaign_id}
        body = merge_request(request, fields)
        return data_of(self._call("increaseSponsorBudget", params, body))

    def decrease_sponsor_budget(
        self, campaign_id: str, request: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """Lowers the business-funded budget to newTotalBudgetMinor. Fields:
        ``newTotalBudgetMinor``."""
        params = {"campaignId": campaign_id}
        body = merge_request(request, fields)
        return data_of(self._call("decreaseSponsorBudget", params, body))

    def get_engagement_report(self, campaign_id: str, **filters: Any) -> Any:
        """Engagement report of a campaign. Filters: ``from``, ``to``."""
        params = {"campaignId": campaign_id, "query": filters}
        return data_of(self._call("getCampaignEngagementReport", params))

    def request_budget_change(
        self, campaign_id: str, request: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """Requests a new total budget for a live campaign you fund yourself (not
        business-funded); another authorised person approves it in the panel. Fields:
        ``newBudgetMinor`` (positive integer string, not below spent + reserved), ``reason``
        (3-400 characters). Returns ``change``."""
        params = {"campaignId": campaign_id}
        body = merge_request(request, fields)
        return data_of(self._call("requestCampaignBudgetChange", params, body))

    def list_budget_changes(self, campaign_id: str, **filters: Any) -> Any:
        """Budget change requests of a campaign and their decisions, newest first, as
        ``changes``. Filters: ``status`` (``PENDING``, ``APPLIED``, ``REJECTED``,
        ``CANCELLED``), ``limit`` (1-100, default 20)."""
        params = {"campaignId": campaign_id, "query": filters}
        return data_of(self._call("listCampaignBudgetChanges", params))

    def get_announcement(self, campaign_id: str) -> Any:
        """The campaign announcement as ``announcement`` (``None`` without one) and
        ``editable``."""
        params = {"campaignId": campaign_id}
        return data_of(self._call("getCampaignAnnouncement", params))

    def set_announcement(
        self, campaign_id: str, request: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """Saves the announcement sent once when the campaign first goes live (only before
        that). Fields: ``channels`` (1-3 of ``IN_APP``, ``EMAIL``, ``SMS``), ``audience``
        (``CAMPAIGN_ELIGIBLE`` or ``SEGMENT``), ``segmentId`` (required with ``SEGMENT``),
        ``title`` (1-160, one line), ``body`` (1-4000; at most 320 with ``SMS``), optional
        ``sendAt`` (ISO 8601 with a time zone; sent at the later of first go-live and
        ``sendAt``)."""
        params = {"campaignId": campaign_id}
        body = merge_request(request, fields)
        return data_of(self._call("setCampaignAnnouncement", params, body))

    def remove_announcement(self, campaign_id: str) -> Any:
        """Removes the announcement (only before the campaign first goes live)."""
        params = {"campaignId": campaign_id}
        return data_of(self._call("removeCampaignAnnouncement", params))

    def preview_announcement(
        self, campaign_id: str, request: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """How many consenting customers the announcement would reach now: ``recipients``,
        ``byChannel``, ``scanned``, ``capped``. Same fields as :meth:`set_announcement`; saves
        nothing."""
        params = {"campaignId": campaign_id}
        body = merge_request(request, fields)
        return data_of(self._call("previewCampaignAnnouncement", params, body))


class WalletCustomerSessions(_Section):
    """Merchant-vouched customer session (``/api/v1/wallet/customer-sessions``).

    The end user must have been created with ``customerContact`` (else 409
    ``WALLET_CUSTOMER_NOT_ENROLLED``). The code goes to that pinned contact
    over the channel the platform picks; your signature replaces the password
    on first activation, never the code. The key needs
    ``wallet:customer-session:create`` and ``wallet:enduser:read``; a missing
    one is always 403 ``auth.permission.forbidden`` (body ``required``,
    ``missing``).

    1. :meth:`start` sends the code and returns ``{challengeId,
       destinationMasked, deliveryChannel, expiresAt, codeLength,
       resendAvailableAt, passwordSetupRequired, otpPurpose}``. An ACTIVE
       customer sends ``password`` (the wallet password): signing in again, or
       an end user whose enrollment answered ``LINKED_EXISTING``.
    2. :meth:`complete` with the code (and ``newPassword`` when
       ``passwordSetupRequired``) returns the tokens. Store them with
       ``client.wallet().portal(customer_key, token_store).save_session(result)``.
    3. :meth:`refresh` rotates them; the portal does it for you, one at a time
       per customer (a reused refresh token revokes the session).
    4. :meth:`revoke` ends this installation's access (user deleted, wallet
       detached, credentials changed) — not on logout.

    ``end_user_ip`` is sent as ``X-Lunixi-End-User-Ip`` (a signal only). A 401
    of these routes is a verdict on the request (wrong password, binding), so
    it is never answered by re-sending. Every call is sent once, without the
    transport's automatic retry: a 502 ``AUTH_UPSTREAM_ERROR``
    (:class:`~lunixi.errors.WalletCustomerUpstreamError`) is a service error
    the SDK does not retry; repeat the same call yourself later (``start`` /
    ``resend`` with the same ``idempotency_key``).
    """

    def start(
        self,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        end_user_ip: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Sends the code to the pinned contact. The ``idempotency_key`` is required."""
        body = merge_request(request, fields)
        return data_of(
            self._session("startCustomerSession", None, body, idempotency_key, end_user_ip)
        )

    def resend(
        self,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        end_user_ip: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Sends the same challenge's code again (``resendAvailableAt`` tells when)."""
        body = merge_request(request, fields)
        return data_of(
            self._session("resendCustomerSession", None, body, idempotency_key, end_user_ip)
        )

    def complete(
        self,
        request: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        end_user_ip: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Consumes the code. Sent once, never retried: the code is consumed on the first answer.

        503 ``WALLET_CUSTOMER_SESSION_NOT_ISSUED``
        (:class:`~lunixi.errors.WalletCustomerSessionNotIssuedError`) = no
        session was opened; start again.
        """
        body = merge_request(request, fields)
        return data_of(
            self._session("completeCustomerSession", None, body, idempotency_key, end_user_ip)
        )

    def refresh(
        self,
        refresh_token: str,
        *,
        end_user_ip: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> Any:
        """Rotates the tokens; signed with the key that opened the session.

        Sent once: re-sending a refresh token the gateway already rotated
        revokes the session
        (:class:`~lunixi.errors.WalletCustomerRefreshReusedError`). Prefer the
        portal client, which serialises refreshes per customer. The route takes
        no ``Idempotency-Key`` (one given is refused before sending).
        """
        body = {"refreshToken": refresh_token}
        return data_of(
            self._session("refreshCustomerSession", None, body, idempotency_key, end_user_ip)
        )

    def revoke(
        self,
        request: Optional[Mapping[str, Any]] = None,
        *,
        end_user_ip: Optional[str] = None,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """``{revoked: True}`` for ``programId``, ``externalCustomerId``, ``clientInstanceId``, optional ``reason``.

        ``reason``: :class:`~lunixi.wallet.values.WalletCustomerSessionRevokeReason`
        (default ``WALLET_DETACHED``). Only this installation's device and its
        sessions are revoked; the wallet link stays. Idempotent: 503
        ``WALLET_CUSTOMER_REVOKE_INCOMPLETE``
        (:class:`~lunixi.errors.WalletCustomerRevokeIncompleteError`) = send the
        same call again. The target travels in the query (``DELETE``, no body);
        the route takes no ``Idempotency-Key`` (one given is refused).
        """
        query = merge_request(request, fields)
        params = {"query": query}
        return data_of(
            self._session("revokeCustomerSession", params, None, idempotency_key, end_user_ip)
        )

    def _session(
        self,
        route_name: str,
        params: Optional[Mapping[str, Any]],
        body: Optional[Mapping[str, Any]],
        idempotency_key: Optional[str],
        end_user_ip: Optional[str],
    ) -> Any:
        """A customer session route: sent once, no 401 re-authentication; typed session errors."""
        try:
            return self._call(
                route_name,
                params,
                body,
                idempotency_key,
                end_user_ip=end_user_ip,
                reauth=False,
                max_retries=0,
            )
        except ApiError as error:
            typed = to_customer_session_error(error)
            if typed is error:
                raise
            raise typed from error


# ── the caller ───────────────────────────────────────────────────────────────


def invoke(
    api: ApiClient,
    route_name: str,
    params: Optional[Mapping[str, Any]] = None,
    body: Optional[Mapping[str, Any]] = None,
    idempotency_key: Optional[str] = None,
    *,
    end_user_ip: Optional[str] = None,
    reauth: bool = True,
    max_retries: Optional[int] = None,
) -> Any:
    """Sends one route of :data:`WALLET_ROUTES`, signed, after checking the call against it.

    ``end_user_ip`` is sent as ``X-Lunixi-End-User-Ip``; ``reauth=False`` turns
    the 401 re-authentication off; ``max_retries=0`` sends the call once.
    """
    route = WALLET_ROUTES[route_name]
    params = params or {}
    path = fill_path(route["path"], params)
    query = pick_query(route_name, route, params["query"]) if "query" in params else {}
    has_body = route["method"] not in ("GET", "DELETE") and (
        "required" in route or "optional" in route
    )
    payload = check_body(route_name, route, body if body is not None else {}) if has_body else None
    key: Optional[str] = None
    if route["idempotencyKey"]:
        key = require_idempotency_key(route_name, idempotency_key)
    elif idempotency_key is not None:
        if not route.get("idempotencyKeyOptional"):
            raise ConfigurationError(f"{route_name} does not take an Idempotency-Key.")
        key = require_idempotency_key(route_name, idempotency_key)
    ip = require_end_user_ip(end_user_ip) if end_user_ip is not None else None
    if route.get("binary"):
        return api.request_binary(
            route["method"], path, query=query or None, step_up=True, accept=_IMAGE_ACCEPT
        )
    return api.request(
        route["method"],
        path,
        payload,
        query=query or None,
        step_up=True,
        idempotency_key=key,
        max_retries=max_retries,
        reauth=reauth,
        end_user_ip=ip,
    )


def check_body(route_name: str, route: Mapping[str, Any], body: Any) -> Dict[str, Any]:
    """The wire body: known fields only, required fields present, field rules, amounts as digit strings."""
    required = route.get("required", ())
    plain = check_fields(route_name, body, required, route.get("optional", ()))
    rules = route.get("rules")
    if rules:
        plain = apply_rules(route_name, rules, plain)
    for field in WALLET_AMOUNT_FIELDS:
        if field in plain:
            plain[field] = require_amount(f"{route_name}.{field}", plain[field])
    nested = WALLET_NESTED_FIELDS.get(route_name)
    if nested is not None:
        list_field = nested["field"]
        plain[list_field] = _rows(f"{route_name}.{list_field}", nested, plain.get(list_field))
    if "customerContact" in plain:
        plain["customerContact"] = check_customer_contact(route_name, plain)
    if route_name == "createEndUser":
        check_end_user_phone(route_name, plain)
    if "basketItems" in (*required, *route.get("optional", ())):
        plain = check_basket(route_name, plain)
    return plain


def _rows(label: str, spec: Mapping[str, Any], rows: Any) -> List[Dict[str, Any]]:
    if not isinstance(rows, (list, tuple)) or len(rows) == 0:
        raise ConfigurationError(f"{label} must be a non-empty list.")
    checked = []
    for index, row in enumerate(rows):
        plain = check_fields(f"{label}[{index}]", row, spec["required"], spec["optional"])
        if "amount" in plain:
            plain["amount"] = require_amount(f"{label}[{index}].amount", plain["amount"])
        checked.append(plain)
    return checked


def with_operation_id(operation_id: str, body: Dict[str, Any]) -> Dict[str, Any]:
    """The complete DTOs require ``operationId`` in the body as well; the path wins on the server."""
    given = body.get("operationId", body.get("operation_id"))
    if given is not None and given != operation_id:
        raise ConfigurationError("operationId in the body must match the operation completed.")
    out = {key: value for key, value in body.items() if key not in ("operationId", "operation_id")}
    out["operationId"] = operation_id
    return out


def to_page(response: Any) -> Page:
    """Wallet lists answer ``{items, nextCursor}`` (operations: ``{operations, nextCursor}``,
    with ``items`` and ``pageInfo`` added by the gateway)."""
    payload = data_of(response)
    payload = payload if payload is not None else {}
    page_info = page_info_of(response) if isinstance(response, Mapping) else {}
    if isinstance(payload, list):
        items: Any = payload
        next_cursor = page_info.get("nextCursor")
    else:
        items = _first_list(payload) if isinstance(payload, Mapping) else []
        next_cursor = (
            payload.get("nextCursor") if isinstance(payload, Mapping) else None
        ) or page_info.get("nextCursor")
    has_more = page_info.get("hasMore")
    return cursor_page(
        response, items, next_cursor, has_more if isinstance(has_more, bool) else None
    )


def _first_list(payload: Mapping[str, Any]) -> Any:
    if isinstance(payload.get("items"), list):
        return payload["items"]
    for value in payload.values():
        if isinstance(value, list):
            return value
    return []
