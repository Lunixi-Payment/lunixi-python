"""Refund to wallet: the signed refund and the read-only eligibility check (mirrors node/test/refund-to-wallet.test.js)."""

from __future__ import annotations

import json

import pytest

from lunixi import (
    REFUND_TO_WALLET_ELIGIBILITY_FIELDS,
    REFUND_TO_WALLET_FIELDS,
    WALLET_PARTIAL_REFUND_UNSUPPORTED,
    RefundToWalletEligibilityReason,
    RefundToWalletMatchStrength,
)
from lunixi.errors import ConfigurationError

from .support.recording_transport import envelope, json_response
from .test_payments_cards_marketplace import assert_signed

INTENT = "pi_01HZX"


def test_the_field_lists_and_values_match_the_gateway():
    assert REFUND_TO_WALLET_FIELDS == ("amount", "reason", "programId", "customerId")
    assert REFUND_TO_WALLET_ELIGIBILITY_FIELDS == ("customerId", "programId")
    assert RefundToWalletMatchStrength.STRONG == "STRONG"
    assert (
        RefundToWalletEligibilityReason.WALLET_REQUIRES_LIVE_PAYMENT
        == "WALLET_REQUIRES_LIVE_PAYMENT"
    )
    assert WALLET_PARTIAL_REFUND_UNSUPPORTED == "payment.refund.wallet_partial_unsupported"


def test_refund_to_wallet_is_signed_with_the_key_and_the_given_fields(
    client_factory, test_key_pair
):
    _, public_key = test_key_pair
    transport, client = client_factory(
        json_response(envelope({"id": INTENT, "status": "REFUNDED"})),
        json_response(envelope({"id": INTENT, "status": "REFUNDED"})),
    )
    client.payments().refund_to_wallet(
        INTENT,
        amount="1500",
        reason="store credit",
        program_id="wp_1",
        customer_id="cust_10241",
        idempotency_key="rtw-order-1",
    )
    request = transport.last
    assert request.method == "POST"
    assert request.path == f"/api/v1/payments/{INTENT}/refund-to-wallet"
    assert json.loads(request.body) == {
        "amount": "1500",
        "reason": "store credit",
        "programId": "wp_1",
        "customerId": "cust_10241",
    }
    assert request.header("Idempotency-Key") == "rtw-order-1"
    assert_signed(request, public_key)
    client.payments().refund_to_wallet(INTENT, idempotency_key="rtw-order-2")
    assert transport.last.body is None, "no amount: the remaining refundable amount, no body"
    assert_signed(transport.last, public_key)


def test_eligibility_posts_the_customer_id_without_a_key(client_factory, test_key_pair):
    _, public_key = test_key_pair
    answer = {
        "eligible": True,
        "matchedBy": "CUSTOMER_ID",
        "matchStrength": "STRONG",
        "maskedTarget": "A*** L***",
        "defaultDestination": "CARD",
        "reason": "MATCHED",
    }
    transport, client = client_factory(
        json_response(envelope(answer)), json_response(envelope(answer))
    )
    result = client.payments().refund_to_wallet_eligibility(INTENT, {"customerId": "cust_10241"})
    assert result["data"]["defaultDestination"] == "CARD"
    request = transport.last
    assert request.method == "POST"
    assert request.path == f"/api/v1/payments/{INTENT}/refund-to-wallet/eligibility"
    assert json.loads(request.body) == {"customerId": "cust_10241"}
    assert request.header("Idempotency-Key") is None
    assert_signed(request, public_key)
    client.payments().refund_to_wallet_eligibility(INTENT)
    assert transport.last.body == "{}", "an empty body is sent (signed)"


@pytest.mark.parametrize(
    "call, message",
    [
        (
            lambda p: p.refund_to_wallet(INTENT, amount="1500", idempotency_key=""),
            "idempotency_key is required",
        ),
        (
            lambda p: p.refund_to_wallet(INTENT, amount="1500", idempotency_key=None),
            "idempotency_key is required",
        ),
        (
            lambda p: p.refund_to_wallet(INTENT, amount=1500, idempotency_key="k"),
            "positive canonical minor-unit",
        ),
        (
            lambda p: p.refund_to_wallet(INTENT, amount="0", idempotency_key="k"),
            "positive canonical minor-unit",
        ),
        (
            lambda p: p.refund_to_wallet(INTENT, amount="15.00", idempotency_key="k"),
            "positive canonical minor-unit",
        ),
        (
            lambda p: p.refund_to_wallet(INTENT, phone="+905551112233", idempotency_key="k"),
            "does not accept phone",
        ),
        (
            lambda p: p.refund_to_wallet(INTENT, {"paymentIntentId": INTENT}, idempotency_key="k"),
            "does not accept paymentIntentId",
        ),
        (
            lambda p: p.refund_to_wallet(INTENT, customer_id="", idempotency_key="k"),
            "customerId must be a non-empty string",
        ),
        (
            lambda p: p.refund_to_wallet(
                INTENT, {"customerId": "a"}, customer_id="b", idempotency_key="k"
            ),
            "customerId is given twice",
        ),
        (lambda p: p.refund_to_wallet("", idempotency_key="k"), "Invalid resource identifier"),
        (lambda p: p.refund_to_wallet_eligibility(INTENT, amount="1500"), "does not accept amount"),
        (
            lambda p: p.refund_to_wallet_eligibility(INTENT, customer_id=" "),
            "customerId must be a non-empty string",
        ),
    ],
)
def test_refund_to_wallet_calls_are_checked_before_sending(client_factory, call, message):
    transport, client = client_factory()
    with pytest.raises(ConfigurationError, match=message):
        call(client.payments())
    assert transport.requests == []
