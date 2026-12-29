"""Wallet — the merchant (server-to-server) API surface, ``/api/v1/wallet/*``.

:data:`WALLET_ROUTES` is the single description of every route the client
calls: the HTTP method, the path template, whether the gateway requires an
``Idempotency-Key``, and the body / query fields the gateway DTO accepts. It is
the same table as the Node SDK's ``WALLET_ROUTES`` and the shared catalog
(``contracts/products/wallet.json``); the parity test compares them field by
field. The client checks every call against it before sending (the gateway
runs with ``forbidNonWhitelisted``, so an unknown body key is a 400).
"""

from __future__ import annotations

import re
from types import MappingProxyType
from typing import Any, Mapping, Optional

from .._routes import freeze_routes
from ..errors import API_ERROR_REASON_FEE_REQUOTE_REQUIRED

__all__ = [
    "WalletAccountType",
    "WalletEndUserStatus",
    "WalletKycLevel",
    "WalletOtpChannel",
    "WalletQrType",
    "WalletQrImageFormat",
    "WalletBulkTargetType",
    "WalletCorporateAccountStatus",
    "WalletFeeOperationType",
    "WalletOperationType",
    "WalletFeeResultKind",
    "WalletFeeReason",
    "WalletFeeRail",
    "WalletFeeRecipientType",
    "WalletFeeSpendRegion",
    "WalletFeeCardEntryMode",
    "WalletFeeClamp",
    "WalletFeeAllowanceUnit",
    "WalletFeeAllowancePeriod",
    "WalletInitiationChannel",
    "WalletFeeErrorCode",
    "is_wallet_fee_requote_required",
    "WalletCardFeeStatus",
    "WALLET_BULK_INSUFFICIENT_FUNDS_DETAIL_FIELDS",
    "WALLET_FEE_REFUND_PURPOSE_PREFIX",
    "wallet_fee_refund_movement",
    "WalletCustomerSessionRevokeReason",
    "WalletCustomerSessionDeliveryChannel",
    "WalletCustomerSessionOtpPurpose",
    "WalletCustomerEnrollmentStatus",
    "WalletCustomerIdentityStatus",
    "WalletCustomerAttachStatus",
    "WalletCustomerSessionErrorCode",
    "WALLET_CUSTOMER_PASSWORD_POLICY_CODES",
    "WALLET_ROUTES",
    "WALLET_AMOUNT_FIELDS",
    "WALLET_NESTED_FIELDS",
    "WALLET_IDEMPOTENCY_KEY_MAX",
    "WALLET_QR_SCALE_MIN",
    "WALLET_QR_SCALE_MAX",
    "AMOUNT_PATTERN",
    "UUID_PATTERN",
    "WALLET_CLIENT_INSTANCE_ID_PATTERN",
    "WALLET_CLIENT_LABEL_PATTERN",
    "WALLET_LOCALE_PATTERN",
    "WALLET_SESSION_CODE_PATTERN",
    "WALLET_CUSTOMER_CONTACT_FIELDS",
    "WALLET_CUSTOMER_CONTACT_EMAIL_MAX",
    "WalletBasketUnit",
    "WalletBasketErrorCode",
    "WALLET_BASKET_ITEM_FIELDS",
    "WALLET_BASKET_AMOUNT_FIELDS",
    "WALLET_BASKET_MAX_ITEMS",
    "WALLET_ORDER_DESCRIPTION_MAX",
    "WALLET_BASKET_QUANTITY_PATTERN",
    "WALLET_BASKET_VAT_RATE_PATTERN",
    "WALLET_BASKET_DETAIL_FIELDS",
    "WalletCampaignCalculatorType",
    "WalletCampaignApplyMode",
    "WalletCouponRedemptionChannel",
    "WalletPartnerCouponStatus",
    "WalletFundingCardSetupStatus",
    "WalletFundingCardFailureReason",
    "WalletTopupFormMethod",
    "WalletPriceQuoteErrorCode",
]


class WalletAccountType:
    PERSONAL = "PERSONAL"
    BUSINESS = "BUSINESS"
    ALL = (PERSONAL, BUSINESS)


class WalletEndUserStatus:
    ACTIVE = "ACTIVE"
    FROZEN = "FROZEN"
    CLOSED = "CLOSED"
    ALL = (ACTIVE, FROZEN, CLOSED)


class WalletKycLevel:
    NONE = "NONE"
    LOW = "LOW"
    SUBSTANTIAL = "SUBSTANTIAL"
    HIGH = "HIGH"
    ALL = (NONE, LOW, SUBSTANTIAL, HIGH)


class WalletOtpChannel:
    EMAIL = "EMAIL"
    SMS = "SMS"
    PUSH = "PUSH"
    ALL = (EMAIL, SMS, PUSH)


class WalletQrType:
    P2P_STATIC = "P2P_STATIC"
    P2P_DYNAMIC = "P2P_DYNAMIC"
    MERCHANT_STATIC = "MERCHANT_STATIC"
    MERCHANT_DYNAMIC = "MERCHANT_DYNAMIC"
    ALL = (P2P_STATIC, P2P_DYNAMIC, MERCHANT_STATIC, MERCHANT_DYNAMIC)


class WalletQrImageFormat:
    SVG = "svg"
    PNG = "png"
    ALL = (SVG, PNG)


class WalletBulkTargetType:
    WALLET = "WALLET"
    IBAN = "IBAN"
    ALL = (WALLET, IBAN)


class WalletCorporateAccountStatus:
    ACTIVE = "ACTIVE"
    ARCHIVED = "ARCHIVED"
    ALL = (ACTIVE, ARCHIVED)


class WalletFeeOperationType:
    """Movements a fee can be defined for: ``operationType`` of ``fees.quote``.

    Card spending (``CARD_AUTH``) is charged on the authorisation."""

    W2W_TRANSFER = "W2W_TRANSFER"
    W2IBAN_WITHDRAW = "W2IBAN_WITHDRAW"
    WITHDRAW_BANK = "WITHDRAW_BANK"
    TOPUP_CARD = "TOPUP_CARD"
    TOPUP_AGENT = "TOPUP_AGENT"
    PAYMENT_BUY = "PAYMENT_BUY"
    BILL_PAY = "BILL_PAY"
    CASHOUT_ATM = "CASHOUT_ATM"
    CASHOUT_QR = "CASHOUT_QR"
    TOPUP_TRANSFER = "TOPUP_TRANSFER"
    BULK_PAYOUT_WALLET = "BULK_PAYOUT_WALLET"
    BULK_PAYOUT_IBAN = "BULK_PAYOUT_IBAN"
    CRYPTO_SWAP = "CRYPTO_SWAP"
    CRYPTO_TRANSFER = "CRYPTO_TRANSFER"
    CARD_AUTH = "CARD_AUTH"
    ALL = (
        W2W_TRANSFER,
        W2IBAN_WITHDRAW,
        WITHDRAW_BANK,
        TOPUP_CARD,
        TOPUP_AGENT,
        PAYMENT_BUY,
        BILL_PAY,
        CASHOUT_ATM,
        CASHOUT_QR,
        TOPUP_TRANSFER,
        BULK_PAYOUT_WALLET,
        BULK_PAYOUT_IBAN,
        CRYPTO_SWAP,
        CRYPTO_TRANSFER,
        CARD_AUTH,
    )


class WalletOperationType:
    """``operationType`` of an operation (``operations.get`` / ``operations.list``)."""

    W2W_TRANSFER = "W2W_TRANSFER"
    W2IBAN_WITHDRAW = "W2IBAN_WITHDRAW"
    WITHDRAW_BANK = "WITHDRAW_BANK"
    TOPUP_CARD = "TOPUP_CARD"
    TOPUP_TRANSFER = "TOPUP_TRANSFER"
    TOPUP_AGENT = "TOPUP_AGENT"
    TOPUP_REFUND = "TOPUP_REFUND"
    PAYMENT_BUY = "PAYMENT_BUY"
    REFUND_CREDIT = "REFUND_CREDIT"
    CASHOUT_ATM = "CASHOUT_ATM"
    CASHOUT_QR = "CASHOUT_QR"
    BILL_PAY = "BILL_PAY"
    CRYPTO_SWAP = "CRYPTO_SWAP"
    CARD_AUTH = "CARD_AUTH"
    FEE_GOODWILL_CREDIT = "FEE_GOODWILL_CREDIT"
    ALL = (
        W2W_TRANSFER,
        W2IBAN_WITHDRAW,
        WITHDRAW_BANK,
        TOPUP_CARD,
        TOPUP_TRANSFER,
        TOPUP_AGENT,
        TOPUP_REFUND,
        PAYMENT_BUY,
        REFUND_CREDIT,
        CASHOUT_ATM,
        CASHOUT_QR,
        BILL_PAY,
        CRYPTO_SWAP,
        CARD_AUTH,
        FEE_GOODWILL_CREDIT,
    )


class WalletFeeResultKind:
    """``resultKind`` of a fee quote and ``feeResultKind`` of an operation."""

    NO_TARIFF = "NO_TARIFF"
    TARIFF = "TARIFF"
    OWN_FEE = "OWN_FEE"
    DISCOUNT = "DISCOUNT"
    FREE = "FREE"
    ALLOWANCE = "ALLOWANCE"
    ALL = (
        NO_TARIFF,
        TARIFF,
        OWN_FEE,
        DISCOUNT,
        FREE,
        ALLOWANCE,
    )


class WalletFeeReason:
    """``feeReason`` the customer portal returns (no internal rule key)."""

    NO_FEE = "NO_FEE"
    TARIFF = "TARIFF"
    OWN_FEE = "OWN_FEE"
    DISCOUNT = "DISCOUNT"
    FREE = "FREE"
    ALLOWANCE = "ALLOWANCE"
    ALL = (
        NO_FEE,
        TARIFF,
        OWN_FEE,
        DISCOUNT,
        FREE,
        ALLOWANCE,
    )


class WalletFeeRail:
    """``rail`` of a fee quote (IBAN transfer / bank withdrawal)."""

    FAST = "FAST"
    EFT = "EFT"
    HAVALE = "HAVALE"
    ALL = (
        FAST,
        EFT,
        HAVALE,
    )


class WalletFeeRecipientType:
    """``recipientType`` of a fee quote (wallet-to-wallet transfer)."""

    PERSONAL = "PERSONAL"
    BUSINESS = "BUSINESS"
    ALL = (
        PERSONAL,
        BUSINESS,
    )


class WalletFeeSpendRegion:
    """``spendRegion`` of a card spending (``CARD_AUTH``) fee quote."""

    DOMESTIC = "DOMESTIC"
    INTERNATIONAL = "INTERNATIONAL"
    ALL = (
        DOMESTIC,
        INTERNATIONAL,
    )


class WalletFeeCardEntryMode:
    """``cardEntryMode`` of a card spending (``CARD_AUTH``) fee quote: how the card was used."""

    CONTACTLESS = "CONTACTLESS"
    CHIP = "CHIP"
    ECOMMERCE = "ECOMMERCE"
    OTHER = "OTHER"
    ALL = (
        CONTACTLESS,
        CHIP,
        ECOMMERCE,
        OTHER,
    )


class WalletFeeClamp:
    """``clamp`` of a fee quote: raised to the minimum or cut to the maximum."""

    MIN = "MIN"
    MAX = "MAX"
    ALL = (
        MIN,
        MAX,
    )


class WalletFeeAllowanceUnit:
    """Unit of a free allowance: movements or a minor-unit amount."""

    COUNT = "COUNT"
    AMOUNT = "AMOUNT"
    ALL = (
        COUNT,
        AMOUNT,
    )


class WalletFeeAllowancePeriod:
    """Period of a free allowance."""

    DAY = "DAY"
    WEEK = "WEEK"
    MONTH = "MONTH"
    YEAR = "YEAR"
    LIFETIME = "LIFETIME"
    ALL = (
        DAY,
        WEEK,
        MONTH,
        YEAR,
        LIFETIME,
    )


class WalletInitiationChannel:
    """``initiationChannel`` of an operation: where it was started (set by the gateway)."""

    APP = "APP"
    API = "API"
    PANEL = "PANEL"
    QR_MERCHANT = "QR_MERCHANT"
    QR_P2P = "QR_P2P"
    TERMINAL = "TERMINAL"
    CPM = "CPM"
    INVOICE = "INVOICE"
    AGENT = "AGENT"
    ATM = "ATM"
    CARD_NETWORK = "CARD_NETWORK"
    BANK_INBOUND = "BANK_INBOUND"
    BULK = "BULK"
    SYSTEM = "SYSTEM"
    ALL = (
        APP,
        API,
        PANEL,
        QR_MERCHANT,
        QR_P2P,
        TERMINAL,
        CPM,
        INVOICE,
        AGENT,
        ATM,
        CARD_NETWORK,
        BANK_INBOUND,
        BULK,
        SYSTEM,
    )


class WalletCardFeeStatus:
    """``feeStatus`` of a card spend (portal card movements).

    ``NONE`` no fee; ``RESERVED`` the authorisation is open, the reserved fee
    is shown; ``CHARGED`` the spend cleared, the fee taken is shown;
    ``RETURNED`` declined, reversed or expired — the reserved fee is shown and
    ``totalCharge`` is ``"0"``.
    """

    NONE = "NONE"
    RESERVED = "RESERVED"
    CHARGED = "CHARGED"
    RETURNED = "RETURNED"
    ALL = (NONE, RESERVED, CHARGED, RETURNED)


class WalletBasketUnit:
    """``unit`` of a basket item (how ``quantity`` is counted); the gateway default is ``PIECE``."""

    PIECE = "PIECE"
    KG = "KG"
    G = "G"
    L = "L"
    ML = "ML"
    M = "M"
    HOUR = "HOUR"
    DAY = "DAY"
    MONTH = "MONTH"
    SERVICE = "SERVICE"
    ALL = (PIECE, KG, G, L, ML, M, HOUR, DAY, MONTH, SERVICE)


class WalletBasketErrorCode:
    """400 basket errors of the wallet payment, collect and QR routes; nothing is booked."""

    #: ``basketItems`` is missing (payment request, collect, merchant dynamic QR).
    REQUIRED = "WALLET_BASKET_REQUIRED"
    #: An item or ``orderDescription`` is not valid, or a basket was sent where none is taken.
    INVALID = "WALLET_BASKET_INVALID"
    #: The item prices do not add up to ``amount``.
    TOTAL_MISMATCH = "WALLET_BASKET_TOTAL_MISMATCH"
    #: More than 200 items, or the basket is larger than 128 KB.
    TOO_LARGE = "WALLET_BASKET_TOO_LARGE"


class WalletCampaignCalculatorType:
    """``calculatorType`` of a campaign.

    The basket calculators: ``nth_item_discount`` ``{nth 2..100, bps 1..10000,
    repeat?, pick? CHEAPEST|MOST_EXPENSIVE, capMinor?}``, ``fixed_price``
    ``{priceMinor, quantity 1..100, repeat?, capMinor?}``, ``bundle`` ``{trigger,
    reward, rewardPriceMinor, maxPerBasket 1..100, capMinor?}`` (CASHBACK only).
    """

    FIXED_AMOUNT = "fixed_amount"
    PERCENTAGE = "percentage"
    TIERED = "tiered"
    MULTIPLIER = "multiplier"
    FEE_BASED = "fee_based"
    PROGRESSIVE = "progressive"
    NTH_ITEM_DISCOUNT = "nth_item_discount"
    FIXED_PRICE = "fixed_price"
    BUNDLE = "bundle"
    ALL = (
        FIXED_AMOUNT,
        PERCENTAGE,
        TIERED,
        MULTIPLIER,
        FEE_BASED,
        PROGRESSIVE,
        NTH_ITEM_DISCOUNT,
        FIXED_PRICE,
        BUNDLE,
    )


class WalletCampaignApplyMode:
    """``applyMode`` of a campaign: ``CASHBACK`` (default, after the payment) or
    ``INSTANT`` (at the till before the payment; ``payments.price_basket`` gives the
    ``priceQuoteId``; cash CASHBACK campaigns with an amount / basket calculator and
    wallet payments only)."""

    CASHBACK = "CASHBACK"
    INSTANT = "INSTANT"
    ALL = (CASHBACK, INSTANT)


class WalletCouponRedemptionChannel:
    """``redemptionChannel`` of a COUPON campaign, fixed at creation: ``WALLET``
    (default) or ``PARTNER`` (``partnerName``, at most 80, required; the partner
    redeems with its own key)."""

    WALLET = "WALLET"
    PARTNER = "PARTNER"
    ALL = (WALLET, PARTNER)


class WalletPartnerCouponStatus:
    """``coupon.status`` of the partner coupon verify / redeem answers."""

    VALID = "VALID"
    REDEEMED = "REDEEMED"
    EXPIRED = "EXPIRED"
    INACTIVE = "INACTIVE"
    NOT_CLAIMED = "NOT_CLAIMED"
    ALL = (VALID, REDEEMED, EXPIRED, INACTIVE, NOT_CLAIMED)


class WalletFundingCardSetupStatus:
    """``status`` of a funding card setup."""

    PENDING = "PENDING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    ALL = (PENDING, COMPLETED, FAILED)


class WalletFundingCardFailureReason:
    """``failureReason`` of a FAILED funding card setup (``reason`` of
    ``wallet.funding_card.failed``)."""

    CARD_VERIFICATION_FAILED = "CARD_VERIFICATION_FAILED"
    EXPIRED = "EXPIRED"
    CARD_NOT_SAVED = "CARD_NOT_SAVED"
    CARD_STORAGE_DISABLED = "CARD_STORAGE_DISABLED"
    ALL = (CARD_VERIFICATION_FAILED, EXPIRED, CARD_NOT_SAVED, CARD_STORAGE_DISABLED)


class WalletTopupFormMethod:
    """``paymentMethods`` of a card top-up (at most 16): narrows the program's
    top-up form setting only; a method the program does not offer is a 400."""

    CARD = "CARD"
    BANK_TRANSFER = "BANK_TRANSFER"
    OPEN_BANKING = "OPEN_BANKING"
    SHOPPING_LOAN = "SHOPPING_LOAN"
    ALL = (CARD, BANK_TRANSFER, OPEN_BANKING, SHOPPING_LOAN)


class WalletPriceQuoteErrorCode:
    """Errors of a payment sent with ``priceQuoteId``: the quote must be paid by the
    same customer, terminal, basket and amount, within 2 minutes, once. Price the
    basket again on any of them."""

    #: 422: the quote is not readable or not for this payment.
    INVALID = "WALLET_PRICE_QUOTE_INVALID"
    #: 410: the quote is older than 2 minutes.
    EXPIRED = "WALLET_PRICE_QUOTE_EXPIRED"
    #: 409: the quote was already used by another payment.
    USED = "WALLET_PRICE_QUOTE_USED"
    #: 409: the customer, terminal, basket or amount differs from the priced one.
    MISMATCH = "WALLET_PRICE_QUOTE_MISMATCH"
    #: 404: no such quote.
    NOT_FOUND = "WALLET_PRICE_QUOTE_NOT_FOUND"


class WalletLoanTopupErrorCode:
    """Error codes of the shopping-loan top-up steps (``loan/verification``,
    ``loan/verification/resend``, ``loan/offers``, ``loan/start``)."""

    #: 422: wrong one-time code; ``details.attemptsRemaining``.
    CODE_INVALID = "WALLET_LOAN_CODE_INVALID"
    #: 429: too many wrong codes; start a new verification.
    OTP_MAX_ATTEMPTS = "WALLET_OTP_MAX_ATTEMPTS"
    #: 410: the code expired.
    OTP_EXPIRED = "WALLET_OTP_EXPIRED"
    #: 404: no verification for this top-up.
    OTP_NOT_FOUND = "WALLET_OTP_NOT_FOUND"
    #: 429: a new code is not available yet; ``details.retryAfterSeconds``.
    OTP_COOLDOWN = "WALLET_OTP_COOLDOWN"
    #: 429: the most codes for this top-up were sent.
    OTP_RESEND_LIMIT = "WALLET_OTP_RESEND_LIMIT"
    #: 422: the applicant's details were refused; ``details.field``.
    APPLICANT_INVALID = "WALLET_LOAN_APPLICANT_INVALID"
    #: 422: no loan offer for this customer.
    NOT_ELIGIBLE = "WALLET_LOAN_NOT_ELIGIBLE"
    #: 409: the top-up is not at this step.
    OPERATION_STATE_INVALID = "WALLET_OPERATION_STATE_INVALID"
    #: 503: the payment side is unavailable; retry later.
    PAYMENT_UNAVAILABLE = "WALLET_PAYMENT_UNAVAILABLE"
    ALL = (
        CODE_INVALID,
        OTP_MAX_ATTEMPTS,
        OTP_EXPIRED,
        OTP_NOT_FOUND,
        OTP_COOLDOWN,
        OTP_RESEND_LIMIT,
        APPLICANT_INVALID,
        NOT_ELIGIBLE,
        OPERATION_STATE_INVALID,
        PAYMENT_UNAVAILABLE,
    )


#: Fields of a basket item: the card basket item plus the optional wallet fields.
#: ``price`` is the line total in minor units; the prices add up to ``amount``.
WALLET_BASKET_ITEM_FIELDS: Mapping[str, Any] = MappingProxyType(
    {
        "required": ("id", "name", "price", "category1", "itemType"),
        "optional": (
            "category2",
            "productCategory",
            "quantity",
            "unit",
            "unitPrice",
            "discountAmount",
            "vatRate",
            "vatAmount",
            "sku",
            "barcode",
            "description",
            "imageUrl",
            "productUrl",
        ),
    }
)
#: Basket item fields that carry a minor-unit amount string (``"0"`` allowed).
WALLET_BASKET_AMOUNT_FIELDS = ("price", "unitPrice", "discountAmount", "vatAmount")
WALLET_BASKET_MAX_ITEMS = 200
WALLET_ORDER_DESCRIPTION_MAX = 140
#: ``quantity``: a decimal string with at most 3 fraction digits, greater than 0.
WALLET_BASKET_QUANTITY_PATTERN = r"^(0|[1-9][0-9]{0,6})(\.[0-9]{1,3})?$"
#: ``vatRate``: a percentage string between 0 and 100, at most 2 fraction digits.
WALLET_BASKET_VAT_RATE_PATTERN = r"^(0|[1-9][0-9]?|100)(\.[0-9]{1,2})?$"
#: Basket fields of a payment / operation detail (``operation``); all ``None`` without a basket.
WALLET_BASKET_DETAIL_FIELDS = (
    "basketItems",
    "orderDescription",
    "basketItemCount",
    "basketDigest",
)


#: ``ApiError.details`` keys of 422 ``WALLET_BULK_INSUFFICIENT_FUNDS``:
#: minor-unit amounts in the batch currency.
WALLET_BULK_INSUFFICIENT_FUNDS_DETAIL_FIELDS = (
    "requiredMinor",
    "availableMinor",
    "shortfallMinor",
    "amountMinor",
    "feeTotalMinor",
    "taxTotalMinor",
    "currency",
)

#: ``paymentPurpose`` prefix of a fee refund credit (``FEE_GOODWILL_CREDIT``).
WALLET_FEE_REFUND_PURPOSE_PREFIX = "FEE_REFUND:"
_FEE_REFUND_MOVEMENT = re.compile(r"^[A-Z0-9_]{1,48}$")


def wallet_fee_refund_movement(payment_purpose: Optional[str]) -> Optional[str]:
    """``FEE_REFUND:CASHOUT_ATM`` → ``CASHOUT_ATM``; ``None`` for any other purpose.

    The credit's ``destinationRef`` is the Lunixi id of the record the fee was
    taken on.
    """
    value = (payment_purpose or "").strip()
    if not value.startswith(WALLET_FEE_REFUND_PURPOSE_PREFIX):
        return None
    movement = value[len(WALLET_FEE_REFUND_PURPOSE_PREFIX) :]
    return movement if _FEE_REFUND_MOVEMENT.match(movement) else None


class WalletFeeErrorCode:
    """Fee related error codes of the wallet routes."""

    #: 400 — with a ``quote expired: … re-quote required`` message the fee
    #: changed since the quote.
    VALIDATION = "WALLET_VALIDATION"
    #: 400 — the ``feeQuoteToken`` sent back was altered or is not readable: quote again.
    QUOTE_INVALID = "WALLET_INTEGRITY_INVALID"
    #: 422 — a bulk payout with fees: the balance does not cover amounts + fees + taxes.
    BULK_INSUFFICIENT_FUNDS = "WALLET_BULK_INSUFFICIENT_FUNDS"
    #: 422 — a card top-up whose fee + tax is not less than the amount: nothing
    #: would reach the wallet. The card is not charged; ask for a higher amount
    #: (the fee quote flags it with ``amountTooLow``).
    TOPUP_AMOUNT_TOO_LOW = "WALLET_TOPUP_AMOUNT_TOO_LOW"
    #: The customer's free allowance was used up by another operation.
    ALLOWANCE_EXHAUSTED = "WALLET_FEE_ALLOWANCE_EXHAUSTED"


_FEE_REQUOTE_MESSAGE = re.compile(r"quote expired:.*re-quote required", re.IGNORECASE)


def is_wallet_fee_requote_required(code: Optional[str], message: Optional[str]) -> bool:
    """True when an ``initiate_*`` call was refused because the quoted fee is stale.

    The fee changed, the ``feeQuoteToken`` expired after 10 minutes, or it
    belongs to another request. Quote again, show the new fee and ask the
    customer to confirm again; do not retry silently.
    """
    if code == WalletFeeErrorCode.QUOTE_INVALID:
        return True
    if code != WalletFeeErrorCode.VALIDATION:
        return False
    return bool(_FEE_REQUOTE_MESSAGE.search(message or ""))


def is_wallet_fee_requote_error(error: Any) -> bool:
    """True when ``error`` is an ``initiate_*`` refusal because the quoted fee is stale.

    Use this on a caught :class:`lunixi.ApiError`: the client does not keep the
    gateway message, it records what it recognised in ``error.reason``.
    """
    return (
        getattr(error, "reason", None) == API_ERROR_REASON_FEE_REQUOTE_REQUIRED
        or getattr(error, "code", None) == WalletFeeErrorCode.QUOTE_INVALID
    )


class WalletCustomerSessionRevokeReason:
    """``reason`` of a customer session revoke (``customer_sessions.revoke``)."""

    USER_DELETED = "USER_DELETED"
    WALLET_DETACHED = "WALLET_DETACHED"
    CREDENTIALS_CHANGED = "CREDENTIALS_CHANGED"
    ALL = (USER_DELETED, WALLET_DETACHED, CREDENTIALS_CHANGED)


class WalletCustomerSessionDeliveryChannel:
    """Where the session code was sent (information only; the merchant does not choose it)."""

    EMAIL = "EMAIL"
    SMS = "SMS"
    ALL = (EMAIL, SMS)


class WalletCustomerSessionOtpPurpose:
    """``MERCHANT_LOGIN`` = first activation; ``LOGIN`` / ``DEVICE_VERIFY`` = an active customer signing in again."""

    MERCHANT_LOGIN = "MERCHANT_LOGIN"
    LOGIN = "LOGIN"
    DEVICE_VERIFY = "DEVICE_VERIFY"
    ALL = (MERCHANT_LOGIN, LOGIN, DEVICE_VERIFY)


class WalletCustomerEnrollmentStatus:
    """``enrollment.status`` of a create-end-user answer that carried ``customerContact``."""

    CREATED = "CREATED"
    ALREADY_ENROLLED = "ALREADY_ENROLLED"
    LINKED_EXISTING = "LINKED_EXISTING"
    ALL = (CREATED, ALREADY_ENROLLED, LINKED_EXISTING)


class WalletCustomerIdentityStatus:
    PENDING_ACTIVATION = "PENDING_ACTIVATION"
    ACTIVE = "ACTIVE"
    ALL = (PENDING_ACTIVATION, ACTIVE)


class WalletCustomerAttachStatus:
    ATTACHED = "ATTACHED"
    ALREADY_ATTACHED = "ALREADY_ATTACHED"
    ALL = (ATTACHED, ALREADY_ATTACHED)


class WalletCustomerSessionErrorCode:
    """Error codes of the customer session routes and of the portal calls made with its tokens.

    Only the codes the gateway really returns. A missing key permission is
    always 403 ``auth.permission.forbidden`` on these routes (body
    ``required``, ``missing``), never ``WALLET_INSUFFICIENT_SCOPE``.
    """

    PERMISSION_FORBIDDEN = "auth.permission.forbidden"
    RATE_LIMIT_EXCEEDED = "RATE_LIMIT_EXCEEDED"
    # Wallet side
    NOT_FOUND = "WALLET_NOT_FOUND"
    CONTACT_PINNED = "WALLET_CUSTOMER_CONTACT_PINNED"
    CONTACT_CONFLICT = "WALLET_CUSTOMER_CONTACT_CONFLICT"
    ENDUSER_ATTACH_MISMATCH = "WALLET_ENDUSER_ATTACH_MISMATCH"
    ATTACH_UNCONFIRMED = "WALLET_CUSTOMER_ATTACH_UNCONFIRMED"
    NOT_ENROLLED = "WALLET_CUSTOMER_NOT_ENROLLED"
    STATE_INVALID = "WALLET_STATE_INVALID"
    STORE_NAME_UNAVAILABLE = "WALLET_STORE_NAME_UNAVAILABLE"
    SESSION_NOT_ISSUED = "WALLET_CUSTOMER_SESSION_NOT_ISSUED"
    REVOKE_INCOMPLETE = "WALLET_CUSTOMER_REVOKE_INCOMPLETE"
    # Session tokens (refresh and portal)
    SESSION_BINDING_MISMATCH = "AUTH_SESSION_BINDING_MISMATCH"
    SESSION_BINDING_REQUIRED = "AUTH_SESSION_BINDING_REQUIRED"
    REFRESH_REUSED = "AUTH_REFRESH_REUSED"
    REFRESH_INVALID = "AUTH_REFRESH_INVALID"
    REFRESH_IN_PROGRESS = "AUTH_REFRESH_IN_PROGRESS"
    SESSION_EXPIRED = "AUTH_SESSION_EXPIRED"
    CUSTOMER_SESSION_INVALID = "AUTH_CUSTOMER_SESSION_INVALID"
    CUSTOMER_REAUTH_REQUIRED = "AUTH_CUSTOMER_REAUTH_REQUIRED"
    DEVICE_REVERIFY_REQUIRED = "AUTH_DEVICE_REVERIFY_REQUIRED"
    # Customer authentication (the B105 suppressions below: error codes, not secrets)
    MERCHANT_SESSION_INPUT_INVALID = "AUTH_MERCHANT_SESSION_INPUT_INVALID"
    MERCHANT_SESSION_UNAVAILABLE = "AUTH_MERCHANT_SESSION_UNAVAILABLE"
    MERCHANT_SESSION_RATE_LIMITED = "AUTH_MERCHANT_SESSION_RATE_LIMITED"
    MERCHANT_SESSION_PASSWORD_NOT_EXPECTED = "AUTH_MERCHANT_SESSION_PASSWORD_NOT_EXPECTED"  # nosec B105
    MERCHANT_REVOKE_REASON_INVALID = "AUTH_MERCHANT_REVOKE_REASON_INVALID"
    CUSTOMER_PHONE_INVALID = "AUTH_CUSTOMER_PHONE_INVALID"
    CUSTOMER_EMAIL_REQUIRED = "AUTH_CUSTOMER_EMAIL_REQUIRED"
    CUSTOMER_PASSWORD_REQUIRED = "AUTH_CUSTOMER_PASSWORD_REQUIRED"  # nosec B105
    CUSTOMER_PASSWORD_EXPIRED = "AUTH_CUSTOMER_PASSWORD_EXPIRED"  # nosec B105
    CUSTOMER_OTP_DESTINATION_NOT_VERIFIED = "AUTH_CUSTOMER_OTP_DESTINATION_NOT_VERIFIED"
    INVALID_CREDENTIALS = "AUTH_INVALID_CREDENTIALS"
    CREDENTIAL_BINDING_MISMATCH = "AUTH_CREDENTIAL_BINDING_MISMATCH"
    ACCOUNT_NOT_ACTIVE = "AUTH_ACCOUNT_NOT_ACTIVE"
    ACCOUNT_LOCKED = "AUTH_ACCOUNT_LOCKED"
    CONTACT_SYNC_PENDING = "AUTH_CONTACT_SYNC_PENDING"
    OTP_INVALID = "AUTH_OTP_INVALID"
    OTP_INVALID_INPUT = "AUTH_OTP_INVALID_INPUT"
    OTP_VERIFY_FAILED = "AUTH_OTP_VERIFY_FAILED"
    OTP_EXPIRED = "AUTH_OTP_EXPIRED"
    OTP_NOT_PENDING = "AUTH_OTP_NOT_PENDING"
    OTP_FRESH_START_REQUIRED = "AUTH_OTP_FRESH_START_REQUIRED"
    OTP_RESEND_THROTTLED = "AUTH_OTP_RESEND_THROTTLED"
    OTP_ACCOUNT_LOCKED = "AUTH_OTP_ACCOUNT_LOCKED"
    OTP_ACCOUNT_UNAVAILABLE = "AUTH_OTP_ACCOUNT_UNAVAILABLE"
    OTP_DEVICE_UNAVAILABLE = "AUTH_OTP_DEVICE_UNAVAILABLE"
    OTP_CHANNEL_UNAVAILABLE = "AUTH_OTP_CHANNEL_UNAVAILABLE"
    SERVICE_UNAVAILABLE = "AUTH_SERVICE_UNAVAILABLE"
    INTERNAL_ERROR = "AUTH_INTERNAL_ERROR"
    #: 502 on ``/api/v1/wallet/customer-sessions*`` only: the auth service
    #: answered with a code outside the contract (no detail is returned).
    UPSTREAM_ERROR = "AUTH_UPSTREAM_ERROR"
    # Phone verification (portal ``me/phone-verification/*``)
    CONTACT_CHANGE_IN_PROGRESS = "AUTH_CONTACT_CHANGE_IN_PROGRESS"
    CUSTOMER_IDENTITY_NOT_FOUND = "AUTH_CUSTOMER_IDENTITY_NOT_FOUND"
    PHONE_VERIFICATION_BINDING_INVALID = "AUTH_CUSTOMER_PHONE_VERIFICATION_BINDING_INVALID"
    PHONE_VERIFICATION_REJECTED = "AUTH_CUSTOMER_PHONE_VERIFICATION_REJECTED"
    PHONE_VERIFICATION_UNAVAILABLE = "AUTH_CUSTOMER_PHONE_VERIFICATION_UNAVAILABLE"


#: 422 password policy refusals of ``complete`` (``newPassword``). The code is
#: not consumed: ask for another password and complete again with the same code.
WALLET_CUSTOMER_PASSWORD_POLICY_CODES = (
    "AUTH_CUSTOMER_PASSWORD_TOO_SHORT",
    "AUTH_CUSTOMER_PASSWORD_TOO_LONG",
    "AUTH_CUSTOMER_PASSWORD_SEQUENTIAL",
    "AUTH_CUSTOMER_PASSWORD_REPEATED",
    "AUTH_CUSTOMER_PASSWORD_DATE_PATTERN",
    "AUTH_CUSTOMER_PASSWORD_CONTAINS_PHONE",
    "AUTH_CUSTOMER_PASSWORD_TOO_COMMON",
    "AUTH_CUSTOMER_PASSWORD_INVALID",
    "AUTH_CUSTOMER_PASSWORD_REUSED",
)


#: Minor units as a digit string: ``"12550"`` is 125.50 TRY. Never a float or a number.
AMOUNT_PATTERN = r"^\d{1,18}$"

#: The gateway trims the header and accepts 1–128 characters.
WALLET_IDEMPOTENCY_KEY_MAX = 128

#: ``scale`` of :meth:`~lunixi.wallet.client.WalletQr.image`.
WALLET_QR_SCALE_MIN = 1
WALLET_QR_SCALE_MAX = 20

#: The wire patterns below are the Node SDK's regular expression sources, as
#: the shared catalog carries them; the compiled forms are matched against the
#: whole value (``fullmatch``).
UUID_PATTERN = r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
#: The plugin installation id (one per installation, stable): the customer's
#: MERCHANT device is derived from it.
WALLET_CLIENT_INSTANCE_ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,127}$"
#: The device name the customer sees ("Mağaza: example.com"): 2-64 characters,
#: starts with a letter or digit, no ``< > { } "`` and no line break. It is not
#: a trust source; the shop name in the message comes from your registered
#: organization name. (Unicode classes: checked by :func:`client_label_ok`.)
WALLET_CLIENT_LABEL_PATTERN = r'^[\p{L}\p{N}][^<>{}"\r\n\u0000-\u001f\u007f]{1,63}$'
WALLET_LOCALE_PATTERN = r"^[a-z]{2,3}(-[A-Za-z]{2,4})?$"
WALLET_SESSION_CODE_PATTERN = r"^\d{4,10}$"
# Validation pattern, not a secret.
_REFRESH_TOKEN_PATTERN = r"^at_custr_[\s\S]*$"  # nosec B105

#: ``customerContact`` of ``createEndUser``: the code address, pinned for good.
WALLET_CUSTOMER_CONTACT_FIELDS = ("email",)
WALLET_CUSTOMER_CONTACT_EMAIL_MAX = 160

_LABEL_FORBIDDEN = set('<>{}"\r\n\x7f') | {chr(code) for code in range(0x20)}


def client_label_ok(value: str) -> bool:
    """:data:`WALLET_CLIENT_LABEL_PATTERN` with Unicode letter / number classes (``re`` has no ``\\p{…}``)."""
    import unicodedata

    if not 2 <= len(value) <= 64:
        return False
    if unicodedata.category(value[0])[0] not in ("L", "N"):
        return False
    return not any(char in _LABEL_FORBIDDEN for char in value[1:])


def _rx(source: str, flags: int = 0) -> "re.Pattern[str]":
    return re.compile(source, flags)


#: Per-field checks of the customer session routes, run before sending (the
#: gateway DTO rules). ``trim``: the gateway trims the value, so the SDK sends it
#: trimmed. Strings only; lengths are UTF-16 code units, as the gateway counts.
CUSTOMER_SESSION_RULES: Mapping[str, Mapping[str, Any]] = MappingProxyType(
    {
        "programId": MappingProxyType({"pattern": _rx(UUID_PATTERN, re.IGNORECASE)}),
        "externalCustomerId": MappingProxyType({"trim": True, "min": 1, "max": 128}),
        "clientInstanceId": MappingProxyType({"pattern": _rx(WALLET_CLIENT_INSTANCE_ID_PATTERN)}),
        "clientLabel": MappingProxyType({"trim": True, "pattern": client_label_ok}),
        "locale": MappingProxyType({"pattern": _rx(WALLET_LOCALE_PATTERN)}),
        "password": MappingProxyType({"min": 1, "max": 256}),
        "challengeId": MappingProxyType({"pattern": _rx(UUID_PATTERN, re.IGNORECASE)}),
        "code": MappingProxyType({"pattern": _rx(WALLET_SESSION_CODE_PATTERN)}),
        "newPassword": MappingProxyType({"min": 8, "max": 256}),
        "refreshToken": MappingProxyType({"pattern": _rx(_REFRESH_TOKEN_PATTERN), "max": 200}),
        "reason": MappingProxyType({"oneOf": WalletCustomerSessionRevokeReason.ALL}),
    }
)

_PAGE_QUERY = ["limit", "cursor"]
_MOVE_INITIATE = ["scheduleVersionId", "feeQuoteToken", "otpDestination", "otpChannel", "locale"]
_COMPLETE_REQUIRED = ["endUserId", "operationId", "integrityHash", "nonce"]
_COMPLETE_OPTIONAL = ["otpCode", "trustedActionToken"]
_W2W_REQUIRED = ["endUserId", "sourceWalletAccountId", "amount", "currency"]
_W2W_OPTIONAL = ["destinationWalletNo", "destinationPhone", "paymentPurpose"]
_IBAN_REQUIRED = [
    "endUserId",
    "sourceWalletAccountId",
    "beneficiaryName",
    "iban",
    "amount",
    "currency",
]
_IBAN_OPTIONAL = ["bankCode", "paymentPurpose"]

#: Every route the wallet client calls (Node ``WALLET_ROUTES``).
WALLET_ROUTES = freeze_routes(
    {
        "ping": {"method": "GET", "path": "/api/v1/wallet/ping", "idempotencyKey": False},
        # Programs
        "listMyPrograms": {
            "method": "GET",
            "path": "/api/v1/wallet/programs/me",
            "idempotencyKey": False,
        },
        "setCollectionAnchor": {
            "method": "PUT",
            "path": "/api/v1/wallet/programs/:programId/collection-anchor",
            "idempotencyKey": False,
            "optional": ["collectionEndUserId", "reason", "expectedVersion"],
        },
        # End users
        "createEndUser": {
            "method": "POST",
            "path": "/api/v1/wallet/end-users",
            "idempotencyKey": True,
            "required": ["programId", "accountType"],
            "optional": [
                # Required for PERSONAL; a BUSINESS end user without it needs
                # ``externalCustomerId`` (it cannot be found by phone).
                "phone",
                "externalCustomerId",
                "kycRef",
                "kycLevelCache",
                "displayName",
                "corporateAccountId",
                "defaultCurrency",
                # ``customerContact: {email}`` pins the code address of the
                # customer session (requires ``externalCustomerId`` and
                # ``accountType: PERSONAL``).
                "customerContact",
                # The referral code the customer signed up with, and your
                # device reference for referral abuse checks.
                "referralCode",
                "deviceRef",
            ],
        },
        "listEndUsers": {
            "method": "GET",
            "path": "/api/v1/wallet/end-users",
            "idempotencyKey": False,
            "query": [
                "programId",
                "accountType",
                "status",
                "corporateAccountId",
                "merchantCategoryState",
                *_PAGE_QUERY,
            ],
        },
        "getEndUserByExternalId": {
            "method": "GET",
            "path": "/api/v1/wallet/end-users/by-external/:externalCustomerId",
            "idempotencyKey": False,
            "query": ["programId"],
        },
        "getEndUser": {
            "method": "GET",
            "path": "/api/v1/wallet/end-users/:endUserId",
            "idempotencyKey": False,
        },
        "freezeEndUser": {
            "method": "POST",
            "path": "/api/v1/wallet/end-users/:endUserId/freeze",
            "idempotencyKey": True,
            "optional": ["reason"],
        },
        # Close: every balance zero and nothing pending. Reopen: a CLOSED end user comes back,
        # optionally under a new externalCustomerId (409 WALLET_ENDUSER_EXISTS when another has it).
        "closeEndUser": {
            "method": "POST",
            "path": "/api/v1/wallet/end-users/:endUserId/close",
            "idempotencyKey": True,
            "optional": ["reason"],
        },
        "reopenEndUser": {
            "method": "POST",
            "path": "/api/v1/wallet/end-users/:endUserId/reopen",
            "idempotencyKey": True,
            "optional": ["reason", "externalCustomerId"],
        },
        "getBalances": {
            "method": "GET",
            "path": "/api/v1/wallet/end-users/:endUserId/balances",
            "idempotencyKey": False,
        },
        "getKycLevel": {
            "method": "GET",
            "path": "/api/v1/wallet/end-users/:endUserId/kyc-level",
            "idempotencyKey": False,
        },
        "updateKycLevel": {
            "method": "PUT",
            "path": "/api/v1/wallet/end-users/:endUserId/kyc-level",
            "idempotencyKey": True,
            "required": ["kycLevel", "sourceRef"],
            "optional": [
                "externalCustomerId",
                "programId",
                "reason",
                "effectiveAt",
                "expectedCurrentLevel",
            ],
        },
        "getLimits": {
            "method": "GET",
            "path": "/api/v1/wallet/end-users/:endUserId/limits",
            "idempotencyKey": False,
            "query": ["operationType", "currency"],
        },
        "createWallet": {
            "method": "POST",
            "path": "/api/v1/wallet/end-users/:endUserId/wallets",
            "idempotencyKey": True,
            "optional": ["name", "currencies"],
        },
        # Saved funding cards of the end user (read wallet:enduser:read, add / delete
        # wallet:enduser:manage). The setup takes the card top-up's buyer / billing
        # rule; the result comes as wallet.funding_card.added / .failed.
        "startFundingCardSetup": {
            "method": "POST",
            "path": "/api/v1/wallet/end-users/:endUserId/funding-cards/setup",
            "idempotencyKey": True,
            "required": ["buyer", "billingAddress"],
            "optional": ["returnUrl", "shippingAddress"],
        },
        "getFundingCardSetup": {
            "method": "GET",
            "path": "/api/v1/wallet/end-users/:endUserId/funding-cards/setups/:setupId",
            "idempotencyKey": False,
        },
        "listFundingCards": {
            "method": "GET",
            "path": "/api/v1/wallet/end-users/:endUserId/funding-cards",
            "idempotencyKey": False,
        },
        "deleteFundingCard": {
            "method": "DELETE",
            "path": "/api/v1/wallet/end-users/:endUserId/funding-cards/:cardId",
            "idempotencyKey": False,
        },
        # Wallets and accounts
        "createWalletAccount": {
            "method": "POST",
            "path": "/api/v1/wallet/wallets/:walletId/accounts",
            "idempotencyKey": True,
            "required": ["currency"],
        },
        "lookupWallet": {
            "method": "POST",
            "path": "/api/v1/wallet/wallets/lookup",
            "idempotencyKey": False,
            "optional": ["programId", "phone", "walletNo"],
        },
        # Deposits (bank transfer in)
        "listDepositInstructions": {
            "method": "GET",
            "path": "/api/v1/wallet/end-users/:endUserId/deposit-instructions",
            "idempotencyKey": False,
        },
        "createDepositInstruction": {
            "method": "POST",
            "path": "/api/v1/wallet/end-users/:endUserId/deposit-instructions",
            "idempotencyKey": False,
            "required": ["walletAccountId"],
            "optional": ["currency"],
        },
        "simulateInboundCredit": {
            "method": "POST",
            "path": "/api/v1/wallet/bank-integrations/inbound-credits",
            "idempotencyKey": False,
            "required": ["programId", "railId", "amount", "currency", "rawReference"],
            "optional": ["senderName", "senderIban", "creditedIban", "receiptNumber"],
        },
        # Corporate accounts
        "createCorporateAccount": {
            "method": "POST",
            "path": "/api/v1/wallet/corporate-accounts",
            "idempotencyKey": True,
            "required": ["programId", "code", "name", "ownerEndUserId"],
            "optional": ["fundingCurrency"],
        },
        "listCorporateAccounts": {
            "method": "GET",
            "path": "/api/v1/wallet/corporate-accounts",
            "idempotencyKey": False,
            "query": ["programId", "status", *_PAGE_QUERY],
        },
        "importCorporateEmployees": {
            "method": "POST",
            "path": "/api/v1/wallet/corporate-accounts/:corporateAccountId/employees/import",
            "idempotencyKey": True,
            "required": ["rows"],
        },
        "offboardCorporateEmployees": {
            "method": "POST",
            "path": "/api/v1/wallet/corporate-accounts/:corporateAccountId/employees/offboard",
            "idempotencyKey": True,
            "required": ["rows"],
            "optional": ["reason"],
        },
        # Fees
        "quoteFees": {
            "method": "POST",
            "path": "/api/v1/wallet/fees/quote",
            "idempotencyKey": False,
            "required": ["programId", "operationType", "currency", "amount"],
            # endUserId: fee rules for this customer + a signed feeQuoteToken in the
            # answer. rail, recipientType, merchantEndUserId: context of the fee rules.
            # merchantCode (4 digits), spendRegion, cardEntryMode: card spending
            # (operationType CARD_AUTH) only; the gateway refuses them otherwise.
            "optional": [
                "at",
                "endUserId",
                "rail",
                "recipientType",
                "merchantEndUserId",
                "merchantCode",
                "spendRegion",
                "cardEntryMode",
            ],
        },
        # Wallet-to-wallet transfers
        "quoteW2W": {
            "method": "POST",
            "path": "/api/v1/wallet/transfers/w2w/quote",
            "idempotencyKey": False,
            "required": _W2W_REQUIRED,
            "optional": _W2W_OPTIONAL,
        },
        "initiateW2W": {
            "method": "POST",
            "path": "/api/v1/wallet/transfers/w2w",
            "idempotencyKey": True,
            "required": _W2W_REQUIRED,
            "optional": [*_W2W_OPTIONAL, *_MOVE_INITIATE],
        },
        "completeW2W": {
            "method": "POST",
            "path": "/api/v1/wallet/transfers/w2w/:operationId/complete",
            "idempotencyKey": True,
            "required": _COMPLETE_REQUIRED,
            "optional": _COMPLETE_OPTIONAL,
        },
        # Sends the code again: merchant-API transfers waiting for the code only; no key.
        "resendW2WOtp": {
            "method": "POST",
            "path": "/api/v1/wallet/transfers/w2w/:operationId/otp/resend",
            "idempotencyKey": False,
            "required": ["endUserId"],
            "optional": ["otpDestination", "locale"],
        },
        # Cancels a merchant-API transfer that is not completed (FAILED,
        # WALLET_TRANSFER_CANCELLED); no key, a repeat returns the same answer.
        "cancelW2W": {
            "method": "POST",
            "path": "/api/v1/wallet/transfers/w2w/:operationId/cancel",
            "idempotencyKey": False,
            "required": ["endUserId"],
        },
        # Transfers to an IBAN
        "quoteW2Iban": {
            "method": "POST",
            "path": "/api/v1/wallet/transfers/w2iban/quote",
            "idempotencyKey": False,
            "required": _IBAN_REQUIRED,
            "optional": _IBAN_OPTIONAL,
        },
        "initiateW2Iban": {
            "method": "POST",
            "path": "/api/v1/wallet/transfers/w2iban",
            "idempotencyKey": True,
            "required": _IBAN_REQUIRED,
            "optional": [*_IBAN_OPTIONAL, *_MOVE_INITIATE],
        },
        "completeW2Iban": {
            "method": "POST",
            "path": "/api/v1/wallet/transfers/w2iban/:operationId/complete",
            "idempotencyKey": True,
            "required": _COMPLETE_REQUIRED,
            "optional": _COMPLETE_OPTIONAL,
        },
        # Withdrawals to the end user's own bank account
        "quoteBankWithdrawal": {
            "method": "POST",
            "path": "/api/v1/wallet/withdrawals/bank/quote",
            "idempotencyKey": False,
            "required": _IBAN_REQUIRED,
            "optional": _IBAN_OPTIONAL,
        },
        "initiateBankWithdrawal": {
            "method": "POST",
            "path": "/api/v1/wallet/withdrawals/bank",
            "idempotencyKey": True,
            "required": _IBAN_REQUIRED,
            "optional": [*_IBAN_OPTIONAL, *_MOVE_INITIATE],
        },
        "completeBankWithdrawal": {
            "method": "POST",
            "path": "/api/v1/wallet/withdrawals/bank/:operationId/complete",
            "idempotencyKey": True,
            "required": _COMPLETE_REQUIRED,
            "optional": _COMPLETE_OPTIONAL,
        },
        "getWithdrawal": {
            "method": "GET",
            "path": "/api/v1/wallet/withdrawals/:operationId",
            "idempotencyKey": False,
        },
        # Operations
        "listOperations": {
            "method": "GET",
            "path": "/api/v1/wallet/operations",
            "idempotencyKey": False,
            "query": [
                "endUserId",
                "walletAccountId",
                "status",
                "operationType",
                "destinationWalletAccountId",
                "participantWalletAccountId",
                "createdFrom",
                "createdTo",
                "orderRefPrefix",
                "idempotencyKey",
                *_PAGE_QUERY,
            ],
        },
        "getOperation": {
            "method": "GET",
            "path": "/api/v1/wallet/operations/:operationId",
            "idempotencyKey": False,
        },
        "getOperationReceipt": {
            "method": "GET",
            "path": "/api/v1/wallet/operations/:operationId/receipt",
            "idempotencyKey": False,
        },
        # Top-ups. The payment provider requires the buyer and billing address
        # (``buyer.ip``: the user's browser IP); a missing field is 400
        # ``payment.order.field_required`` with the paths in ``details.fields``.
        "startCardTopup": {
            "method": "POST",
            "path": "/api/v1/wallet/topups/card",
            "idempotencyKey": True,
            "required": ["creditWalletAccountId", "amount", "currency", "buyer", "billingAddress"],
            "optional": [
                "fundingMerchantId",
                "savedCardUserKey",
                "savedCardToken",
                "savedConsumerToken",
                "savedPublicCardStorageToken",
                "returnUrl",
                "shippingAddress",
                "paymentMethods",
                "fundingCardId",
                "endUserId",
                "force3D",
            ],
        },
        "getTopup": {
            "method": "GET",
            "path": "/api/v1/wallet/topups/:operationId",
            "idempotencyKey": False,
        },
        "refundTopup": {
            "method": "POST",
            "path": "/api/v1/wallet/topups/:operationId/refund",
            "idempotencyKey": False,
            # The gateway DTO marks approverPrincipal optional, but the wallet
            # service refuses the refund without it: it is required in practice.
            "required": ["reason", "requesterPrincipal", "approverPrincipal"],
        },
        "agentTopup": {
            "method": "POST",
            "path": "/api/v1/wallet/agent-topups",
            "idempotencyKey": True,
            "required": ["agentId", "creditWalletAccountId", "amount", "currency"],
        },
        # Payments to the merchant (pay by wallet, payment code)
        "requestPayment": {
            "method": "POST",
            "path": "/api/v1/wallet/payments/buy",
            "idempotencyKey": True,
            "required": ["amount", "currency", "paymentPurpose", "basketItems"],
            "optional": [
                "buyerWalletNo",
                "buyerPhone",
                "orderRef",
                "cashierRef",
                "otpDestination",
                "otpChannel",
                "locale",
                "orderDescription",
                "couponCode",
                "pointsToUse",
                "priceQuoteId",
            ],
        },
        # Platform payment (wallet:payment:platform): no cashierRef, no businessAccountId.
        "requestPlatformPayment": {
            "method": "POST",
            "path": "/api/v1/wallet/payments/platform/buy",
            "idempotencyKey": True,
            "required": [
                "amount",
                "currency",
                "paymentPurpose",
                "basketItems",
                "businessExternalCustomerId",
            ],
            "optional": [
                "buyerWalletNo",
                "buyerPhone",
                "buyerExternalCustomerId",
                "orderRef",
                "otpDestination",
                "otpChannel",
                "locale",
                "orderDescription",
                "couponCode",
                "pointsToUse",
                "priceQuoteId",
            ],
        },
        # Coupon / points preview at payment: reserves nothing; fees and tax are not part of it.
        "quotePaymentDiscount": {
            "method": "POST",
            "path": "/api/v1/wallet/payments/quote",
            "idempotencyKey": False,
            "required": ["amount", "currency"],
            "optional": ["buyerWalletNo", "buyerPhone", "couponCode", "pointsToUse"],
        },
        # Instant discount at the till before payment (applyMode INSTANT): the same
        # basket check as a payment, no businessAccountId; the answer's quoteId
        # (2 minutes, single use, None without a campaign) goes to the payment as
        # priceQuoteId.
        "priceBasket": {
            "method": "POST",
            "path": "/api/v1/wallet/baskets/price",
            "idempotencyKey": False,
            "required": ["amount", "currency", "basketItems"],
            "optional": ["buyerWalletNo", "buyerPhone", "paymentCode", "orderDescription"],
        },
        "approvePayment": {
            "method": "POST",
            "path": "/api/v1/wallet/payments/:operationId/approve",
            "idempotencyKey": True,
            "required": ["buyerEndUserId", "integrityHash", "nonce"],
            "optional": _COMPLETE_OPTIONAL,
        },
        "collectByCode": {
            "method": "POST",
            "path": "/api/v1/wallet/collect",
            "idempotencyKey": True,
            "required": ["code", "amount", "currency", "basketItems"],
            # No pointsToUse: the customer attaches points to the payment code in the app
            # (400 WALLET_POINTS_NOT_ACCEPTED).
            "optional": [
                "orderRef",
                "paymentPurpose",
                "locale",
                "orderDescription",
                "couponCode",
                "priceQuoteId",
            ],
        },
        "getPayment": {
            "method": "GET",
            "path": "/api/v1/wallet/payments/:operationId",
            "idempotencyKey": False,
        },
        "refundPayment": {
            "method": "POST",
            "path": "/api/v1/wallet/payments/:operationId/refund",
            "idempotencyKey": True,
            "optional": ["amount", "currency", "orderRef", "reason", "items"],
        },
        "getBusinessCommission": {
            "method": "GET",
            "path": "/api/v1/wallet/business-accounts/:businessAccountId/commission",
            "idempotencyKey": False,
        },
        # QR codes
        "createQr": {
            "method": "POST",
            "path": "/api/v1/wallet/qr",
            "idempotencyKey": True,
            "required": ["qrType", "currency"],
            "optional": [
                "targetEndUserId",
                "targetExternalCustomerId",
                "programId",
                "amount",
                "expiresInSeconds",
                "metadata",
                # MERCHANT_DYNAMIC only, where basketItems is required.
                "basketItems",
                "orderDescription",
            ],
        },
        "listQr": {
            "method": "GET",
            "path": "/api/v1/wallet/qr",
            "idempotencyKey": False,
            "query": ["programId", "qrType", "status", "targetEndUserId", *_PAGE_QUERY],
        },
        "getQr": {"method": "GET", "path": "/api/v1/wallet/qr/:qrId", "idempotencyKey": False},
        "getQrImage": {
            "method": "GET",
            "path": "/api/v1/wallet/qr/:qrId/image",
            "idempotencyKey": False,
            "binary": True,
            "query": ["format", "scale"],
        },
        "revokeQr": {
            "method": "POST",
            "path": "/api/v1/wallet/qr/:qrId/revoke",
            "idempotencyKey": False,
        },
        "parseQr": {
            "method": "POST",
            "path": "/api/v1/wallet/qr/parse",
            "idempotencyKey": False,
            "required": ["payload"],
        },
        # Bulk payouts
        "createBulkPayout": {
            "method": "POST",
            "path": "/api/v1/wallet/bulk-payouts",
            "idempotencyKey": True,
            "required": ["programId", "sourceWalletAccountId", "currency", "items"],
            "optional": ["reason"],
        },
        "listBulkPayouts": {
            "method": "GET",
            "path": "/api/v1/wallet/bulk-payouts",
            "idempotencyKey": False,
            "query": ["programId", "status", "limit"],
        },
        "getBulkPayout": {
            "method": "GET",
            "path": "/api/v1/wallet/bulk-payouts/:batchId",
            "idempotencyKey": False,
        },
        "listBulkPayoutItems": {
            "method": "GET",
            "path": "/api/v1/wallet/bulk-payouts/:batchId/items",
            "idempotencyKey": False,
            "query": ["status", "limit"],
        },
        "submitBulkPayout": {
            "method": "POST",
            "path": "/api/v1/wallet/bulk-payouts/:batchId/submit",
            "idempotencyKey": False,
        },
        "approveBulkPayout": {
            "method": "POST",
            "path": "/api/v1/wallet/bulk-payouts/:batchId/approve",
            "idempotencyKey": False,
            "required": ["approve"],
            "optional": ["reason"],
        },
        "rejectBulkPayout": {
            "method": "POST",
            "path": "/api/v1/wallet/bulk-payouts/:batchId/reject",
            "idempotencyKey": False,
            "optional": ["reason"],
        },
        "processBulkPayout": {
            "method": "POST",
            "path": "/api/v1/wallet/bulk-payouts/:batchId/process",
            "idempotencyKey": False,
        },
        "retryFailedBulkPayout": {
            "method": "POST",
            "path": "/api/v1/wallet/bulk-payouts/:batchId/retry-failed",
            "idempotencyKey": False,
        },
        # Event rewards (reads and event reports).
        "listRewardEventTypes": {
            "method": "GET",
            "path": "/api/v1/wallet/reward-event-types",
            "idempotencyKey": False,
            "query": ["programId", "status"],
        },
        "submitRewardEvent": {
            "method": "POST",
            "path": "/api/v1/wallet/reward-events",
            "idempotencyKey": False,
            "required": ["programId", "eventTypeCode", "eventId", "endUserId", "occurredAt"],
            "optional": ["attributes", "triggeringOperationId", "deviceRef", "attestation"],
        },
        "dryRunRewardEvent": {
            "method": "POST",
            "path": "/api/v1/wallet/reward-events/dry-run",
            "idempotencyKey": False,
            "required": ["programId", "eventTypeCode", "eventId", "endUserId", "occurredAt"],
            "optional": ["attributes", "triggeringOperationId", "deviceRef", "attestation"],
        },
        "attestRewardEvent": {
            "method": "POST",
            "path": "/api/v1/wallet/reward-events/:rewardEventId/attestation",
            "idempotencyKey": False,
            "required": ["attestation"],
        },
        "listRewardEvents": {
            "method": "GET",
            "path": "/api/v1/wallet/reward-events",
            "idempotencyKey": False,
            "query": ["programId", "endUserId", "status", "eventTypeCode", "limit"],
        },
        "getRewardEvent": {
            "method": "GET",
            "path": "/api/v1/wallet/reward-events/:rewardEventId",
            "idempotencyKey": False,
        },
        "cancelRewardEvent": {
            "method": "POST",
            "path": "/api/v1/wallet/reward-events/:rewardEventId/cancel",
            "idempotencyKey": False,
            "optional": ["reason"],
        },
        "listRewardAwards": {
            "method": "GET",
            "path": "/api/v1/wallet/reward-awards",
            "idempotencyKey": False,
            "query": ["campaignId", "status", "endUserId", "beneficiaryRole", "limit"],
        },
        "listRewardGrants": {
            "method": "GET",
            "path": "/api/v1/wallet/reward-grants",
            "idempotencyKey": False,
            "query": ["campaignId", "endUserId", "status", "sourceKind", "limit"],
        },
        "exportRewardGrants": {
            "method": "GET",
            "path": "/api/v1/wallet/reward-grants/export",
            "idempotencyKey": False,
            "query": ["from", "to", "campaignId", "limit", "cursor"],
        },
        "getEarnOpportunities": {
            "method": "GET",
            "path": "/api/v1/wallet/end-users/:endUserId/earn-opportunities",
            "idempotencyKey": False,
            "query": ["programId", "language", "merchantId"],
            "requiredQuery": ["programId"],
        },
        # The end user's reward movements, newest first, cursor paged; kinds comma-separated.
        "listEndUserRewardHistory": {
            "method": "GET",
            "path": "/api/v1/wallet/end-users/:endUserId/reward-history",
            "idempotencyKey": False,
            "query": ["language", "limit", "cursor", "kinds"],
        },
        # Promo credit, granted from a campaign budget.
        "grantPromoCredit": {
            "method": "POST",
            "path": "/api/v1/wallet/promo-credits",
            "idempotencyKey": True,
            "required": [
                "programId",
                "campaignId",
                "endUserId",
                "amountMinor",
                "reasonCode",
                "externalRef",
            ],
            "optional": ["reasonText"],
        },
        "listPromoCredits": {
            "method": "GET",
            "path": "/api/v1/wallet/promo-credits",
            "idempotencyKey": False,
            "query": ["campaignId", "endUserId", "status", "limit"],
        },
        "reversePromoCredit": {
            "method": "POST",
            "path": "/api/v1/wallet/promo-credits/:promoCreditId/reverse",
            "idempotencyKey": False,
            "optional": ["reason"],
        },
        # Referrals (invite and earn).
        "exportRewardLedger": {
            "method": "GET",
            "path": "/api/v1/wallet/reward-ledger/export",
            "idempotencyKey": False,
            "query": ["from", "to", "campaignId", "endUserId", "types", "limit", "cursor"],
        },
        "listSegments": {
            "method": "GET",
            "path": "/api/v1/wallet/segments",
            "idempotencyKey": False,
            "query": ["programId"],
        },
        "listSegmentMembers": {
            "method": "GET",
            "path": "/api/v1/wallet/segments/:segmentId/members",
            "idempotencyKey": False,
            "query": ["limit", "cursor"],
        },
        "addSegmentMembers": {
            "method": "POST",
            "path": "/api/v1/wallet/segments/:segmentId/members",
            "idempotencyKey": True,
            "required": ["endUserIds", "reason"],
        },
        "removeSegmentMembers": {
            "method": "POST",
            "path": "/api/v1/wallet/segments/:segmentId/members/remove",
            "idempotencyKey": True,
            "required": ["endUserIds", "reason"],
        },
        "getLoyaltySummary": {
            "method": "GET",
            "path": "/api/v1/wallet/end-users/:endUserId/loyalty",
            "idempotencyKey": False,
            "query": ["loyaltyProgramId", "expiringWithinDays"],
        },
        "listLoyaltyLedger": {
            "method": "GET",
            "path": "/api/v1/wallet/end-users/:endUserId/loyalty/ledger",
            "idempotencyKey": False,
            "query": ["loyaltyProgramId", "limit", "cursor"],
        },
        "redeemLoyaltyPoints": {
            "method": "POST",
            "path": "/api/v1/wallet/end-users/:endUserId/loyalty/redeem",
            "idempotencyKey": True,
            "required": ["loyaltyProgramId", "walletAccountId", "points"],
        },
        "getOrCreateReferralCode": {
            "method": "POST",
            "path": "/api/v1/wallet/end-users/:endUserId/referral-code",
            "idempotencyKey": False,
        },
        "setCustomReferralCode": {
            "method": "PUT",
            "path": "/api/v1/wallet/end-users/:endUserId/referral-code",
            "idempotencyKey": False,
            "required": ["referralCode"],
            "optional": ["campaignId"],
        },
        "getEndUserReferral": {
            "method": "GET",
            "path": "/api/v1/wallet/end-users/:endUserId/referral",
            "idempotencyKey": False,
            "query": ["language"],
        },
        "createReferralInvite": {
            "method": "POST",
            "path": "/api/v1/wallet/end-users/:endUserId/referral-invites",
            "idempotencyKey": False,
            "required": ["phone"],
            # sendSms: True — Lunixi sends the invite SMS with the business's SMS provider.
            "optional": ["sendSms", "language"],
        },
        "listReferralInvites": {
            "method": "GET",
            "path": "/api/v1/wallet/end-users/:endUserId/referral-invites",
            "idempotencyKey": False,
            "query": ["limit"],
        },
        "validateReferralCode": {
            "method": "GET",
            "path": "/api/v1/wallet/referral-codes/:code",
            "idempotencyKey": False,
            "query": ["programId", "language"],
            "requiredQuery": ["programId"],
        },
        "attachReferral": {
            "method": "POST",
            "path": "/api/v1/wallet/referrals/attach",
            "idempotencyKey": False,
            "required": ["refereeEndUserId"],
            "optional": ["referralCode", "referrerEndUserId", "deviceRef"],
        },
        "getReferralFunnel": {
            "method": "GET",
            "path": "/api/v1/wallet/referrals/funnel",
            "idempotencyKey": False,
            "query": ["programId", "campaignId", "from", "to"],
        },
        "listTopReferrers": {
            "method": "GET",
            "path": "/api/v1/wallet/referrals/top-referrers",
            "idempotencyKey": False,
            "query": ["programId", "campaignId", "from", "to", "limit"],
            "requiredQuery": ["programId"],
        },
        "listReferrals": {
            "method": "GET",
            "path": "/api/v1/wallet/referrals",
            "idempotencyKey": False,
            "query": [
                "programId",
                "campaignId",
                "status",
                "reason",
                "referrerEndUserId",
                "refereeEndUserId",
                "from",
                "to",
                "cursor",
                "limit",
            ],
        },
        "getReferral": {
            "method": "GET",
            "path": "/api/v1/wallet/referrals/:referralId",
            "idempotencyKey": False,
        },
        # Coupons.
        "redeemCoupon": {
            "method": "POST",
            "path": "/api/v1/wallet/coupons/redeem",
            "idempotencyKey": True,
            "required": ["programId", "endUserId"],
            "optional": ["couponCode", "qrPayload", "channel", "requestRef"],
        },
        # "Get the code" (wallet:reward:event): the same requestRef returns the same
        # code; none left is 409 WALLET_COUPON_OUT_OF_STOCK.
        "claimCouponCode": {
            "method": "POST",
            "path": "/api/v1/wallet/campaigns/:campaignId/claim-code",
            "idempotencyKey": False,
            "required": ["programId", "endUserId"],
            "optional": ["requestRef", "language"],
        },
        "listEndUserCoupons": {
            "method": "GET",
            "path": "/api/v1/wallet/end-users/:endUserId/coupons",
            "idempotencyKey": False,
            "query": ["programId", "language"],
            "requiredQuery": ["programId"],
        },
        "createCouponCode": {
            "method": "POST",
            "path": "/api/v1/wallet/campaigns/:campaignId/coupon-codes",
            "idempotencyKey": False,
            "required": ["code"],
            "optional": ["maxRedemptions", "validFrom", "validUntil"],
        },
        "generateCouponCodes": {
            "method": "POST",
            "path": "/api/v1/wallet/campaigns/:campaignId/coupon-codes/generate",
            "idempotencyKey": True,
            "required": ["count"],
            "optional": ["length", "prefix", "validFrom", "validUntil"],
        },
        "listCouponCodes": {
            "method": "GET",
            "path": "/api/v1/wallet/campaigns/:campaignId/coupon-codes",
            "idempotencyKey": False,
            "query": ["status", "batchId", "beforeId", "limit"],
        },
        "setCouponCodeStatus": {
            "method": "POST",
            "path": "/api/v1/wallet/coupon-codes/:couponCodeId/status",
            "idempotencyKey": False,
            "required": ["status"],
        },
        "getCouponCodeQr": {
            "method": "GET",
            "path": "/api/v1/wallet/coupon-codes/:couponCodeId/qr",
            "idempotencyKey": False,
        },
        "listCouponRedemptions": {
            "method": "GET",
            "path": "/api/v1/wallet/coupon-redemptions",
            "idempotencyKey": False,
            "query": ["campaignId", "endUserId", "status", "limit", "channel"],
        },
        # Partner coupons (a partner key, permission wallet:coupon:partner).
        "verifyPartnerCoupon": {
            "method": "POST",
            "path": "/api/v1/wallet/coupons/partner/verify",
            "idempotencyKey": False,
            "required": ["programId", "couponCode"],
        },
        "redeemPartnerCoupon": {
            "method": "POST",
            "path": "/api/v1/wallet/coupons/partner/redeem",
            "idempotencyKey": True,
            "required": ["programId", "couponCode"],
            "optional": ["partnerReference"],
        },
        # Quests.
        "listEndUserQuests": {
            "method": "GET",
            "path": "/api/v1/wallet/end-users/:endUserId/quests",
            "idempotencyKey": False,
            "query": ["programId", "language"],
            "requiredQuery": ["programId"],
        },
        "listQuestProgress": {
            "method": "GET",
            "path": "/api/v1/wallet/quest-progress",
            "idempotencyKey": False,
            "query": ["campaignId", "endUserId", "status", "limit"],
        },
        # Leaderboards.
        "getLeaderboard": {
            "method": "GET",
            "path": "/api/v1/wallet/leaderboards/:campaignId",
            "idempotencyKey": False,
            "query": ["periodId", "endUserId"],
        },
        "listLeaderboardPeriods": {
            "method": "GET",
            "path": "/api/v1/wallet/campaigns/:campaignId/leaderboard-periods",
            "idempotencyKey": False,
            "query": ["limit"],
        },
        "listLeaderboardStandings": {
            "method": "GET",
            "path": "/api/v1/wallet/leaderboard-periods/:periodId/standings",
            "idempotencyKey": False,
            "query": ["afterRank", "limit"],
        },
        # Campaigns through the API (``wallet:campaign:api``). Approval stays in
        # the panel (four eyes); a business-funded budget is confirmed with the
        # business's one-time code.
        "listCampaignTemplates": {
            "method": "GET",
            "path": "/api/v1/wallet/campaign-templates",
            "idempotencyKey": False,
        },
        "createCampaignFromTemplate": {
            "method": "POST",
            "path": "/api/v1/wallet/campaign-templates/campaigns",
            "idempotencyKey": False,
            "required": ["templateKey", "programId", "name", "asset", "rewardQuantity"],
            "optional": [
                "eventTypeCode",
                "minAmountMinor",
                "rewardType",
                "rewardOptions",
                "payerType",
                "payerAccountRef",
                "totalBudgetMinor",
                "startsAt",
                "endsAt",
                "displayMetadata",
                "refereeRewardQuantity",
                "bonusQuantity",
                "tierEveryN",
                "basketMatch",
                "rewardBasketMatch",
            ],
        },
        "listCampaigns": {
            "method": "GET",
            "path": "/api/v1/wallet/campaigns",
            "idempotencyKey": False,
            "query": ["programId", "kind", "merchantId"],
        },
        "createCampaign": {
            "method": "POST",
            "path": "/api/v1/wallet/campaigns",
            "idempotencyKey": False,
            "required": ["programId", "name", "asset"],
            "optional": [
                "payerType",
                "payerAccountRef",
                "accrualTiming",
                "accrualDelayDays",
                "startsAt",
                "endsAt",
                "stackable",
                "priority",
                "exclusiveGroup",
                "perOperationCapMinor",
                "minTransactionAmountMinor",
                "totalBudgetMinor",
                "perUserCapMinor",
                "displayMetadata",
                "ruleSet",
                "calculatorType",
                "calculatorParams",
                "kind",
                "rewardForm",
                "rewardTransferable",
                "rewardExpiryDays",
                "rewardConfig",
                "rewardLimits",
                "reviewTimeoutHours",
                "reviewTimeoutAction",
                "budgetAlertPercent",
                "paidRewardOnReversal",
                "rewardType",
                "rewardOptions",
                "variants",
                "ownerMerchantId",
                "rewardSpendScope",
                "applyMode",
                "redemptionChannel",
                "partnerName",
            ],
        },
        "getCampaign": {
            "method": "GET",
            "path": "/api/v1/wallet/campaigns/:campaignId",
            "idempotencyKey": False,
        },
        "copyCampaign": {
            "method": "POST",
            "path": "/api/v1/wallet/campaigns/:campaignId/copy",
            "idempotencyKey": False,
            "optional": ["name", "startsAt", "endsAt"],
        },
        "createCampaignVersion": {
            "method": "POST",
            "path": "/api/v1/wallet/campaigns/:campaignId/versions",
            "idempotencyKey": False,
            "optional": [
                "ruleSet",
                "calculatorType",
                "calculatorParams",
                "rewardConfig",
                "rewardSpendScope",
                "applyMode",
            ],
        },
        "updateCampaignVersion": {
            "method": "PATCH",
            "path": "/api/v1/wallet/campaign-versions/:versionId",
            "idempotencyKey": False,
            "optional": [
                "ruleSet",
                "calculatorType",
                "calculatorParams",
                "rewardConfig",
                "rewardSpendScope",
                "applyMode",
            ],
        },
        "submitCampaignVersion": {
            "method": "POST",
            "path": "/api/v1/wallet/campaign-versions/:versionId/submit",
            "idempotencyKey": False,
        },
        "setCampaignStatus": {
            "method": "POST",
            "path": "/api/v1/wallet/campaigns/:campaignId/status",
            "idempotencyKey": False,
            "required": ["targetStatus"],
        },
        # Resumes a paused campaign on its approved version (not a new go-live).
        "resumeCampaign": {
            "method": "POST",
            "path": "/api/v1/wallet/campaigns/:campaignId/resume",
            "idempotencyKey": False,
        },
        "updateCampaignDisplay": {
            "method": "PUT",
            "path": "/api/v1/wallet/campaigns/:campaignId/display",
            "idempotencyKey": False,
            "required": ["displayMetadata"],
        },
        "updateCampaignEngagementSettings": {
            "method": "PUT",
            "path": "/api/v1/wallet/campaigns/:campaignId/engagement-settings",
            "idempotencyKey": False,
            "optional": ["rewardType", "rewardOptions", "variants"],
        },
        # Payment-time use of a coupon campaign's coupons (also on a live campaign).
        "updateCampaignCouponPaymentSettings": {
            "method": "PUT",
            "path": "/api/v1/wallet/campaigns/:campaignId/coupon-payment",
            "idempotencyKey": False,
            "required": ["usableAtPayment"],
            "optional": ["minPaymentAmountMinor"],
        },
        "requestSponsorActivation": {
            "method": "POST",
            "path": "/api/v1/wallet/campaign-versions/:versionId/sponsor-activation",
            "idempotencyKey": False,
        },
        "resendSponsorCode": {
            "method": "POST",
            "path": "/api/v1/wallet/sponsor-requests/:requestId/resend",
            "idempotencyKey": False,
        },
        "confirmSponsorCode": {
            "method": "POST",
            "path": "/api/v1/wallet/sponsor-requests/:requestId/confirm",
            "idempotencyKey": False,
            "required": ["code"],
        },
        "cancelSponsorRequest": {
            "method": "POST",
            "path": "/api/v1/wallet/sponsor-requests/:requestId/cancel",
            "idempotencyKey": False,
        },
        "getSponsorBudget": {
            "method": "GET",
            "path": "/api/v1/wallet/campaigns/:campaignId/sponsor-budget",
            "idempotencyKey": False,
        },
        "increaseSponsorBudget": {
            "method": "POST",
            "path": "/api/v1/wallet/campaigns/:campaignId/sponsor-budget/increase",
            "idempotencyKey": False,
            "required": ["newTotalBudgetMinor"],
        },
        "decreaseSponsorBudget": {
            "method": "POST",
            "path": "/api/v1/wallet/campaigns/:campaignId/sponsor-budget/decrease",
            "idempotencyKey": False,
            "required": ["newTotalBudgetMinor"],
        },
        "getCampaignEngagementReport": {
            "method": "GET",
            "path": "/api/v1/wallet/campaigns/:campaignId/engagement-report",
            "idempotencyKey": False,
            "query": ["from", "to"],
        },
        # Budget change of a live campaign you fund yourself (not business-funded); another person
        # approves it in the panel.
        "requestCampaignBudgetChange": {
            "method": "POST",
            "path": "/api/v1/wallet/campaigns/:campaignId/budget-changes",
            "idempotencyKey": False,
            "required": ["newBudgetMinor", "reason"],
        },
        "listCampaignBudgetChanges": {
            "method": "GET",
            "path": "/api/v1/wallet/campaigns/:campaignId/budget-changes",
            "idempotencyKey": False,
            "query": ["status", "limit"],
        },
        # Campaign announcement: sent once when the campaign first goes live; changeable only before.
        "getCampaignAnnouncement": {
            "method": "GET",
            "path": "/api/v1/wallet/campaigns/:campaignId/announcement",
            "idempotencyKey": False,
        },
        "setCampaignAnnouncement": {
            "method": "PUT",
            "path": "/api/v1/wallet/campaigns/:campaignId/announcement",
            "idempotencyKey": False,
            "required": ["channels", "audience", "title", "body"],
            "optional": ["segmentId", "sendAt"],
        },
        "removeCampaignAnnouncement": {
            "method": "DELETE",
            "path": "/api/v1/wallet/campaigns/:campaignId/announcement",
            "idempotencyKey": False,
        },
        "previewCampaignAnnouncement": {
            "method": "POST",
            "path": "/api/v1/wallet/campaigns/:campaignId/announcement/preview",
            "idempotencyKey": False,
            "required": ["channels", "audience", "title", "body"],
            "optional": ["segmentId", "sendAt"],
        },
        # Top-up by open banking / request-to-pay / shopping loan (``method``);
        # the loan steps follow the operation the method top-up returned.
        # The methods a program offers: ``topupMethods`` for ``startMethodTopup``,
        # ``topupFormMethods`` for the card top-up form.
        "getProgramTopupMethods": {
            "method": "GET",
            "path": "/api/v1/wallet/programs/:programId/topup-methods",
            "idempotencyKey": False,
        },
        # Banks the customer can choose for an open banking top-up.
        "listMethodTopupBanks": {
            "method": "GET",
            "path": "/api/v1/wallet/topups/method/banks",
            "idempotencyKey": False,
            "query": ["programId", "method"],
            "requiredQuery": ["programId", "method"],
        },
        "startMethodTopup": {
            "method": "POST",
            "path": "/api/v1/wallet/topups/method",
            "idempotencyKey": True,
            "required": ["method", "creditWalletAccountId", "amount", "currency"],
            "optional": [
                "returnUrl",
                "bankCode",
                "iban",
                "accountHolderName",
                "buyer",
                "billingAddress",
                "shippingAddress",
            ],
        },
        "startLoanTopupVerification": {
            "method": "POST",
            "path": "/api/v1/wallet/topups/:operationId/loan/verification",
            "idempotencyKey": False,
            "required": ["identityNumber", "birthDate", "phone"],
        },
        # A new code for the started verification (no body).
        "resendLoanTopupVerification": {
            "method": "POST",
            "path": "/api/v1/wallet/topups/:operationId/loan/verification/resend",
            "idempotencyKey": False,
        },
        "getLoanTopupOffers": {
            "method": "POST",
            "path": "/api/v1/wallet/topups/:operationId/loan/offers",
            "idempotencyKey": False,
            "required": ["verificationId", "code"],
        },
        "startLoanTopupOffer": {
            "method": "POST",
            "path": "/api/v1/wallet/topups/:operationId/loan/start",
            "idempotencyKey": True,
            "required": ["offerId"],
            # ``consent``: ``{textId, version, acceptedAt}`` of the accepted consent text.
            "optional": ["consent"],
        },
        # Merchant-vouched customer session (permission
        # ``wallet:customer-session:create``). No end-user id, identity id,
        # tenant, channel or shop name in the body (400).
        "startCustomerSession": {
            "method": "POST",
            "path": "/api/v1/wallet/customer-sessions",
            "idempotencyKey": True,
            "required": [
                "programId",
                "externalCustomerId",
                "clientInstanceId",
                "clientLabel",
                "locale",
            ],
            # ``password``: required when the customer is ACTIVE (signing in
            # again, or an enrollment answered LINKED_EXISTING); refused (400)
            # while PENDING_ACTIVATION.
            "optional": ["password"],
            "rules": CUSTOMER_SESSION_RULES,
        },
        "resendCustomerSession": {
            "method": "POST",
            "path": "/api/v1/wallet/customer-sessions/resend",
            "idempotencyKey": False,
            "idempotencyKeyOptional": True,
            "required": ["programId", "externalCustomerId", "clientInstanceId", "challengeId"],
            "optional": ["locale"],
            "rules": CUSTOMER_SESSION_RULES,
        },
        "completeCustomerSession": {
            "method": "POST",
            "path": "/api/v1/wallet/customer-sessions/complete",
            "idempotencyKey": False,
            "idempotencyKeyOptional": True,
            "required": [
                "programId",
                "externalCustomerId",
                "clientInstanceId",
                "challengeId",
                "code",
            ],
            # ``newPassword``: required on first activation
            # (``passwordSetupRequired`` in the start answer).
            "optional": ["newPassword", "locale"],
            "rules": CUSTOMER_SESSION_RULES,
        },
        "refreshCustomerSession": {
            "method": "POST",
            "path": "/api/v1/wallet/customer-sessions/refresh",
            "idempotencyKey": False,
            "required": ["refreshToken"],
            "rules": CUSTOMER_SESSION_RULES,
        },
        "revokeCustomerSession": {
            "method": "DELETE",
            "path": "/api/v1/wallet/customer-sessions",
            "idempotencyKey": False,
            "query": ["programId", "externalCustomerId", "clientInstanceId", "reason"],
            "requiredQuery": ["programId", "externalCustomerId", "clientInstanceId"],
            "rules": CUSTOMER_SESSION_RULES,
        },
    }
)

#: Body fields that carry a minor-unit amount string.
WALLET_AMOUNT_FIELDS = ("amount",)

#: Fields of the nested rows / items the gateway validates element by element.
WALLET_NESTED_FIELDS: Mapping[str, Mapping[str, Any]] = MappingProxyType(
    {
        "importCorporateEmployees": MappingProxyType(
            {
                "field": "rows",
                "required": ("phone",),
                "optional": ("displayName", "externalCustomerId", "kycRef"),
            }
        ),
        "offboardCorporateEmployees": MappingProxyType(
            {"field": "rows", "required": (), "optional": ("endUserId", "externalCustomerId")}
        ),
        "createBulkPayout": MappingProxyType(
            {
                "field": "items",
                "required": ("targetType", "targetRef", "amount"),
                "optional": ("beneficiaryName",),
            }
        ),
    }
)
