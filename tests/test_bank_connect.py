"""Bank accounts: signed reads, filter rules, transfers, recipients and FX, POS accounts and webhook readers."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

import pytest

from lunixi.bank_connect import (
    BANK_CONNECTION_EVENT_PATTERN,
    BANK_CONNECTION_EVENT_TYPES,
    BankAccountLinkMatchedBy,
    BankAccountTransactionReceived,
    BankCapability,
    BankCapabilityStatus,
    BankCapabilityStatusReason,
    BankConnectEvents,
    BankConnectionEvents,
    BankConnectionProviderChanged,
    BankConnectionStatusReason,
    BankOnboardingMode,
    BankPosDayClosed,
    BankPosEvents,
    BankPosTransactionType,
    BankProviderKind,
    BankTransactionDirection,
    BankTransferEvents,
    BankTransferStatus,
    BankTransferWebhookData,
)
from lunixi.errors import ConfigurationError, ServiceUnavailableError
from lunixi.webhook.verifier import WebhookEvent

from .support.recording_transport import (
    envelope,
    error_envelope,
    json_response,
    transport_failure,
)
from .support.wire import assert_signed, body_of, path_of, query_of

ACCOUNT = "4d3c2b1a-0f9e-4d8c-b7a6-112233445566"
OTHER_ACCOUNT = "9a8b7c6d-5e4f-4a3b-8c2d-665544332211"
CONNECTION = "1f2e3d4c-5b6a-4978-8a9b-0c1d2e3f4a5b"
POS_ACCOUNT = "7e6d5c4b-3a29-4180-9f7e-6d5c4b3a2910"
RECIPIENT = "2b3c4d5e-6f70-4a81-92a3-b4c5d6e7f809"
UUID_V4 = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
KEY = "payout-2026-0001"
TRANSFER = {
    "accountId": ACCOUNT,
    "receiverIban": "TR330006100519786457841326",
    "receiverName": "Test Receiver",
    "amountMinor": "150075",
}


def page(items, **page_info):
    return json_response(envelope({"items": items}, pageInfo=page_info))


def created(data):
    return json_response(envelope(data), 201)


# ── reads ────────────────────────────────────────────────────────────────────


def test_list_transactions_sends_checked_filters_signed(client_factory, test_key_pair):
    answer = page([{"transactionId": "t-1"}], hasMore=True, nextCursor="c2")
    transport, client = client_factory(answer)
    start = datetime(2026, 11, 1, tzinfo=timezone.utc)
    result = client.bank_connect().list_transactions(
        account_id=[ACCOUNT, OTHER_ACCOUNT],
        booked_from=start,
        booked_to="2026-11-15T00:00:00+03:00",
        direction=BankTransactionDirection.CREDIT,
        min_amount_minor="100",
        max_amount_minor="500000",
        canonical_type=["TRANSFER_IN", "FEE"],
        limit=50,
    )
    request = transport.last
    assert (request.method, path_of(request)) == ("GET", "/api/v1/bank-connect/transactions")
    assert query_of(request) == {
        "limit": ["50"],
        "accountId": [f"{ACCOUNT},{OTHER_ACCOUNT}"],
        "bookedFrom": ["2026-11-01T00:00:00.000Z"],
        "bookedTo": ["2026-11-15T00:00:00+03:00"],
        "direction": ["CREDIT"],
        "minAmountMinor": ["100"],
        "maxAmountMinor": ["500000"],
        "canonicalType": ["TRANSFER_IN,FEE"],
    }
    assert request.body is None and request.header("Idempotency-Key") is None
    assert_signed(request, test_key_pair[1])
    assert result.items == [{"transactionId": "t-1"}]
    assert (result.has_more, result.next_cursor) == (True, "c2")


def test_account_currency_filter_must_be_an_iso_code(client_factory):
    transport, client = client_factory()
    with pytest.raises(ConfigurationError, match="ISO 4217"):
        client.bank_connect().list_accounts(currency="lira")
    assert transport.requests == []


@pytest.mark.parametrize(
    "filters, message",
    [
        ({"environment": "LIVE"}, "Unknown bank-connect filter"),
        ({"limit": 0}, "limit"),
        ({"limit": 101}, "limit"),
        ({"limit": True}, "limit"),
        ({"account_id": [f"a-{index}" for index in range(101)]}, "at most 100"),
        ({"account_id": ["a,b"]}, "without commas"),
        ({"direction": "IN"}, "direction"),
        ({"canonical_type": ["TRANSFER_IN", "SALARY"]}, "canonicalType"),
        ({"min_amount_minor": 100}, "canonical"),
        ({"min_amount_minor": "500", "max_amount_minor": "100"}, "greater than"),
        ({"booked_to": "2026-11-15T00:00:00Z"}, "needs 'bookedFrom'"),
        (
            {"booked_from": "2026-11-15T00:00:00Z", "booked_to": "2026-11-01T00:00:00Z"},
            "after",
        ),
        (
            {"booked_from": "2026-01-01T00:00:00Z", "booked_to": "2026-06-01T00:00:00Z"},
            "92 days",
        ),
        ({"booked_from": datetime(2026, 11, 1)}, "timezone-aware"),
    ],
)
def test_transaction_filters_are_refused_before_sending(client_factory, filters, message):
    transport, client = client_factory()
    with pytest.raises(ConfigurationError, match=message):
        client.bank_connect().list_transactions(**filters)
    assert transport.requests == []


def test_booked_window_of_exactly_92_days_is_accepted(client_factory):
    transport, client = client_factory(page([]))
    start = datetime(2026, 8, 1, tzinfo=timezone.utc)
    client.bank_connect().list_transactions(booked_from=start, booked_to=start + timedelta(days=92))
    assert path_of(transport.last) == "/api/v1/bank-connect/transactions"


def test_connection_status_takes_a_list_account_status_one_value(client_factory):
    transport, client = client_factory(page([]), page([]))
    client.bank_connect().list_connections(status=["ACTIVE", "DEGRADED"])
    assert query_of(transport.last) == {"status": ["ACTIVE,DEGRADED"]}
    client.bank_connect().list_accounts(status="INACTIVE", currency="try")
    assert query_of(transport.last) == {"currency": ["TRY"], "status": ["INACTIVE"]}
    with pytest.raises(ConfigurationError, match="status"):
        client.bank_connect().list_accounts(status=["ACTIVE"])


def test_request_sync_posts_without_body_or_key(client_factory, test_key_pair):
    transport, client = client_factory(
        json_response(envelope({"accountId": ACCOUNT, "syncStatus": "QUEUED"}), 202)
    )
    result = client.bank_connect().request_sync(ACCOUNT)
    request = transport.last
    assert (request.method, path_of(request)) == (
        "POST",
        f"/api/v1/bank-connect/accounts/{ACCOUNT}/sync",
    )
    assert request.body is None and request.header("Idempotency-Key") is None
    assert result["syncStatus"] == "QUEUED"
    assert_signed(request, test_key_pair[1])


def test_iterate_accounts_stops_without_a_cursor(client_factory):
    transport, client = client_factory(
        page([{"accountId": "a-1"}], hasMore=True, nextCursor="c2"),
        page([{"accountId": "a-2"}], hasMore=False, nextCursor=None),
    )
    assert [row["accountId"] for row in client.bank_connect().iterate_accounts(limit=1)] == [
        "a-1",
        "a-2",
    ]
    assert query_of(transport.last) == {"limit": ["1"], "cursor": ["c2"]}


# ── transfers ────────────────────────────────────────────────────────────────


def test_transfer_create_generates_a_uuid_key(client_factory, test_key_pair):
    transport, client = client_factory(created({"transfer": {"id": "tr-1"}, "replayed": False}))
    result = client.bank_connect().transfers.create(
        TRANSFER, currency="try", payment_purpose="OTHER", description="Invoice 42"
    )
    request = transport.last
    assert (request.method, path_of(request)) == ("POST", "/api/v1/bank-connect/transfers")
    assert body_of(request) == {
        **TRANSFER,
        "currency": "TRY",
        "paymentPurpose": "OTHER",
        "description": "Invoice 42",
    }
    assert UUID_V4.fullmatch(request.header("Idempotency-Key"))
    assert result["transfer"]["id"] == "tr-1"
    assert_signed(request, test_key_pair[1])


def test_transfer_create_keeps_the_callers_key(client_factory):
    transport, client = client_factory(created({"transfer": {"id": "tr-1"}, "replayed": True}))
    client.bank_connect().transfers.create(TRANSFER, idempotency_key=KEY)
    assert transport.last.header("Idempotency-Key") == KEY


@pytest.mark.parametrize("key", ["short", "has space key", "k" * 201, "ключ-ключ-ключ"])
def test_a_malformed_transfer_key_is_refused(client_factory, key):
    transport, client = client_factory()
    with pytest.raises(ConfigurationError, match="idempotency_key"):
        client.bank_connect().transfers.create(TRANSFER, idempotency_key=key)
    assert transport.requests == []


def test_a_5xx_or_network_error_is_retried_with_the_same_key_and_body(client_factory):
    transport, client = client_factory(
        json_response(error_envelope("bank_connect.provider.unavailable", "x", 503), 503),
        transport_failure(),
        created({"transfer": {"id": "tr-1"}, "replayed": False}),
    )
    client.bank_connect().transfers.create(TRANSFER)
    attempts = transport.requests_to("/bank-connect/transfers")
    assert len(attempts) == 3
    assert len({attempt.header("Idempotency-Key") for attempt in attempts}) == 1
    assert len({attempt.body for attempt in attempts}) == 1


def test_a_transfer_that_keeps_failing_raises_after_the_retries(client_factory):
    failure = json_response(error_envelope("bank_connect.provider.unavailable", "x", 503), 503)
    transport, client = client_factory(failure, failure, failure)
    with pytest.raises(ServiceUnavailableError):
        client.bank_connect().transfers.create(TRANSFER, idempotency_key=KEY)
    assert len(transport.requests_to("/bank-connect/transfers")) == 3


@pytest.mark.parametrize(
    "change, message",
    [
        ({"amountMinor": 150075}, "canonical"),
        ({"amountMinor": "0"}, "canonical"),
        ({"amountMinor": "1500.75"}, "canonical"),
        ({"receiverName": "X"}, "receiverName"),
        ({"receiverIban": "TR" + "0" * 41}, "receiverIban"),
        ({"paymentPurpose": "not-a-code"}, "paymentPurpose"),
        ({"description": "d" * 141}, "description"),
        ({"merchantId": "m-1"}, "does not accept merchantId"),
        ({"accountId": None}, "requires accountId"),
    ],
)
def test_transfer_body_is_refused_before_sending(client_factory, change, message):
    transport, client = client_factory()
    with pytest.raises(ConfigurationError, match=message):
        client.bank_connect().transfers.create({**TRANSFER, **change})
    assert transport.requests == []


def test_transfer_list_and_purposes(client_factory):
    transport, client = client_factory(
        page([{"id": "tr-1"}]), json_response(envelope({"items": [{"code": "OTHER"}]}))
    )
    client.bank_connect().transfers.list(
        status=[BankTransferStatus.SUBMITTED, BankTransferStatus.COMPLETED],
        created_from=datetime(2026, 11, 1, tzinfo=timezone.utc),
    )
    assert query_of(transport.last) == {
        "status": ["SUBMITTED,COMPLETED"],
        "createdFrom": ["2026-11-01T00:00:00.000Z"],
    }
    assert client.bank_connect().transfers.list_purposes(CONNECTION) == {
        "items": [{"code": "OTHER"}]
    }
    assert path_of(transport.last) == "/api/v1/bank-connect/transfer-purposes"
    assert query_of(transport.last) == {"connectionId": [CONNECTION]}
    with pytest.raises(ConfigurationError, match="status"):
        client.bank_connect().transfers.list(status="DONE")


def test_transfer_preview_sends_one_receiver_without_a_key(client_factory, test_key_pair):
    answer = {
        "rail": "FAST",
        "arrival": "INSTANT",
        "receiverBank": {"eftCode": "0062", "name": "Test Bank"},
        "receiverIbanMasked": "TR33 **** 1326",
        "ownAccount": False,
        "fastStatus": "ACTIVE",
        "notes": [],
    }
    transport, client = client_factory(json_response(envelope(answer)))
    result = client.bank_connect().transfers.preview(
        account_id=ACCOUNT, recipient_id=RECIPIENT, amount_minor="150075", currency="try"
    )
    request = transport.last
    assert (request.method, path_of(request)) == ("POST", "/api/v1/bank-connect/transfers/preview")
    assert body_of(request) == {
        "accountId": ACCOUNT,
        "recipientId": RECIPIENT,
        "amountMinor": "150075",
        "currency": "TRY",
    }
    assert request.header("Idempotency-Key") is None
    assert_signed(request, test_key_pair[1])
    assert (result["rail"], result["arrival"], result["fastStatus"]) == (
        "FAST",
        "INSTANT",
        "ACTIVE",
    )


@pytest.mark.parametrize(
    "fields, message",
    [
        ({}, "exactly one of receiverIban, recipientId, receiverAccountId"),
        ({"receiverIban": TRANSFER["receiverIban"], "recipientId": RECIPIENT}, "exactly one"),
        ({"receiverAccountId": "   "}, "receiverAccountId"),
        ({"receiverIban": "TR" + "0" * 41}, "receiverIban"),
        ({"recipientId": RECIPIENT, "receiverName": "Test Receiver"}, "does not accept"),
    ],
)
def test_transfer_preview_is_refused_before_sending(client_factory, fields, message):
    transport, client = client_factory()
    with pytest.raises(ConfigurationError, match=message):
        client.bank_connect().transfers.preview(
            {"accountId": ACCOUNT, "amountMinor": "100", **fields}
        )
    assert transport.requests == []


def test_transfer_create_to_a_saved_recipient_or_own_account(client_factory):
    transport, client = client_factory(
        created({"transfer": {"id": "tr-1", "plannedRail": "FAST", "recipientId": RECIPIENT}}),
        created({"transfer": {"id": "tr-2", "plannedRail": "INTERNAL"}}),
    )
    bank = client.bank_connect()
    result = bank.transfers.create(
        account_id=ACCOUNT, recipient_id=RECIPIENT, amount_minor="5000", idempotency_key=KEY
    )
    assert body_of(transport.last) == {
        "accountId": ACCOUNT,
        "recipientId": RECIPIENT,
        "amountMinor": "5000",
    }
    assert result["transfer"]["plannedRail"] == "FAST"
    bank.transfers.create(
        account_id=ACCOUNT,
        receiver_account_id=OTHER_ACCOUNT,
        amount_minor="5000",
        save_recipient={"nickname": "ignored"},
    )
    assert body_of(transport.last) == {
        "accountId": ACCOUNT,
        "receiverAccountId": OTHER_ACCOUNT,
        "amountMinor": "5000",
        "saveRecipient": {"nickname": "ignored"},
    }


def test_transfer_create_saves_the_typed_receiver(client_factory):
    transport, client = client_factory(created({"transfer": {"id": "tr-1"}}), created({}))
    client.bank_connect().transfers.create(
        TRANSFER, save_recipient={"nickname": "  Supplier  "}, idempotency_key=KEY
    )
    assert body_of(transport.last)["saveRecipient"] == {"nickname": "Supplier"}
    client.bank_connect().transfers.create(TRANSFER, save_recipient={}, idempotency_key=KEY)
    assert body_of(transport.last)["saveRecipient"] == {}


@pytest.mark.parametrize(
    "request_body, message",
    [
        ({k: v for k, v in TRANSFER.items() if k != "receiverName"}, "requires receiverName"),
        ({**TRANSFER, "recipientId": RECIPIENT}, "exactly one"),
        ({**TRANSFER, "saveRecipient": {"alias": "x"}}, "saveRecipient"),
        ({**TRANSFER, "saveRecipient": "yes"}, "saveRecipient"),
        ({**TRANSFER, "saveRecipient": {"nickname": "n" * 65}}, "nickname"),
    ],
)
def test_transfer_receiver_rules_are_checked_before_sending(client_factory, request_body, message):
    transport, client = client_factory()
    with pytest.raises(ConfigurationError, match=message):
        client.bank_connect().transfers.create(request_body, idempotency_key=KEY)
    assert transport.requests == []


# ── saved recipients ─────────────────────────────────────────────────────────


def test_recipient_list_create_update_delete(client_factory, test_key_pair):
    recipient = {"id": RECIPIENT, "ibanMasked": "TR33 **** 1326", "name": "Test Receiver"}
    transport, client = client_factory(
        page([recipient], hasMore=True, nextCursor="c2"),
        created(recipient),
        json_response(envelope({**recipient, "nickname": None})),
        json_response(envelope({"deleted": True})),
    )
    recipients = client.bank_connect().transfer_recipients
    listed = recipients.list(q="  Test ", limit=10)
    request = transport.last
    assert (request.method, path_of(request)) == ("GET", "/api/v1/bank-connect/transfer-recipients")
    assert query_of(request) == {"limit": ["10"], "q": ["Test"]}
    assert_signed(request, test_key_pair[1])
    assert listed.items == [recipient] and listed.next_cursor == "c2"

    recipients.create(iban=TRANSFER["receiverIban"], name=" Test Receiver ", nickname="Supplier")
    request = transport.last
    assert (request.method, path_of(request)) == (
        "POST",
        "/api/v1/bank-connect/transfer-recipients",
    )
    assert body_of(request) == {
        "iban": TRANSFER["receiverIban"],
        "name": "Test Receiver",
        "nickname": "Supplier",
    }
    assert request.header("Idempotency-Key") is None

    recipients.update(RECIPIENT, nickname="")
    request = transport.last
    assert (request.method, path_of(request)) == (
        "PATCH",
        f"/api/v1/bank-connect/transfer-recipients/{RECIPIENT}",
    )
    assert body_of(request) == {"nickname": ""}

    assert recipients.delete(RECIPIENT) == {"deleted": True}
    request = transport.last
    assert (request.method, path_of(request)) == (
        "DELETE",
        f"/api/v1/bank-connect/transfer-recipients/{RECIPIENT}",
    )
    assert request.body is None


@pytest.mark.parametrize(
    "call, message",
    [
        (lambda r: r.list(q="q" * 65), "'q' must be 1-64"),
        (lambda r: r.list(status="ACTIVE"), "Unknown filter"),
        (lambda r: r.create(iban=TRANSFER["receiverIban"]), "requires name"),
        (lambda r: r.create(iban=TRANSFER["receiverIban"], name="X"), "'name' must be 2-140"),
        (lambda r: r.create(iban="TR1", name="Test", nickname="n" * 65), "nickname"),
        (lambda r: r.update(RECIPIENT), "needs name or nickname"),
        (lambda r: r.update(RECIPIENT, iban="TR1"), "does not accept iban"),
        (lambda r: r.update(" ", name="Test Receiver"), "recipientId is required"),
        (lambda r: r.delete(""), "recipientId is required"),
    ],
)
def test_recipient_calls_are_refused_before_sending(client_factory, call, message):
    transport, client = client_factory()
    with pytest.raises(ConfigurationError, match=message):
        call(client.bank_connect().transfer_recipients)
    assert transport.requests == []


# ── POS accounts ─────────────────────────────────────────────────────────────


def test_pos_transactions_send_checked_filters_signed(client_factory, test_key_pair):
    transport, client = client_factory(page([{"id": "pt-1"}], hasMore=False))
    start = datetime(2026, 11, 1, tzinfo=timezone.utc)
    result = client.bank_connect().pos_accounts.list_transactions(
        POS_ACCOUNT,
        terminal_id="T-01",
        from_=start,
        to="2026-11-15T00:00:00+03:00",
        type=[BankPosTransactionType.SALE, BankPosTransactionType.REFUND],
        card_brand=" VISA ",
        min_amount_minor="0",
        max_amount_minor="500000",
        provisional=False,
        limit=25,
    )
    request = transport.last
    assert (request.method, path_of(request)) == (
        "GET",
        f"/api/v1/bank-connect/pos-accounts/{POS_ACCOUNT}/transactions",
    )
    assert query_of(request) == {
        "limit": ["25"],
        "terminalId": ["T-01"],
        "from": ["2026-11-01T00:00:00.000Z"],
        "to": ["2026-11-15T00:00:00+03:00"],
        "type": ["SALE,REFUND"],
        "cardBrand": ["VISA"],
        "minAmountMinor": ["0"],
        "maxAmountMinor": ["500000"],
        "provisional": ["false"],
    }
    assert request.body is None
    assert_signed(request, test_key_pair[1])
    assert result.items == [{"id": "pt-1"}]


@pytest.mark.parametrize(
    "filters, message",
    [
        ({"connection_id": CONNECTION}, "Unknown POS account filter"),
        ({"type": "PURCHASE"}, "'type' must be one of"),
        ({"card_brand": "VISA-1"}, "cardBrand"),
        ({"min_amount_minor": "-1"}, "canonical"),
        ({"min_amount_minor": "500", "max_amount_minor": "100"}, "greater than"),
        ({"provisional": "true"}, "provisional"),
        ({"from_": "2026-11-15T00:00:00Z", "to": "2026-11-01T00:00:00Z"}, "after"),
        ({"from_": "2026-01-01T00:00:00Z", "to": "2026-06-01T00:00:00Z"}, "92 days"),
        ({"limit": 101}, "limit"),
    ],
)
def test_pos_transaction_filters_are_refused_before_sending(client_factory, filters, message):
    transport, client = client_factory()
    with pytest.raises(ConfigurationError, match=message):
        client.bank_connect().pos_accounts.list_transactions(POS_ACCOUNT, **filters)
    assert transport.requests == []


def test_pos_accounts_terminals_statement_and_day(client_factory):
    transport, client = client_factory(
        page([{"id": POS_ACCOUNT}]),
        json_response(envelope({"id": POS_ACCOUNT, "environment": "LIVE"})),
        page([{"terminalId": "T-01"}], hasMore=True, nextCursor="c2"),
        page([{"terminalId": "T-02"}]),
        page([{"valueDate": "2026-12-04"}]),
        json_response(envelope({"businessDate": "2026-12-02", "status": "COMPLETE"})),
    )
    pos = client.bank_connect().pos_accounts
    pos.list_accounts(connection_id=CONNECTION)
    assert path_of(transport.last) == "/api/v1/bank-connect/pos-accounts"
    assert query_of(transport.last) == {"connectionId": [CONNECTION]}
    assert pos.get_account(POS_ACCOUNT)["environment"] == "LIVE"
    assert path_of(transport.last) == f"/api/v1/bank-connect/pos-accounts/{POS_ACCOUNT}"
    terminals = [row["terminalId"] for row in pos.iterate_terminals(POS_ACCOUNT, limit=1)]
    assert terminals == ["T-01", "T-02"]
    assert path_of(transport.last) == f"/api/v1/bank-connect/pos-accounts/{POS_ACCOUNT}/terminals"
    assert query_of(transport.last) == {"limit": ["1"], "cursor": ["c2"]}
    pos.list_statement(POS_ACCOUNT, from_="2026-12-01", to="2026-12-31")
    assert path_of(transport.last) == f"/api/v1/bank-connect/pos-accounts/{POS_ACCOUNT}/statement"
    assert query_of(transport.last) == {"from": ["2026-12-01"], "to": ["2026-12-31"]}
    assert pos.get_day_summary(POS_ACCOUNT, "2026-12-02")["status"] == "COMPLETE"
    assert (
        path_of(transport.last)
        == f"/api/v1/bank-connect/pos-accounts/{POS_ACCOUNT}/days/2026-12-02"
    )


@pytest.mark.parametrize(
    "call, message",
    [
        (lambda p: p.list_statement(POS_ACCOUNT, from_="2026-12-01T00:00:00Z"), "YYYY-MM-DD"),
        (lambda p: p.get_day_summary(POS_ACCOUNT, "02.12.2026"), "YYYY-MM-DD"),
        (lambda p: p.get_account(""), "pos_account_id is required"),
        (lambda p: p.list_terminals(POS_ACCOUNT, terminal_id="T-01"), "Unknown POS"),
    ],
)
def test_pos_calls_are_refused_before_sending(client_factory, call, message):
    transport, client = client_factory()
    with pytest.raises(ConfigurationError, match=message):
        call(client.bank_connect().pos_accounts)
    assert transport.requests == []


def test_pos_request_sync_posts_without_body_or_key(client_factory, test_key_pair):
    transport, client = client_factory(
        json_response(envelope({"syncStatus": "SCHEDULED", "coalesced": True}), 202)
    )
    result = client.bank_connect().pos_accounts.request_sync(POS_ACCOUNT)
    request = transport.last
    assert (request.method, path_of(request)) == (
        "POST",
        f"/api/v1/bank-connect/pos-accounts/{POS_ACCOUNT}/sync",
    )
    assert request.body is None and request.header("Idempotency-Key") is None
    assert_signed(request, test_key_pair[1])
    assert result["coalesced"] is True


# ── currency exchange ────────────────────────────────────────────────────────


def test_fx_quote_takes_exactly_one_amount_and_two_accounts(client_factory):
    transport, client = client_factory(created({"id": "q-1"}))
    fx = client.bank_connect().fx
    fx.create_quote(
        source_account_id=ACCOUNT, target_account_id=OTHER_ACCOUNT, source_amount_minor="10000"
    )
    assert path_of(transport.last) == "/api/v1/bank-connect/fx/quotes"
    assert body_of(transport.last) == {
        "sourceAccountId": ACCOUNT,
        "targetAccountId": OTHER_ACCOUNT,
        "sourceAmountMinor": "10000",
    }
    assert transport.last.header("Idempotency-Key") is None
    with pytest.raises(ConfigurationError, match="exactly one"):
        fx.create_quote(
            source_account_id=ACCOUNT,
            target_account_id=OTHER_ACCOUNT,
            source_amount_minor="1",
            target_amount_minor="1",
        )
    with pytest.raises(ConfigurationError, match="exactly one"):
        fx.create_quote(source_account_id=ACCOUNT, target_account_id=OTHER_ACCOUNT)
    with pytest.raises(ConfigurationError, match="two different accounts"):
        fx.create_quote(
            source_account_id=ACCOUNT, target_account_id=ACCOUNT, target_amount_minor="1"
        )


def test_fx_order_generates_or_checks_the_key(client_factory):
    transport, client = client_factory(
        created({"order": {"id": "o-1"}}), created({"order": {"id": "o-1"}})
    )
    client.bank_connect().fx.create_order(quote_id="q-1")
    assert path_of(transport.last) == "/api/v1/bank-connect/fx/orders"
    assert UUID_V4.fullmatch(transport.last.header("Idempotency-Key"))
    client.bank_connect().fx.create_order({"quoteId": "q-1"}, idempotency_key=KEY)
    assert transport.last.header("Idempotency-Key") == KEY
    with pytest.raises(ConfigurationError, match="description"):
        client.bank_connect().fx.create_order(quote_id="q-1", description="d" * 141)


def test_fx_orders_status_set(client_factory):
    transport, client = client_factory(page([]))
    client.bank_connect().fx.list_orders(status="FAILED")
    assert query_of(transport.last) == {"status": ["FAILED"]}
    with pytest.raises(ConfigurationError, match="status"):
        client.bank_connect().fx.list_orders(status="PROCESSING")


# ── webhooks ─────────────────────────────────────────────────────────────────


def event(event_type, data):
    return WebhookEvent(id="evt_1", type=event_type, timestamp=None, data=data, raw={"data": data})


def test_transaction_received_reader():
    data = {
        "transactionId": "t-1",
        "accountId": ACCOUNT,
        "connectionId": CONNECTION,
        "bankEftCode": "0062",
        "bankName": "Test Bank",
        "direction": "CREDIT",
        "amountMinor": "150075",
        "currency": "TRY",
        "bookedAt": "2026-11-15T09:00:00Z",
        "valueAt": None,
        "receivedAt": "2026-11-15T09:01:00Z",
        "canonicalType": "TRANSFER_IN",
        "description": "Invoice 42",
        "counterpartyNameMasked": "T*** R***",
        "counterpartyIbanMasked": None,
        "receiptNo": None,
    }
    received = BankAccountTransactionReceived.from_event(
        event(BankConnectEvents.TRANSACTION_RECEIVED, data)
    )
    assert received.transaction_id == "t-1"
    assert received.amount_minor == "150075"
    assert received.value_at is None and received.receipt_no is None
    assert received.counterparty_name_masked == "T*** R***"


def test_transfer_event_reader_checks_the_type():
    data = {"transferId": "tr-1", "status": "FAILED", "failureCode": "bank_connect.transfer.x"}
    transfer = BankTransferWebhookData.from_event(event(BankTransferEvents.FAILED, data))
    assert (transfer.transfer_id, transfer.status) == ("tr-1", "FAILED")
    assert transfer.failure_code == "bank_connect.transfer.x"
    assert transfer.completed_at is None
    with pytest.raises(ConfigurationError, match="does not read"):
        BankTransferWebhookData.from_event(event("payment.bank_transfer.underpaid", data))
    with pytest.raises(ConfigurationError, match="WebhookEvent"):
        BankTransferWebhookData.from_event(data)


def test_pos_day_closed_reader():
    data = {
        "acquiringAccountId": POS_ACCOUNT,
        "connectionId": CONNECTION,
        "bankEftCode": "0134",
        "bankName": "Test Bank",
        "merchantNumber": "000123",
        "businessDate": "2026-12-02",
        "saleCount": 12,
        "saleAmountMinor": "150000",
        "refundCount": 1,
        "refundAmountMinor": "5000",
        "netAmountMinor": "145000",
        "commissionAmountMinor": "2900",
        "currency": "TRY",
    }
    day = BankPosDayClosed.from_event(event(BankPosEvents.DAY_CLOSED, data))
    assert (day.pos_account_id, day.business_date) == (POS_ACCOUNT, "2026-12-02")
    assert (day.sale_count, day.refund_count) == (12, 1)
    assert day.net_amount_minor == "145000"
    with pytest.raises(ConfigurationError, match="does not read"):
        BankPosDayClosed.from_event(event(BankTransferEvents.CREATED, data))


def test_provider_changed_reader():
    data = {
        "previousConnectionId": CONNECTION,
        "connectionId": "6c5b4a39-2817-4f6e-9d5c-4b3a29180716",
        "bankEftCode": "0134",
        "bankName": "Test Bank",
        "previousProviderCode": "AGGREGATOR_A",
        "providerCode": "BANK_A",
        "providerDisplayName": "Bank A",
        "status": "ACTIVE",
        "accountLinks": [
            {"fromAccountId": ACCOUNT, "toAccountId": OTHER_ACCOUNT, "matchedBy": "IBAN"},
            {"fromAccountId": "a-2", "toAccountId": "b-2", "matchedBy": "SOMETHING_NEW"},
            "not-a-link",
        ],
        "changedAt": "2026-12-04T10:00:00.000Z",
    }
    changed = BankConnectionProviderChanged.from_event(
        event(BankConnectionEvents.PROVIDER_CHANGED, data)
    )
    assert changed.previous_connection_id == CONNECTION
    assert (changed.previous_provider_code, changed.provider_code) == ("AGGREGATOR_A", "BANK_A")
    assert changed.provider_display_name == "Bank A"
    assert len(changed.account_links) == 2
    link = changed.account_links[0]
    assert (link.from_account_id, link.to_account_id, link.matched_by) == (
        ACCOUNT,
        OTHER_ACCOUNT,
        BankAccountLinkMatchedBy.IBAN,
    )
    assert changed.account_links[1].matched_by == "SOMETHING_NEW"
    assert changed.changed_at == "2026-12-04T10:00:00.000Z"
    with pytest.raises(ConfigurationError, match="does not read"):
        BankConnectionProviderChanged.from_event(event(BankPosEvents.DAY_CLOSED, data))


def test_provider_changed_reader_with_null_fields():
    data = {"connectionId": CONNECTION, "providerDisplayName": None, "accountLinks": None}
    changed = BankConnectionProviderChanged.from_event(
        event(BankConnectionEvents.PROVIDER_CHANGED, data)
    )
    assert changed.connection_id == CONNECTION
    assert changed.provider_display_name is None and changed.previous_connection_id is None
    assert changed.account_links == ()


def test_provider_choice_values():
    assert BankConnectionEvents.PROVIDER_CHANGED == "bank_connection.provider_changed"
    assert BANK_CONNECTION_EVENT_PATTERN == "bank_connection.*"
    assert BANK_CONNECTION_EVENT_TYPES == ("bank_connection.provider_changed",)
    assert BankProviderKind.ALL == ("BANK_DIRECT", "AGGREGATOR", "SIMULATOR")
    assert BankOnboardingMode.ALL == ("MANUAL", "API")
    assert BankCapabilityStatus.ALL == (
        "ENABLED",
        "DISABLED",
        "SETUP_REQUIRED",
        "BANK_DENIED",
        "UNAVAILABLE",
    )
    assert BankCapabilityStatusReason.ALL == (
        "merchant_disabled",
        "credential_fields",
        "signing_certificate",
        "provider_denied",
        "not_supported_by_provider",
    )
    assert BankConnectionStatusReason.PROVIDER_MIGRATED == "provider_migrated"
    assert BankAccountLinkMatchedBy.ALL == ("IBAN", "ACCOUNT_NUMBER")
    assert BankCapability.POS_ACQUIRING in BankCapability.ALL


def test_connection_provider_fields_pass_through(client_factory):
    connection = {
        "connectionId": CONNECTION,
        "bank": {"bankId": "b-1", "eftCode": "0134"},
        "status": "ACTIVE",
        "accountCount": 1,
        "providerCode": "BANK_A",
        "providerDisplayName": "Bank A",
        "capabilities": ["ACCOUNT_LIST", "BALANCE"],
        "capabilityStatus": [
            {"capability": "ACCOUNT_LIST", "status": "ENABLED"},
            {"capability": "POS_ACQUIRING", "status": "DISABLED", "reason": "merchant_disabled"},
            {"capability": "FX_EXCHANGE", "status": "SOMETHING_NEW"},
        ],
    }
    _, client = client_factory(json_response(envelope(connection)))
    answer = client.bank_connect().get_connection(CONNECTION)
    assert answer["providerCode"] == "BANK_A"
    assert answer["capabilityStatus"][1]["reason"] == BankCapabilityStatusReason.MERCHANT_DISABLED
    assert answer["capabilityStatus"][2]["status"] == "SOMETHING_NEW"
