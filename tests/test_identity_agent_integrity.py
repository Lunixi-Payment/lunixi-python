"""Identity agents: integrity requirement (P16), transaction binding, confirmation statement
and receipt (P17).

Contract source: api-gateway ``create-agent-mandate.dto.ts``,
``agent-mandate-reservation.dto.ts``, ``identity-agent.controller.ts``; identity-service
``agent-confirmation.policy.ts``, ``agent-mandate.interface.ts``, ``agent-policy.interface.ts``.
Same scenarios as the Node SDK ``test/identity-agent-integrity.test.js``. Shared vectors:
``contracts/vectors/identity-confirmation-challenge.json`` at the repository root (skipped
when the package checkout has no ``contracts/`` folder). Every id, key, digest and reference
here is made up.
"""

from __future__ import annotations

import json
import pathlib

import pytest

from lunixi.errors import ApiError, ConfigurationError
from lunixi.identity import (
    IDENTITY_AGENT_CONFIRMATION_CONTEXT_FIELDS,
    IDENTITY_AGENT_CONFIRMATION_STATEMENT_FIELDS,
    IDENTITY_AGENT_MANDATE_ACTION_FIELDS,
    IDENTITY_AGENT_MANDATE_CREATE_FIELDS,
    IDENTITY_AGENT_MANDATE_INTEGRITY_FIELDS,
    IDENTITY_AGENT_MANDATE_REASON_CODES,
    IDENTITY_AGENT_RECOMMENDATION_REASON_CODES,
    IDENTITY_AGENT_RESERVATION_CHALLENGE_FIELDS,
    IDENTITY_AGENT_RESERVATION_COMMIT_FIELDS,
    IDENTITY_AGENT_RESERVATION_OUTCOMES,
    IDENTITY_ROUTES,
    IdentityAgentErrorCode,
    canonical_arguments_json,
    confirmation_context_digest,
    derive_confirmation_challenge,
    verify_confirmation_challenge,
)

from .support.recording_transport import json_response
from .support.wire import body_of, path_of

MANDATE_ID = "3b2e8f4a-1c5d-4e7f-9a0b-c1d2e3f4a5b6"
RESERVATION_ID = "7c9e6679-7425-40de-944b-e07fc1f90ae7"
CHALLENGE_ID = "9a8b7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d"
AGENTS_PATH = "/api/v1/identity/agents"
MANDATE_REQUEST = {
    "subject": {"type": "account", "id": "customer-001"},
    "agent": {"issuerId": "agent.example"},
    "limits": {"perTransactionMax": "50000", "totalMax": "200000", "currency": "TRY"},
    "validUntil": "2027-01-08T00:00:00Z",
}
VECTORS = (
    pathlib.Path(__file__).resolve().parents[2]
    / "contracts"
    / "vectors"
    / "identity-confirmation-challenge.json"
)
SUITE = (
    json.loads(VECTORS.read_text(encoding="utf-8"))
    if VECTORS.is_file()
    else {"vectors": [], "rejected": []}
)
needs_vectors = pytest.mark.skipif(
    not VECTORS.is_file(), reason="contracts/ is not in this checkout"
)


def ok(data):
    return json_response({"success": True, "data": data})


def test_value_lists_append_the_new_members_in_server_order():
    # Agent controls (emergency stop, issuer state, delegation) appended after these.
    assert IDENTITY_AGENT_MANDATE_REASON_CODES[-5] == "body_not_bound"
    assert IDENTITY_AGENT_RESERVATION_OUTCOMES[-8:-3] == (
        "confirmed",
        "currency_mismatch",
        "action_mismatch",
        "recipient_mismatch",
        "agent_key_mismatch",
    )
    assert IDENTITY_AGENT_RECOMMENDATION_REASON_CODES[-2] == "body_not_bound"
    assert IDENTITY_AGENT_RESERVATION_COMMIT_FIELDS[-4:] == (
        "currency",
        "action",
        "recipientRef",
        "agentKeyId",
    )
    assert IDENTITY_AGENT_MANDATE_INTEGRITY_FIELDS == ("requireBodyBound",)
    assert IDENTITY_AGENT_MANDATE_ACTION_FIELDS[-1] == "requireBodyBound"
    assert "integrity" in IDENTITY_AGENT_MANDATE_CREATE_FIELDS
    assert IDENTITY_AGENT_RESERVATION_CHALLENGE_FIELDS == ("recipientDisplay",)
    assert IDENTITY_AGENT_CONFIRMATION_STATEMENT_FIELDS == (
        "action",
        "amount",
        "currency",
        "recipient",
        "agentPublisher",
    )
    assert len(IDENTITY_AGENT_CONFIRMATION_CONTEXT_FIELDS) == 12
    assert IdentityAgentErrorCode.RECEIPT_NOT_FOUND == "identity.agent_mandate.receipt_not_found"
    route = IDENTITY_ROUTES["getAgentReservationReceipt"]
    assert route["method"] == "GET"
    assert route["path"] == f"{AGENTS_PATH}/reservations/:reservationId/receipt"


def test_create_sends_integrity_and_action_require_body_bound(client_factory):
    transport, client = client_factory(ok({"id": MANDATE_ID}), ok({"id": MANDATE_ID}))
    mandates = client.identity().agent_mandates
    mandates.create(
        {
            **MANDATE_REQUEST,
            "integrity": {"require_body_bound": True},
            "actions": [
                {"code": "transfer.fast", "require_body_bound": False},
                {"code": "account.balance_read"},
            ],
        }
    )
    body = body_of(transport.last)
    assert body["integrity"] == {"requireBodyBound": True}
    assert body["actions"] == [
        {"code": "transfer.fast", "requireBodyBound": False},
        {"code": "account.balance_read"},
    ]
    mandates.create(MANDATE_REQUEST)
    assert "integrity" not in body_of(transport.last)


@pytest.mark.parametrize(
    "extra,message",
    [
        ({"integrity": {}}, "integrity.requireBodyBound must be a boolean"),
        ({"integrity": {"requireBodyBound": "yes"}}, "must be a boolean"),
        (
            {"integrity": {"requireBodyBound": True, "strict": True}},
            "integrity does not accept strict",
        ),
        ({"integrity": True}, "integrity must be an object"),
        (
            {"actions": [{"code": "transfer.fast", "requireBodyBound": 1}]},
            "actions[0].requireBodyBound must be a boolean",
        ),
    ],
)
def test_malformed_integrity_is_refused_before_sending(client_factory, extra, message):
    transport, client = client_factory()
    with pytest.raises(ConfigurationError) as caught:
        client.identity().agent_mandates.create({**MANDATE_REQUEST, **extra})
    assert message in str(caught.value)
    assert not [r for r in transport.requests if "/identity/" in path_of(r)]


def test_commit_sends_the_binding_fields_only_when_given(client_factory):
    step = {"reservationId": RESERVATION_ID, "outcome": "recipient_mismatch", "applied": False}
    transport, client = client_factory(ok(step), ok(step))
    agents = client.identity().agents
    assert (
        agents.commit_reservation(
            RESERVATION_ID,
            idempotency_key="commit-test-0201",
            amount="12500",
            currency="TRY",
            action="transfer.fast",
            recipient_ref="beneficiary-42",
            agent_key_id="agent-key-2026-01",
        )
        == step
    )
    assert body_of(transport.last) == {
        "amount": "12500",
        "idempotencyKey": "commit-test-0201",
        "currency": "TRY",
        "action": "transfer.fast",
        "recipientRef": "beneficiary-42",
        "agentKeyId": "agent-key-2026-01",
    }
    agents.commit_reservation(RESERVATION_ID, idempotency_key="commit-test-0202")
    assert body_of(transport.last) == {"idempotencyKey": "commit-test-0202"}


@pytest.mark.parametrize(
    "field,value,message",
    [
        ("currency", "try", "currency has an invalid format"),
        ("action", "Transfer", "action has an invalid format"),
        ("recipient_ref", " TR001 ", "recipientRef has an invalid format"),
        ("agent_key_id", "key with space", "agentKeyId has an invalid format"),
    ],
)
def test_commit_binding_fields_are_checked_without_echoing_them(
    client_factory, field, value, message
):
    transport, client = client_factory()
    with pytest.raises(ConfigurationError) as caught:
        client.identity().agents.commit_reservation(
            RESERVATION_ID, idempotency_key="commit-test-0203", **{field: value}
        )
    assert message in str(caught.value)
    assert value.strip() not in str(caught.value)
    assert not [r for r in transport.requests if "/identity/" in path_of(r)]


def test_challenge_recipient_display_and_statement(client_factory):
    statement = {
        "action": "transfer.fast",
        "amount": "12500",
        "currency": "TRY",
        "recipient": "TR** **** **26",
        "agentPublisher": "agent.example",
    }
    answer = {"challengeId": CHALLENGE_ID, "statement": statement}
    transport, client = client_factory(ok(answer), ok(answer))
    agents = client.identity().agents
    agents.create_reservation_confirmation_challenge(RESERVATION_ID)
    assert body_of(transport.last) is None
    got = agents.create_reservation_confirmation_challenge(
        RESERVATION_ID, recipient_display="TR** **** **26"
    )
    assert (transport.last.method, path_of(transport.last)) == (
        "POST",
        f"{AGENTS_PATH}/reservations/{RESERVATION_ID}/confirmation-challenge",
    )
    assert body_of(transport.last) == {"recipientDisplay": "TR** **** **26"}
    assert got["statement"] == statement


@pytest.mark.parametrize(
    "value,message",
    [
        ("TR12 3456 7890 1234 5678 9012 34", "must be masked: at most 6 digits"),
        ("٠١٢٣٤٥٦", "must be masked"),
        ("   ", "1 to 128 characters"),
        ("x" * 129, "1 to 128 characters"),
        ("A*** Y\x07***", "invalid format"),
        (42, "must be a string"),
    ],
)
def test_recipient_display_follows_the_server_rules(client_factory, value, message):
    transport, client = client_factory()
    with pytest.raises(ConfigurationError) as caught:
        client.identity().agents.create_reservation_confirmation_challenge(
            RESERVATION_ID, recipient_display=value
        )
    assert message in str(caught.value)
    if isinstance(value, str) and value.strip():
        assert value not in str(caught.value)
    assert not [r for r in transport.requests if "/identity/" in path_of(r)]


def test_get_reservation_receipt(client_factory):
    receipt = {
        "reservationId": RESERVATION_ID,
        "mandateId": MANDATE_ID,
        "receipt": None,
        "receiptDigest": "b" * 64,
        "signingAlg": "ES256",
        "verifiable": False,
        "createdAt": "2026-12-11T10:01:00.000Z",
        "subjectErasedAt": "2026-12-12T00:00:00.000Z",
    }
    not_found = {
        "success": False,
        "code": "identity.agent_mandate.receipt_not_found",
        "message": "Receipt not found.",
        "meta": {"statusCode": 404},
    }
    transport, client = client_factory(ok(receipt), json_response(not_found, 404))
    agents = client.identity().agents
    assert agents.get_reservation_receipt(RESERVATION_ID) == receipt
    assert (transport.last.method, path_of(transport.last)) == (
        "GET",
        f"{AGENTS_PATH}/reservations/{RESERVATION_ID}/receipt",
    )
    with pytest.raises(ApiError) as caught:
        agents.get_reservation_receipt(RESERVATION_ID)
    assert caught.value.status_code == 404
    assert caught.value.code == IdentityAgentErrorCode.RECEIPT_NOT_FOUND
    with pytest.raises(ConfigurationError, match="reservationId must be a UUID"):
        agents.get_reservation_receipt("res-1")


@needs_vectors
def test_the_confirmation_challenge_vector_file_was_read():
    assert len(SUITE["vectors"]) >= 3
    assert len(SUITE["rejected"]) >= 3


@needs_vectors
@pytest.mark.parametrize("vector", SUITE["vectors"], ids=[v["name"] for v in SUITE["vectors"]])
def test_confirmation_challenge_vector(vector):
    assert canonical_arguments_json(vector["context"]) == vector["canonical"]
    assert confirmation_context_digest(vector["context"]) == vector["contextDigest"]
    derived = derive_confirmation_challenge(vector["serverNonce"], vector["contextDigest"])
    assert derived == vector["challenge"]
    assert verify_confirmation_challenge(vector) is True
    without_digest = {key: value for key, value in vector.items() if key != "contextDigest"}
    assert verify_confirmation_challenge(without_digest) is True


@needs_vectors
@pytest.mark.parametrize("answer", SUITE["rejected"], ids=[v["name"] for v in SUITE["rejected"]])
def test_confirmation_challenge_refused(answer):
    assert verify_confirmation_challenge(answer) is False


def test_a_challenge_that_is_not_derived_is_false():
    assert (
        verify_confirmation_challenge(
            {"challengeId": CHALLENGE_ID, "challenge": "Y2hhbGxlbmdl", "purpose": "mandate_create"}
        )
        is False
    )
    malformed = {"serverNonce": "!", "context": {}, "challenge": "x"}
    assert verify_confirmation_challenge(malformed) is False
    with pytest.raises(ConfigurationError):
        verify_confirmation_challenge(None)  # type: ignore[arg-type]
    with pytest.raises(ConfigurationError, match="serverNonce must be the base64url of 32 bytes"):
        derive_confirmation_challenge("short", "a" * 64)
    with pytest.raises(ConfigurationError, match="contextDigest must be 64 lowercase hex"):
        derive_confirmation_challenge("A" * 43, "A" * 64)
