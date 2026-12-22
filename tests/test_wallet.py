"""Wallet: routes, signed bodies, Idempotency-Key rules and local refusals against WALLET_ROUTES."""

from __future__ import annotations

import pytest

from lunixi import BinaryResponse
from lunixi.errors import ApiError, ConfigurationError
from lunixi.http.transport import HttpResponse
from lunixi.wallet import (
    WALLET_BASKET_ITEM_FIELDS,
    WALLET_BULK_INSUFFICIENT_FUNDS_DETAIL_FIELDS,
    WALLET_IDEMPOTENCY_KEY_MAX,
    WALLET_ROUTES,
    WalletAccountType,
    WalletBasketErrorCode,
    WalletBasketUnit,
    WalletBulkTargetType,
    WalletCardFeeStatus,
    WalletFeeCardEntryMode,
    WalletFeeErrorCode,
    WalletFeeOperationType,
    WalletFeeRail,
    WalletFeeReason,
    WalletFeeResultKind,
    WalletFeeSpendRegion,
    WalletInitiationChannel,
    WalletOperationType,
    WalletQrType,
    is_wallet_fee_requote_error,
    is_wallet_fee_requote_required,
    wallet_fee_refund_movement,
)

from .support.recording_transport import envelope, json_response
from .support.wire import assert_signed, body_of, path_of, query_of

PROGRAM = "8a5c2f3e-1b4d-4c6e-9f70-112233445566"
END_USER = "0b1c2d3e-4f50-4617-8899-aabbccddeeff"
ACCOUNT = "5e6f7081-92a3-44b5-8c6d-7e8f90a1b2c3"
OPERATION = "c0ffee00-1234-4567-89ab-cdef01234567"
KEY = "wallet-op-0001"


def ok(data=None, status=200):
    return json_response(envelope(data if data is not None else {}), status)


def test_create_end_user_is_signed_and_keyed(client_factory, test_key_pair):
    transport, client = client_factory(ok({"endUserId": END_USER}, 201))
    result = client.wallet().end_users.create(
        program_id=PROGRAM,
        account_type=WalletAccountType.PERSONAL,
        phone="+905550000000",
        display_name="Test User",
        idempotency_key=KEY,
    )
    request = transport.last
    assert result == {"endUserId": END_USER}
    assert (request.method, path_of(request)) == ("POST", "/api/v1/wallet/end-users")
    assert body_of(request) == {
        "programId": PROGRAM,
        "accountType": "PERSONAL",
        "phone": "+905550000000",
        "displayName": "Test User",
    }
    assert request.header("Idempotency-Key") == KEY
    assert_signed(request, test_key_pair[1])


def test_business_end_user_without_phone_cancel_and_operation_lookup(client_factory):
    cancelled = {
        "operationId": OPERATION,
        "status": "FAILED",
        "failureCode": "WALLET_TRANSFER_CANCELLED",
    }
    transport, client = client_factory(
        ok({"endUserId": END_USER}, 201), ok(cancelled), ok({"operations": [], "nextCursor": None})
    )
    wallet = client.wallet()
    wallet.end_users.create(
        program_id=PROGRAM,
        account_type=WalletAccountType.BUSINESS,
        external_customer_id="biz-1",
        idempotency_key=KEY,
    )
    assert wallet.transfers.cancel_w2w(OPERATION, end_user_id=END_USER) == cancelled
    wallet.operations.list(
        createdFrom="2026-12-22T00:00:00Z",
        orderRefPrefix="TABLE-12-",
        idempotencyKey="ord-1",
    )
    create, cancel, lookup = transport.requests[-3:]
    assert body_of(create) == {
        "programId": PROGRAM,
        "accountType": "BUSINESS",
        "externalCustomerId": "biz-1",
    }
    assert (cancel.method, path_of(cancel)) == (
        "POST",
        f"/api/v1/wallet/transfers/w2w/{OPERATION}/cancel",
    )
    assert cancel.header("Idempotency-Key") is None
    assert body_of(cancel) == {"endUserId": END_USER}
    assert query_of(lookup) == {
        "createdFrom": ["2026-12-22T00:00:00Z"],
        "orderRefPrefix": ["TABLE-12-"],
        "idempotencyKey": ["ord-1"],
    }
    with pytest.raises(ConfigurationError, match="requires externalCustomerId for a BUSINESS"):
        wallet.end_users.create(
            program_id=PROGRAM, account_type=WalletAccountType.BUSINESS, idempotency_key=KEY
        )


def test_reads_are_signed_too(client_factory, test_key_pair):
    transport, client = client_factory(ok({"ok": True}))
    client.wallet().ping()
    assert (transport.last.method, path_of(transport.last)) == ("GET", "/api/v1/wallet/ping")
    assert_signed(transport.last, test_key_pair[1])


def test_a_keyed_route_without_a_key_is_refused_before_sending(client_factory):
    transport, client = client_factory()
    with pytest.raises(ConfigurationError, match="Idempotency-Key is required"):
        client.wallet().end_users.create(
            {"programId": PROGRAM, "accountType": "PERSONAL", "phone": "+905550000000"}
        )
    with pytest.raises(ConfigurationError, match="Idempotency-Key"):
        client.wallet().wallets.create_account(
            "w-1", "TRY", idempotency_key="x" * (WALLET_IDEMPOTENCY_KEY_MAX + 1)
        )
    assert transport.requests == []


@pytest.mark.parametrize(
    "body, message",
    [
        ({"programId": PROGRAM, "accountType": "PERSONAL"}, "requires phone"),
        (
            {"programId": PROGRAM, "accountType": "PERSONAL", "phone": "1", "merchantId": "m"},
            "does not accept merchantId",
        ),
    ],
)
def test_unknown_and_missing_fields_are_refused(client_factory, body, message):
    transport, client = client_factory()
    with pytest.raises(ConfigurationError, match=message):
        client.wallet().end_users.create(body, idempotency_key=KEY)
    assert transport.requests == []


@pytest.mark.parametrize("amount", [12550, "125.50", "-1", "", "1" * 19, 1.5])
def test_an_amount_must_be_a_digit_string(client_factory, amount):
    transport, client = client_factory()
    with pytest.raises(ConfigurationError):
        client.wallet().fees.quote(
            program_id=PROGRAM, operation_type="W2W", currency="TRY", amount=amount
        )
    assert transport.requests == []


def test_complete_puts_the_operation_id_in_the_body(client_factory):
    transport, client = client_factory(ok({"status": "COMPLETED"}))
    client.wallet().transfers.complete_w2w(
        OPERATION,
        {"endUserId": END_USER, "integrityHash": "h", "nonce": "n", "otpCode": "123456"},
        idempotency_key=KEY,
    )
    request = transport.last
    assert path_of(request) == f"/api/v1/wallet/transfers/w2w/{OPERATION}/complete"
    assert body_of(request) == {
        "endUserId": END_USER,
        "integrityHash": "h",
        "nonce": "n",
        "otpCode": "123456",
        "operationId": OPERATION,
    }
    with pytest.raises(ConfigurationError, match="must match"):
        client.wallet().withdrawals.complete(
            OPERATION,
            end_user_id=END_USER,
            operationId="other",
            integrity_hash="h",
            nonce="n",
            idempotency_key=KEY,
        )


def test_initiate_iban_transfer_body(client_factory):
    transport, client = client_factory(ok({"operationId": OPERATION}, 201))
    client.wallet().transfers.initiate_w2_iban(
        end_user_id=END_USER,
        source_wallet_account_id=ACCOUNT,
        beneficiary_name="Test Receiver",
        iban="TR000000000000000000000000",
        amount="150000",
        currency="TRY",
        idempotency_key=KEY,
    )
    assert path_of(transport.last) == "/api/v1/wallet/transfers/w2iban"
    assert body_of(transport.last)["amount"] == "150000"
    assert transport.last.header("Idempotency-Key") == KEY


def test_a_route_without_a_key_sends_none(client_factory):
    transport, client = client_factory(ok({"feeTotal": "100"}))
    client.wallet().fees.quote(program_id=PROGRAM, operation_type="W2W", currency="TRY", amount="1")
    assert transport.last.header("Idempotency-Key") is None


def test_operations_list_reads_the_wallet_page_shape(client_factory):
    transport, client = client_factory(
        ok({"operations": [{"operationId": OPERATION}], "nextCursor": "c2"})
    )
    page = client.wallet().operations.list(end_user_id=END_USER, limit=20)
    assert page.items == [{"operationId": OPERATION}]
    assert page.next_cursor == "c2"
    assert page.has_more is True
    assert query_of(transport.last) == {"endUserId": [END_USER], "limit": ["20"]}
    assert path_of(transport.last) == "/api/v1/wallet/operations"


def test_an_unknown_filter_is_refused(client_factory):
    transport, client = client_factory()
    with pytest.raises(ConfigurationError, match="filter"):
        client.wallet().end_users.list(environment="LIVE")
    assert transport.requests == []


def test_iterate_follows_the_cursor(client_factory):
    transport, client = client_factory(
        ok({"items": [{"id": 1}], "nextCursor": "c2"}),
        ok({"items": [{"id": 2}], "nextCursor": None}),
    )
    assert [row["id"] for row in client.wallet().qr.iterate(program_id=PROGRAM)] == [1, 2]
    assert query_of(transport.requests[-1])["cursor"] == ["c2"]


def test_bulk_payout_items_are_checked_row_by_row(client_factory):
    transport, client = client_factory(ok({"batchId": "b-1"}, 201))
    item = {"targetType": WalletBulkTargetType.WALLET, "targetRef": "W-1", "amount": "500"}
    client.wallet().bulk_payouts.create(
        program_id=PROGRAM,
        source_wallet_account_id=ACCOUNT,
        currency="TRY",
        items=[item],
        idempotency_key=KEY,
    )
    assert body_of(transport.last)["items"] == [item]
    with pytest.raises(ConfigurationError, match=r"items\[0\] does not accept iban"):
        client.wallet().bulk_payouts.create(
            program_id=PROGRAM,
            source_wallet_account_id=ACCOUNT,
            currency="TRY",
            items=[{**item, "iban": "TR00"}],
            idempotency_key=KEY,
        )
    with pytest.raises(ConfigurationError, match="digit string"):
        client.wallet().bulk_payouts.create(
            program_id=PROGRAM,
            source_wallet_account_id=ACCOUNT,
            currency="TRY",
            items=[{**item, "amount": 500}],
            idempotency_key=KEY,
        )


def test_bulk_payout_approve_defaults_to_true(client_factory):
    transport, client = client_factory(ok({"status": "APPROVED"}))
    client.wallet().bulk_payouts.approve("b-1")
    assert body_of(transport.last) == {"approve": True}
    assert transport.last.header("Idempotency-Key") is None


def test_qr_image_is_bytes(client_factory, test_key_pair):
    svg = b"<svg xmlns='http://www.w3.org/2000/svg'/>"
    transport, client = client_factory(HttpResponse(200, {"content-type": "image/svg+xml"}, svg))
    image = client.wallet().qr.image("qr-1", format="svg", scale=4)
    assert isinstance(image, BinaryResponse)
    assert image.content == svg and image.content_type == "image/svg+xml"
    assert path_of(transport.last) == "/api/v1/wallet/qr/qr-1/image"
    assert query_of(transport.last) == {"format": ["svg"], "scale": ["4"]}
    assert "image/svg+xml" in transport.last.header("Accept")
    assert_signed(transport.last, test_key_pair[1])
    with pytest.raises(ConfigurationError, match="format"):
        client.wallet().qr.image("qr-1", format="gif")
    with pytest.raises(ConfigurationError, match="scale"):
        client.wallet().qr.image("qr-1", scale=21)


def test_path_ids_are_required_and_encoded(client_factory):
    transport, client = client_factory(ok({"endUserId": "a/b"}))
    client.wallet().end_users.get("a/b")
    assert transport.last.url.endswith("/api/v1/wallet/end-users/a%2Fb")
    with pytest.raises(ConfigurationError, match="endUserId is required"):
        client.wallet().end_users.get(" ")


def test_every_route_is_reached_by_a_method():
    import inspect

    from lunixi.wallet import client as wallet_client

    source = inspect.getsource(wallet_client)
    for name in WALLET_ROUTES:
        assert f'"{name}"' in source, name


IBAN_REQUEST = {
    "endUserId": END_USER,
    "sourceWalletAccountId": ACCOUNT,
    "beneficiaryName": "Test Receiver",
    "iban": "TR330006100519786457841326",
    "amount": "50000",
    "currency": "TRY",
}


def test_fee_quote_takes_the_customer_and_initiate_takes_the_signed_quote_back(client_factory):
    quote = {
        "feeAmount": "250",
        "taxTotal": "0",
        "totalCharge": "250",
        "clamp": None,
        "appliedRuleKey": "r-1",
        "appliedRuleName": "First 3 transfers free",
        "resultKind": "ALLOWANCE",
        "tariffFee": "250",
        "feeQuoteToken": "signed.quote",
        "allowance": {
            "unit": "COUNT",
            "period": "MONTH",
            "limit": "3",
            "remaining": "2",
            "partial": False,
        },
    }
    transport, client = client_factory(
        ok(quote), ok({"operationId": OPERATION}, 201), ok({"operationId": OPERATION}, 201)
    )
    wallet = client.wallet()
    answer = wallet.fees.quote(
        {
            "programId": PROGRAM,
            "operationType": WalletFeeOperationType.W2IBAN_WITHDRAW,
            "currency": "TRY",
            "amount": "50000",
            "endUserId": END_USER,
            "rail": WalletFeeRail.FAST,
            "recipientType": "PERSONAL",
            "merchantEndUserId": ACCOUNT,
        }
    )
    assert answer == quote
    assert body_of(transport.last)["rail"] == "FAST"
    wallet.transfers.initiate_w2_iban(
        {**IBAN_REQUEST, "feeQuoteToken": answer["feeQuoteToken"]}, idempotency_key=KEY
    )
    assert body_of(transport.last)["feeQuoteToken"] == "signed.quote"
    wallet.withdrawals.initiate(
        {**IBAN_REQUEST, "feeQuoteToken": "signed.quote"}, idempotency_key=KEY
    )
    assert body_of(transport.last)["feeQuoteToken"] == "signed.quote"


def test_a_card_spending_quote_carries_the_merchant_code_spend_region_and_card_entry_mode(
    client_factory,
):
    transport, client = client_factory(
        ok({"feeAmount": "150", "taxTotal": "0", "totalCharge": "150"})
    )
    client.wallet().fees.quote(
        program_id=PROGRAM,
        operation_type=WalletFeeOperationType.CARD_AUTH,
        currency="TRY",
        amount="50000",
        merchant_code="5411",
        spend_region=WalletFeeSpendRegion.INTERNATIONAL,
        card_entry_mode=WalletFeeCardEntryMode.CONTACTLESS,
    )
    body = body_of(transport.last)
    assert body["operationType"] == "CARD_AUTH"
    assert body["merchantCode"] == "5411"
    assert body["spendRegion"] == "INTERNATIONAL"
    assert body["cardEntryMode"] == "CONTACTLESS"
    for field in ("merchantCode", "spendRegion", "cardEntryMode"):
        assert field in WALLET_ROUTES["quoteFees"]["optional"]
    assert WalletFeeSpendRegion.ALL == ("DOMESTIC", "INTERNATIONAL")
    assert WalletFeeCardEntryMode.ALL == ("CONTACTLESS", "CHIP", "ECOMMERCE", "OTHER")


def test_a_card_top_up_quote_flags_an_amount_the_fee_would_consume(client_factory):
    _, client = client_factory(
        ok({"feeAmount": "500", "taxTotal": "0", "totalCharge": "500", "amountTooLow": True})
    )
    answer = client.wallet().fees.quote(
        program_id=PROGRAM,
        operation_type=WalletFeeOperationType.TOPUP_CARD,
        currency="TRY",
        amount="300",
    )
    assert answer["amountTooLow"] is True
    assert WalletFeeErrorCode.TOPUP_AMOUNT_TOO_LOW == "WALLET_TOPUP_AMOUNT_TOO_LOW"


def test_fee_values_follow_the_gateway():
    assert len(WalletFeeOperationType.ALL) == 15
    assert WalletFeeOperationType.CARD_AUTH in WalletFeeOperationType.ALL
    for value in (
        "CASHOUT_ATM",
        "CASHOUT_QR",
        "TOPUP_TRANSFER",
        "BULK_PAYOUT_WALLET",
        "BULK_PAYOUT_IBAN",
        "CRYPTO_SWAP",
        "CRYPTO_TRANSFER",
    ):
        assert value in WalletFeeOperationType.ALL
    assert WalletOperationType.FEE_GOODWILL_CREDIT == "FEE_GOODWILL_CREDIT"
    assert WalletFeeResultKind.ALL == (
        "NO_TARIFF",
        "TARIFF",
        "OWN_FEE",
        "DISCOUNT",
        "FREE",
        "ALLOWANCE",
    )
    assert WalletFeeReason.ALL == ("NO_FEE", "TARIFF", "OWN_FEE", "DISCOUNT", "FREE", "ALLOWANCE")
    assert len(WalletInitiationChannel.ALL) == 14
    assert WalletFeeErrorCode.BULK_INSUFFICIENT_FUNDS == "WALLET_BULK_INSUFFICIENT_FUNDS"


CHANGED = "quote expired: fee changed since quote — re-quote required"
EXPIRED = "quote expired: fee quote is no longer valid — re-quote required"
VERSION = "quote expired: fee schedule version changed since quote — re-quote required"


@pytest.mark.parametrize(
    "code, message, expected",
    [
        ("WALLET_VALIDATION", CHANGED, True),
        ("WALLET_VALIDATION", EXPIRED, True),
        ("WALLET_VALIDATION", VERSION, True),
        ("WALLET_INTEGRITY_INVALID", "fee quote token invalid", True),
        ("WALLET_VALIDATION", "amount must be positive", False),
        ("WALLET_LIMIT_EXCEEDED", "quote expired: re-quote required", False),
        (None, None, False),
    ],
)
def test_a_changed_fee_asks_for_a_new_quote(code, message, expected):
    assert is_wallet_fee_requote_required(code, message) is expected


def test_a_requote_refusal_is_recognised_from_the_api_error(client_factory):
    _, client = client_factory(
        json_response(
            {"code": "WALLET_VALIDATION", "message": CHANGED},
            400,
        )
    )
    with pytest.raises(ApiError) as caught:
        client.wallet().transfers.initiate_w2_iban(
            {**IBAN_REQUEST, "feeQuoteToken": "signed.quote"}, idempotency_key=KEY
        )
    # The gateway message is not kept; the client records what it recognised.
    assert "quote expired" not in caught.value.message
    assert caught.value.reason == "fee_requote_required"
    assert is_wallet_fee_requote_error(caught.value)


def test_an_ordinary_validation_refusal_is_not_a_requote(client_factory):
    _, client = client_factory(
        json_response({"code": "WALLET_VALIDATION", "message": "amount must be positive"}, 400)
    )
    with pytest.raises(ApiError) as caught:
        client.wallet().transfers.initiate_w2_iban(
            {**IBAN_REQUEST, "feeQuoteToken": "signed.quote"}, idempotency_key=KEY
        )
    assert caught.value.reason is None
    assert not is_wallet_fee_requote_error(caught.value)


def test_card_fee_status_and_fee_refund_purpose():
    assert WalletCardFeeStatus.ALL == ("NONE", "RESERVED", "CHARGED", "RETURNED")
    assert wallet_fee_refund_movement("FEE_REFUND:CASHOUT_ATM") == "CASHOUT_ATM"
    assert wallet_fee_refund_movement("FEE_REFUND:CARD_AUTH") == "CARD_AUTH"
    for purpose in (None, "", "ORDER", "FEE_REFUND:", "FEE_REFUND:x y"):
        assert wallet_fee_refund_movement(purpose) is None


def test_bulk_shortfall_details_are_on_the_api_error(client_factory):
    details = {
        "requiredMinor": "150310",
        "availableMinor": "150000",
        "shortfallMinor": "310",
        "amountMinor": "150000",
        "feeTotalMinor": "300",
        "taxTotalMinor": "10",
        "currency": "TRY",
    }
    assert tuple(details) == WALLET_BULK_INSUFFICIENT_FUNDS_DETAIL_FIELDS
    _, client = client_factory(
        json_response(
            {"code": "WALLET_BULK_INSUFFICIENT_FUNDS", "message": "short", "details": details}, 422
        )
    )
    with pytest.raises(ApiError) as caught:
        client.wallet().bulk_payouts.approve("c0ffee00-1234-4567-89ab-cdef01234568")
    assert caught.value.code == "WALLET_BULK_INSUFFICIENT_FUNDS"
    assert caught.value.response is None
    assert caught.value.details == details


# --- Basket ------------------------------------------------------------------------


COFFEE = {
    "id": "COFFEE-250",
    "name": "Filter Coffee 250 g",
    "price": "3990",
    "category1": "Food",
    "itemType": "PHYSICAL",
    "quantity": "2",
    "unitPrice": "1995",
    "vatRate": "1",
}
SHIPPING = {
    "id": "SHIPPING",
    "name": "Shipping",
    "price": "1000",
    "category1": "Shipping",
    "itemType": "VIRTUAL",
    "unit": "SERVICE",
}
BASKET = [COFFEE, SHIPPING]


def _payment(**extra):
    return {
        "amount": "4990",
        "currency": "TRY",
        "paymentPurpose": "ORDER",
        "buyerWalletNo": "5001234567",
        "basketItems": BASKET,
        **extra,
    }


def test_a_basket_is_sent_with_a_payment_a_collection_and_a_merchant_dynamic_qr(client_factory):
    transport, client = client_factory(ok(), ok(), ok(), ok())
    wallet = client.wallet()
    wallet.payments.request(_payment(orderDescription="2 items"), idempotency_key=KEY)
    assert body_of(transport.last)["basketItems"] == BASKET
    assert body_of(transport.last)["orderDescription"] == "2 items"
    wallet.payments.collect(
        code="123456789012", amount="4990", currency="TRY", basket_items=BASKET, idempotency_key=KEY
    )
    assert body_of(transport.last)["basketItems"] == BASKET
    wallet.qr.create(
        qr_type=WalletQrType.MERCHANT_DYNAMIC,
        currency="TRY",
        amount="4990",
        basket_items=BASKET,
        idempotency_key=KEY,
    )
    assert body_of(transport.last)["basketItems"] == BASKET
    wallet.qr.create(qr_type=WalletQrType.MERCHANT_STATIC, currency="TRY", idempotency_key=KEY)
    assert "basketItems" not in body_of(transport.last)


@pytest.mark.parametrize(
    "body, message",
    [
        ({"basketItems": None}, "requires basketItems"),
        ({"basketItems": []}, "non-empty list"),
        ({"basketItems": [SHIPPING] * 201, "amount": "201000"}, "at most 200"),
        ({"amount": "4991"}, "add up to 4990, not to amount 4991"),
        ({"basketItems": [{**SHIPPING, "insuranceCategory": "TRAVEL"}], "amount": "1000"}, "insur"),
        ({"basketItems": [{**SHIPPING, "category1": ""}], "amount": "1000"}, "category1"),
        ({"basketItems": [{**SHIPPING, "price": 1000}], "amount": "1000"}, "price"),
        ({"basketItems": [{**SHIPPING, "itemType": "SERVICE"}], "amount": "1000"}, "itemType"),
        ({"basketItems": [{**SHIPPING, "unit": "BOX"}], "amount": "1000"}, "unit"),
        ({"basketItems": [{**SHIPPING, "quantity": "0.000"}], "amount": "1000"}, "quantity"),
        ({"basketItems": [{**SHIPPING, "quantity": "1.2345"}], "amount": "1000"}, "quantity"),
        ({"basketItems": [{**SHIPPING, "vatRate": "100.5"}], "amount": "1000"}, "vatRate"),
        ({"basketItems": [{**SHIPPING, "vatAmount": "1.5"}], "amount": "1000"}, "vatAmount"),
        ({"orderDescription": "x" * 141}, "orderDescription"),
        ({"orderDescription": " padded"}, "orderDescription"),
    ],
)
def test_a_bad_basket_is_refused_before_sending(client_factory, body, message):
    transport, client = client_factory()
    with pytest.raises(ConfigurationError, match=message):
        client.wallet().payments.request(_payment(**body), idempotency_key=KEY)
    assert transport.requests == []


def test_the_qr_type_decides_whether_a_basket_is_taken(client_factory):
    transport, client = client_factory()
    qr = client.wallet().qr
    with pytest.raises(ConfigurationError, match="requires basketItems"):
        qr.create(
            qr_type=WalletQrType.MERCHANT_DYNAMIC, currency="TRY", amount="1", idempotency_key=KEY
        )
    with pytest.raises(ConfigurationError, match="only with qrType"):
        qr.create(
            qr_type=WalletQrType.P2P_DYNAMIC,
            currency="TRY",
            amount="4990",
            basket_items=BASKET,
            idempotency_key=KEY,
        )
    with pytest.raises(ConfigurationError, match="only with qrType"):
        qr.create(
            qr_type=WalletQrType.MERCHANT_STATIC,
            currency="TRY",
            order_description="x",
            idempotency_key=KEY,
        )
    assert transport.requests == []


def test_basket_values_follow_the_gateway(client_factory):
    assert WalletBasketUnit.ALL == (
        "PIECE",
        "KG",
        "G",
        "L",
        "ML",
        "M",
        "HOUR",
        "DAY",
        "MONTH",
        "SERVICE",
    )
    assert WALLET_BASKET_ITEM_FIELDS["required"] == ("id", "name", "price", "category1", "itemType")
    assert "basketItems" in WALLET_ROUTES["requestPayment"]["required"]
    assert "basketItems" in WALLET_ROUTES["collectByCode"]["required"]
    assert "basketItems" in WALLET_ROUTES["createQr"]["optional"]
    message = "basketItems: sum of item prices must equal amount"
    _, client = client_factory(
        json_response({"code": WalletBasketErrorCode.TOTAL_MISMATCH, "message": message}, 400)
    )
    with pytest.raises(ApiError) as caught:
        client.wallet().payments.request(_payment(), idempotency_key=KEY)
    assert caught.value.code == "WALLET_BASKET_TOTAL_MISMATCH"
