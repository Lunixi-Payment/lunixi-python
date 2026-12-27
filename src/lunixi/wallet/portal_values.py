"""Wallet portal — the customer's own routes, ``/api/portal/v1/wallet/me/*`` and ``/auth/email-change*``.

Called by your server with a merchant-vouched customer session
(``client.wallet().portal(...)``). Every call carries ``Authorization: Bearer
<accessToken>`` AND the Ed25519 signature of the key that opened the session
(canonical string as for every signed call). The end user is the session's:
no route takes an end-user id.

:data:`WALLET_PORTAL_ROUTES` is the single description of the portal routes
the client calls; it is the Node SDK's ``WALLET_PORTAL_ROUTES`` row for row
(same keys). ``idempotencyKey: True`` here means the SDK requires one: the
gateway passes it through on these money routes and the step-up start refuses
to run without it. The OTP channel is never sent (the platform policy decides
it).
"""

from __future__ import annotations

import re
from types import MappingProxyType
from typing import Any, Mapping

from .._routes import freeze_routes
from .values import UUID_PATTERN, WALLET_LOCALE_PATTERN

__all__ = [
    "WALLET_PORTAL_ROUTES",
    "WALLET_PORTAL_AMOUNT_FIELDS",
    "WALLET_PORTAL_ACTION_KEY_PATTERN",
    "WALLET_PORTAL_ACTION_CODE_PATTERN",
    "WALLET_PORTAL_PHONE_VERIFICATION_KEY_PATTERN",
    "WALLET_PORTAL_CONTACT_CHANGE_KEY_PATTERN",
    "WALLET_PORTAL_CONTACT_CODE_PATTERN",
    "WALLET_PORTAL_REDEEM_KEY_MIN",
    "WALLET_PORTAL_REDEEM_KEY_MAX",
]

_BASE = "/api/portal/v1/wallet"

#: The step-up start takes a stable request key: 8-100 of ``[A-Za-z0-9_-]``.
WALLET_PORTAL_ACTION_KEY_PATTERN = r"^[A-Za-z0-9_-]{8,100}$"
#: The step-up verification code: 6-10 digits.
WALLET_PORTAL_ACTION_CODE_PATTERN = r"^\d{6,10}$"
#: Phone verification start takes an optional key: 16-64 of ``[A-Za-z0-9_-]``.
WALLET_PORTAL_PHONE_VERIFICATION_KEY_PATTERN = r"^[A-Za-z0-9_-]{16,64}$"
#: The e-mail change start takes a required key: 16-64 of ``[A-Za-z0-9_-]``.
WALLET_PORTAL_CONTACT_CHANGE_KEY_PATTERN = r"^[A-Za-z0-9_-]{16,64}$"
#: The e-mail change codes (current and new address): 6-10 digits.
WALLET_PORTAL_CONTACT_CODE_PATTERN = r"^\d{6,10}$"
#: Loyalty redeem carries its idempotency key in the body: 8-128 characters.
WALLET_PORTAL_REDEEM_KEY_MIN = 8
WALLET_PORTAL_REDEEM_KEY_MAX = 128

#: Body fields that carry a minor-unit amount string.
WALLET_PORTAL_AMOUNT_FIELDS = ("amount",)

_DATE = r"^\d{4}-\d{2}-\d{2}(T[\d:.]+(Z|[+-]\d{2}:\d{2})?)?$"


def _rule(**spec: Any) -> Mapping[str, Any]:
    return MappingProxyType(spec)


def _rules(**fields: Mapping[str, Any]) -> Mapping[str, Mapping[str, Any]]:
    return MappingProxyType(fields)


def _text(maximum: int) -> Mapping[str, Any]:
    return _rule(max=maximum)


_UUID = _rule(pattern=re.compile(UUID_PATTERN, re.IGNORECASE))
_CURRENCY = _rule(pattern=re.compile(r"^[A-Za-z]{3,8}$"))
_STATUS = re.compile(r"^[A-Z_]{3,24}$")

_TRANSFER_FIELDS = _rules(
    easyAddressResolutionId=_UUID,
    sourceWalletAccountId=_UUID,
    destinationWalletNo=_rule(pattern=re.compile(r"^\d{10}$")),
    destinationPhone=_rule(pattern=re.compile(r"^[+0-9 ()-]{8,20}$")),
    currency=_CURRENCY,
    paymentPurpose=_text(64),
    scheduleVersionId=_text(64),
    feeQuoteToken=_text(2048),
    locale=_text(8),
)

#: Every portal route the portal client calls (Node ``WALLET_PORTAL_ROUTES``).
WALLET_PORTAL_ROUTES = freeze_routes(
    {
        "getMe": {"method": "GET", "path": f"{_BASE}/me", "idempotencyKey": False},
        "getBalances": {"method": "GET", "path": f"{_BASE}/me/balances", "idempotencyKey": False},
        "listWallets": {"method": "GET", "path": f"{_BASE}/me/wallets", "idempotencyKey": False},
        "getLimits": {
            "method": "GET",
            "path": f"{_BASE}/me/limits",
            "idempotencyKey": False,
            "query": ["operationType", "currency"],
            "rules": _rules(
                operationType=_rule(pattern=re.compile(r"^[A-Za-z0-9_]{1,32}$")),
                currency=_CURRENCY,
            ),
        },
        "getKycLevel": {"method": "GET", "path": f"{_BASE}/me/kyc-level", "idempotencyKey": False},
        # Operations and receipts
        "listOperations": {
            "method": "GET",
            "path": f"{_BASE}/me/operations",
            "idempotencyKey": False,
            "query": [
                "operationType",
                "createdFrom",
                "createdTo",
                "search",
                "statuses",
                "walletAccountId",
                "status",
                "limit",
                "cursor",
            ],
            "rules": _rules(
                operationType=_rule(pattern=re.compile(r"^[A-Z0-9_]{3,64}$")),
                createdFrom=_rule(pattern=re.compile(_DATE)),
                createdTo=_rule(pattern=re.compile(_DATE)),
                search=_text(140),
                statuses=_rule(list=_rule(max=12, pattern=_STATUS)),
                walletAccountId=_UUID,
                status=_rule(pattern=_STATUS),
                limit=_rule(int=_rule(min=1, max=100)),
                cursor=_text(512),
            ),
        },
        "getOperation": {
            "method": "GET",
            "path": f"{_BASE}/me/operations/:operationId",
            "idempotencyKey": False,
        },
        "getOperationReceipt": {
            "method": "GET",
            "path": f"{_BASE}/me/operations/:operationId/receipt",
            "idempotencyKey": False,
        },
        # Card top-up into my own wallet (3-D Secure)
        "startCardTopup": {
            "method": "POST",
            "path": f"{_BASE}/me/topups/card",
            "idempotencyKey": True,
            "required": ["creditWalletAccountId", "amount", "currency"],
            "optional": [
                "fundingCardId",
                "returnUrl",
                "buyer",
                "billingAddress",
                "shippingAddress",
            ],
            "passThrough": ["buyer", "billingAddress", "shippingAddress"],
            "rules": _rules(
                creditWalletAccountId=_UUID,
                currency=_CURRENCY,
                fundingCardId=_UUID,
                returnUrl=_text(2048),
            ),
        },
        "getTopup": {
            "method": "GET",
            "path": f"{_BASE}/me/topups/:operationId",
            "idempotencyKey": False,
        },
        # Wallet-to-wallet transfer
        "quoteW2W": {
            "method": "POST",
            "path": f"{_BASE}/me/transfers/w2w/quote",
            "idempotencyKey": False,
            "required": ["sourceWalletAccountId", "amount", "currency"],
            "optional": [
                "easyAddressResolutionId",
                "destinationWalletNo",
                "destinationPhone",
                "paymentPurpose",
            ],
            "rules": _TRANSFER_FIELDS,
        },
        "initiateW2W": {
            "method": "POST",
            "path": f"{_BASE}/me/transfers/w2w",
            "idempotencyKey": True,
            "required": ["sourceWalletAccountId", "amount", "currency"],
            "optional": [
                "easyAddressResolutionId",
                "destinationWalletNo",
                "destinationPhone",
                "paymentPurpose",
                "scheduleVersionId",
                "feeQuoteToken",
                "locale",
            ],
            "rules": _TRANSFER_FIELDS,
        },
        "completeW2W": {
            "method": "POST",
            "path": f"{_BASE}/me/transfers/w2w/:operationId/complete",
            "idempotencyKey": True,
            "required": ["integrityHash", "nonce"],
            "optional": ["otpCode", "trustedActionToken"],
            "rules": _rules(
                integrityHash=_text(128),
                nonce=_text(64),
                otpCode=_text(16),
                trustedActionToken=_text(2048),
            ),
        },
        # Step-up of a money operation: wallet password + a code bound to the
        # operation (PASSWORD_AND_ACTION_OTP) → a single-use trustedActionToken.
        "startOperationStepUp": {
            "method": "POST",
            "path": f"{_BASE}/me/operations/:operationId/step-up",
            "idempotencyKey": True,
            "idempotencyKeyPattern": re.compile(WALLET_PORTAL_ACTION_KEY_PATTERN),
            "required": ["password"],
            "optional": ["locale"],
            "rules": _rules(password=_rule(min=1, max=256), locale=_text(8)),
        },
        "verifyOperationStepUp": {
            "method": "POST",
            "path": f"{_BASE}/me/operations/:operationId/step-up/verify",
            "idempotencyKey": False,
            "required": ["challengeId", "code"],
            "rules": _rules(
                challengeId=_UUID,
                code=_rule(pattern=re.compile(WALLET_PORTAL_ACTION_CODE_PATTERN)),
            ),
        },
        # Instant discount offer for a merchant DYNAMIC QR (a printed static QR is
        # refused); the quoteId goes to payQr as priceQuoteId.
        "priceQrPay": {
            "method": "POST",
            "path": f"{_BASE}/me/qr/pay/price",
            "idempotencyKey": False,
            "required": ["payload", "sourceWalletAccountId"],
            "rules": _rules(payload=_text(2048), sourceWalletAccountId=_UUID),
        },
        # Pay a scanned QR
        "payQr": {
            "method": "POST",
            "path": f"{_BASE}/me/qr/pay",
            "idempotencyKey": True,
            "required": ["payload", "sourceWalletAccountId"],
            # ``amount`` only for a static QR; a dynamic QR carries its own.
            "optional": ["amount", "locale", "priceQuoteId"],
            "rules": _rules(
                payload=_text(2048),
                sourceWalletAccountId=_UUID,
                locale=_text(8),
                priceQuoteId=_text(128),
            ),
        },
        "completeQrPay": {
            "method": "POST",
            "path": f"{_BASE}/me/qr/pay/:qrId/complete",
            "idempotencyKey": True,
            "required": ["operationId", "integrityHash", "nonce"],
            "optional": ["otpCode", "trustedActionToken"],
            "rules": _rules(
                operationId=_UUID,
                integrityHash=_text(256),
                nonce=_text(128),
                otpCode=_text(16),
                trustedActionToken=_text(2048),
            ),
        },
        # Payment code shown at the till (customer-presented)
        "mintPaymentCode": {
            "method": "POST",
            "path": f"{_BASE}/me/payment-code",
            "idempotencyKey": False,
            "required": ["currency"],
            "rules": _rules(currency=_CURRENCY),
        },
        "revokePaymentCode": {
            "method": "DELETE",
            "path": f"{_BASE}/me/payment-code",
            "idempotencyKey": False,
        },
        # Loyalty, cashback, tier
        "listLoyaltyPrograms": {
            "method": "GET",
            "path": f"{_BASE}/me/loyalty/programs",
            "idempotencyKey": False,
        },
        "getLoyaltyBalance": {
            "method": "GET",
            "path": f"{_BASE}/me/loyalty/balance",
            "idempotencyKey": False,
            "query": ["loyaltyProgramId", "lotLimit"],
            "requiredQuery": ["loyaltyProgramId"],
            "rules": _rules(loyaltyProgramId=_UUID, lotLimit=_rule(int=_rule(min=1, max=500))),
        },
        "getLoyaltyHistory": {
            "method": "GET",
            "path": f"{_BASE}/me/loyalty/history",
            "idempotencyKey": False,
            "query": ["loyaltyProgramId", "limit"],
            "requiredQuery": ["loyaltyProgramId"],
            "rules": _rules(loyaltyProgramId=_UUID, limit=_rule(int=_rule(min=1, max=200))),
        },
        "redeemLoyaltyPoints": {
            # The idempotency key travels in the body (``idempotencyKey``), not as a header.
            "method": "POST",
            "path": f"{_BASE}/me/loyalty/redeem",
            "idempotencyKey": False,
            "required": ["loyaltyProgramId", "walletAccountId", "points", "idempotencyKey"],
            "rules": _rules(
                loyaltyProgramId=_UUID,
                walletAccountId=_UUID,
                points=_rule(pattern=re.compile(r"^\d{1,19}$")),
                idempotencyKey=_rule(
                    min=WALLET_PORTAL_REDEEM_KEY_MIN, max=WALLET_PORTAL_REDEEM_KEY_MAX
                ),
            ),
        },
        "getCashback": {
            "method": "GET",
            "path": f"{_BASE}/me/cashback",
            "idempotencyKey": False,
            "query": ["limit"],
            "rules": _rules(limit=_rule(int=_rule(min=1))),
        },
        "getTier": {"method": "GET", "path": f"{_BASE}/me/tier", "idempotencyKey": False},
        # Phone verification of the session's identity (always by SMS). Needed
        # before the platform moves codes to SMS: an unverified phone cannot
        # receive them.
        "startPhoneVerification": {
            "method": "POST",
            "path": f"{_BASE}/me/phone-verification/start",
            "idempotencyKey": False,
            "idempotencyKeyOptional": True,
            "idempotencyKeyPattern": re.compile(WALLET_PORTAL_PHONE_VERIFICATION_KEY_PATTERN),
            "optional": ["locale"],
            "rules": _rules(locale=_rule(pattern=re.compile(WALLET_LOCALE_PATTERN))),
        },
        "completePhoneVerification": {
            "method": "POST",
            "path": f"{_BASE}/me/phone-verification/complete",
            "idempotencyKey": False,
            "required": ["challengeId", "code"],
            "rules": _rules(challengeId=_UUID, code=_rule(pattern=re.compile(r"^\d{4,10}$"))),
        },
        # Wallet e-mail change (the address codes go to): wallet password + a
        # code to the current address, then a code to the new address.
        # Completion answers ``reauthRequired: true``: the platform ends the
        # customer's sessions.
        "startEmailChange": {
            "method": "POST",
            "path": f"{_BASE}/auth/email-change",
            "idempotencyKey": True,
            "idempotencyKeyPattern": re.compile(WALLET_PORTAL_CONTACT_CHANGE_KEY_PATTERN),
            "required": ["newEmail", "password"],
            "optional": ["locale"],
            "rules": _rules(
                newEmail=_rule(max=160, pattern=re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")),
                password=_rule(min=1, max=256),
                locale=_text(8),
            ),
        },
        "getEmailChange": {
            "method": "GET",
            "path": f"{_BASE}/auth/email-change/:changeId",
            "idempotencyKey": False,
        },
        "resendEmailChange": {
            "method": "POST",
            "path": f"{_BASE}/auth/email-change/:changeId/resend",
            "idempotencyKey": False,
            "optional": ["locale"],
            "rules": _rules(locale=_text(8)),
        },
        "verifyCurrentEmailChange": {
            "method": "POST",
            "path": f"{_BASE}/auth/email-change/:changeId/current",
            "idempotencyKey": False,
            "required": ["code"],
            "optional": ["locale"],
            "rules": _rules(
                code=_rule(pattern=re.compile(WALLET_PORTAL_CONTACT_CODE_PATTERN)), locale=_text(8)
            ),
        },
        "completeEmailChange": {
            "method": "POST",
            "path": f"{_BASE}/auth/email-change/:changeId/complete",
            "idempotencyKey": False,
            "required": ["code"],
            "optional": ["locale"],
            "rules": _rules(
                code=_rule(pattern=re.compile(WALLET_PORTAL_CONTACT_CODE_PATTERN)), locale=_text(8)
            ),
        },
    }
)
