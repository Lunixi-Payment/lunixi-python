"""Routing pin (``routing``), ``GET /payments/connections``, ``payment.connection.status_changed``
and the subscription routing pin."""

from __future__ import annotations

import json
from urllib.parse import parse_qs, urlsplit

import pytest

from lunixi import (
    DirectMethodPaymentRequest,
    PaymentConnection,
    PaymentConnectionEvents,
    PaymentConnectionStatus,
    PaymentConnectionStatusChanged,
    PaymentMethod,
    RoutingPin,
    RoutingPinErrorCode,
    RoutingPinMismatch,
    RoutingPinMode,
    RoutingPinOutcome,
    RoutingPinResult,
    SplitPaymentRequest,
)
from lunixi.errors import ConfigurationError
from lunixi.payment_links import (
    PAYMENT_LINK_CREATE_ONLY_FIELDS,
    CreatePaymentLinkRequest,
    PaymentLinkUsage,
)
from lunixi.payments import (
    DIRECT_METHOD_PAYMENT_FIELDS,
    PAYMENT_CONNECTION_STATUS_CHANGED_FIELDS,
    ROUTING_PIN_FIELDS,
    SPLIT_PAYMENT_LEG_FIELDS,
    InstallmentOptionsRequest,
    assert_direct_method_payment_payload,
    require_routing_pin,
)
from lunixi.subscriptions import (
    SUBSCRIPTION_ROUTES,
    SUBSCRIPTION_ROUTING_BLOCK_FIELDS,
    SUBSCRIPTION_ROUTING_FIELDS,
    SUBSCRIPTION_ROUTING_PIN_BLOCKED_FIELDS,
    SubscriptionEvents,
    SubscriptionRouting,
    SubscriptionRoutingPinBlocked,
)

from .support.order_details import with_order_details
from .support.recording_transport import envelope, json_response

CREDENTIAL_ID = "8b1f2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d"


def test_values_match_the_contract():
    assert (RoutingPinMode.PREFER, RoutingPinMode.STRICT) == ("PREFER", "STRICT")
    assert (RoutingPinOutcome.APPLIED, RoutingPinOutcome.FALLBACK) == ("APPLIED", "FALLBACK")
    assert RoutingPinErrorCode.PIN_NOT_ELIGIBLE == "payment.routing.pin_not_eligible"
    assert RoutingPinErrorCode.INSTALLMENT_QUOTE_PIN_MISMATCH == "installment.quote.pin_mismatch"
    assert RoutingPinErrorCode.PIN_VIOLATION == "payment.routing.pin_violation"
    assert (
        RoutingPinMismatch.PROVIDER_CREDENTIAL,
        RoutingPinMismatch.BLOCK_PROVIDER,
        RoutingPinMismatch.PAYMENT_METHOD,
        RoutingPinMismatch.ENVIRONMENT,
    ) == ("PROVIDER_CREDENTIAL", "BLOCK_PROVIDER", "PAYMENT_METHOD", "ENVIRONMENT")
    assert PaymentConnectionEvents.STATUS_CHANGED == "payment.connection.status_changed"
    assert PaymentConnectionStatus.DELETED == "DELETED"
    assert PAYMENT_CONNECTION_STATUS_CHANGED_FIELDS == (
        "credentialId",
        "merchantId",
        "providerCode",
        "displayName",
        "environment",
        "status",
        "previousStatus",
    )
    assert PAYMENT_LINK_CREATE_ONLY_FIELDS == ("environment",)
    assert SubscriptionEvents.ROUTING_PIN_BLOCKED == "subscription.routing_pin_blocked"
    assert SUBSCRIPTION_ROUTING_FIELDS == ("requested", "blocked")
    assert SUBSCRIPTION_ROUTING_BLOCK_FIELDS == ("code", "reason", "at")
    assert SUBSCRIPTION_ROUTING_PIN_BLOCKED_FIELDS == (
        "subscriptionId",
        "invoiceId",
        "routing",
        "code",
        "reason",
        "blockedAt",
    )
    assert (
        SUBSCRIPTION_ROUTES["updateRouting"]["path"]
        == "/api/v1/subscriptions/subscriptions/:subscriptionId/routing"
    )
    assert ROUTING_PIN_FIELDS == ("providerCode", "credentialId", "mode")
    assert "routing" in DIRECT_METHOD_PAYMENT_FIELDS
    assert "routing" in SPLIT_PAYMENT_LEG_FIELDS


@pytest.mark.parametrize(
    "value",
    [
        {},
        {"mode": "STRICT"},
        {"credentialId": "not-a-uuid"},
        {"providerCode": "test_bank", "mode": "ALWAYS"},
        {"providerCode": "test_bank", "extra": "x"},
        "test_bank",
    ],
)
def test_an_invalid_pin_is_refused_locally(value):
    with pytest.raises(ConfigurationError):
        require_routing_pin(value)


def test_a_pin_keeps_only_the_given_fields():
    assert RoutingPin(credential_id=CREDENTIAL_ID, mode=RoutingPinMode.STRICT).to_dict() == {
        "credentialId": CREDENTIAL_ID,
        "mode": "STRICT",
    }


def test_direct_payment_carries_the_pin_and_checks_the_block():
    body = (
        with_order_details(DirectMethodPaymentRequest("1000", "TRY", "order-1"), "1000")
        .with_card({"cardUserKey": "u", "cardToken": "t"})
        .with_routing({"providerCode": "test_bank", "mode": "STRICT"})
        .to_dict()
    )
    assert body["routing"] == {"providerCode": "test_bank", "mode": "STRICT"}
    with pytest.raises(ConfigurationError):
        (
            with_order_details(DirectMethodPaymentRequest("1000", "TRY", "order-1"), "1000")
            .with_method_fields(
                PaymentMethod.MOBILE_BILLING, "mobile_provider", {"gsmNumber": "+905321234567"}
            )
            .with_routing({"providerCode": "other_provider"})
            .to_dict()
        )
    with pytest.raises(ConfigurationError):
        (
            with_order_details(DirectMethodPaymentRequest("1000", "TRY", "order-1"), "1000")
            .with_method_fields(PaymentMethod.BANK_TRANSFER, None, {"bankCode": "0062"})
            .with_routing({"credentialId": CREDENTIAL_ID})
            .to_dict()
        )


def test_a_raw_body_with_a_null_pin_is_refused():
    body = (
        with_order_details(DirectMethodPaymentRequest("1000", "TRY", "order-1"), "1000")
        .with_card({"cardUserKey": "u", "cardToken": "t"})
        .to_dict()
    )
    body["routing"] = None
    with pytest.raises(ConfigurationError):
        assert_direct_method_payment_payload(body)


def test_split_leg_pin():
    request = SplitPaymentRequest("1000", "TRY", "owner").add_method_leg(
        PaymentMethod.WALLET, "wallet_provider", "1000", {}, routing={"providerCode": "other"}
    )
    with pytest.raises(ConfigurationError, match=r"legs\[0\]\.routing"):
        request.to_dict()


def test_installment_quote_pin():
    body = InstallmentOptionsRequest(
        "1000", "TRY", routing={"credentialId": CREDENTIAL_ID}
    ).to_dict()
    assert body["routing"] == {"credentialId": CREDENTIAL_ID}


def test_connections_list_is_a_signed_get(client_factory):
    row = {
        "credentialId": CREDENTIAL_ID,
        "providerCode": "test_bank",
        "status": "MAINTENANCE",
        "supports3DS": True,
    }
    transport, client = client_factory(json_response(envelope({"connections": [row]})))
    response = client.payments().connections.list("QR")
    request = transport.last
    assert request.method == "GET"
    assert urlsplit(request.url).path == "/api/v1/payments/connections"
    assert parse_qs(urlsplit(request.url).query) == {"paymentMethod": ["QR_CODE"]}
    assert request.header("X-Signature")
    connections = PaymentConnection.list_from_response(response)
    assert connections[0].status == PaymentConnectionStatus.MAINTENANCE
    assert connections[0].supports_3ds is True


def test_routing_result_passes_an_unknown_reason_through():
    result = RoutingPinResult.from_response(
        {
            "data": {
                "routing": {
                    "requested": {"providerCode": "p"},
                    "outcome": "FALLBACK",
                    "reason": "NEW_REASON",
                }
            }
        }
    )
    assert (
        result is not None
        and result.outcome == RoutingPinOutcome.FALLBACK
        and result.reason == "NEW_REASON"
    )
    assert RoutingPinResult.from_response({"data": {"paymentId": "p"}}) is None


def test_status_changed_event():
    change = PaymentConnectionStatusChanged.from_event(
        PaymentConnectionEvents.STATUS_CHANGED,
        json.loads(
            '{"credentialId": "%s", "providerCode": "p", "status": "INACTIVE"}' % CREDENTIAL_ID
        ),
    )
    assert change.status == PaymentConnectionStatus.INACTIVE
    with pytest.raises(ConfigurationError):
        PaymentConnectionStatusChanged.from_event("payment.captured", {})
    deleted = PaymentConnectionStatusChanged.from_event(
        PaymentConnectionEvents.STATUS_CHANGED,
        {
            "credentialId": CREDENTIAL_ID,
            "merchantId": "m-1",
            "providerCode": "p",
            "displayName": "Next day",
            "environment": "LIVE",
            "status": "DELETED",
            "previousStatus": "ACTIVE",
        },
    )
    assert (deleted.status, deleted.previous_status, deleted.merchant_id) == (
        "DELETED",
        "ACTIVE",
        "m-1",
    )
    assert (deleted.display_name, deleted.environment) == ("Next day", "LIVE")


def test_installment_quote_routing_without_outcome():
    result = RoutingPinResult.from_response(
        {
            "data": {
                "binding": False,
                "routing": {
                    "requested": {
                        "providerCode": None,
                        "credentialId": CREDENTIAL_ID,
                        "mode": "STRICT",
                    },
                    "outcome": None,
                    "reason": "MAINTENANCE",
                },
            }
        }
    )
    assert result is not None and result.outcome == "" and result.reason == "MAINTENANCE"


def test_payment_link_pin_is_in_checkout(client_factory):
    request = (
        CreatePaymentLinkRequest.fixed(PaymentLinkUsage.SINGLE_USE, "1000", "TRY", "Order")
        .with_routing({"credentialId": CREDENTIAL_ID})
        .with_checkout(require_three_ds=True)
    )
    body = request.to_dict()
    assert "routing" not in body
    assert body["checkout"] == {
        "requireThreeDs": True,
        "paymentMethods": [],
        "routing": {"credentialId": CREDENTIAL_ID},
    }
    transport, client = client_factory(json_response(envelope({"id": "link-1"})))
    client.payment_links().update(
        "link-1",
        1,
        {"checkout": {"paymentMethods": [], "routing": {"credentialId": CREDENTIAL_ID}}},
    )
    assert json.loads(transport.last.body)["checkout"]["routing"] == {"credentialId": CREDENTIAL_ID}
    with pytest.raises(ConfigurationError):
        client.payment_links().update("link-1", 1, {"routing": {"credentialId": CREDENTIAL_ID}})
    with pytest.raises(ConfigurationError):
        client.payment_links().update("link-1", 1, {"checkout": {"routing": {"mode": "STRICT"}}})


def test_subscription_update_routing(client_factory):
    answer = {
        "id": "sub_1",
        "status": "PAST_DUE",
        "routing": {
            "requested": {"providerCode": None, "credentialId": CREDENTIAL_ID, "mode": "STRICT"},
            "blocked": {
                "code": "payment.routing.pin_not_eligible",
                "reason": "TWO_D_NOT_SUPPORTED",
                "at": "2026-11-25T10:00:00.000Z",
            },
        },
    }
    transport, client = client_factory(
        json_response(envelope(answer)), json_response(envelope(answer))
    )
    subscription = client.subscriptions().update_routing(
        "sub_1", RoutingPin(credential_id=CREDENTIAL_ID, mode="STRICT"), reason="new account"
    )
    first = transport.requests[-1]
    client.subscriptions().update_routing("sub_1", None)
    assert first.method == "POST"
    assert urlsplit(first.url).path == "/api/v1/subscriptions/subscriptions/sub_1/routing"
    assert json.loads(first.body) == {
        "routing": {"credentialId": CREDENTIAL_ID, "mode": "STRICT"},
        "reason": "new account",
    }
    assert json.loads(transport.last.body) == {"routing": None}
    routing = SubscriptionRouting.from_subscription(subscription)
    assert (
        routing is not None
        and routing.blocked
        and routing.block_code == "payment.routing.pin_not_eligible"
    )
    assert routing.requested == {"credentialId": CREDENTIAL_ID, "mode": "STRICT"}
    with pytest.raises(ConfigurationError):
        client.subscriptions().update_routing("sub_1", {"mode": "STRICT"})
    with pytest.raises(ConfigurationError):
        client.subscriptions().update_routing("sub_1", None, reason="x" * 501)
    blocked = SubscriptionRoutingPinBlocked.from_event(
        SubscriptionEvents.ROUTING_PIN_BLOCKED,
        {
            "subscriptionId": "sub_1",
            "invoiceId": "inv_1",
            "routing": answer["routing"]["requested"],
            "code": "payment.routing.pin_not_eligible",
            "reason": None,
            "blockedAt": "2026-11-25T10:00:00.000Z",
        },
    )
    assert (
        blocked.invoice_id == "inv_1"
        and blocked.reason is None
        and blocked.routing["mode"] == "STRICT"
    )
