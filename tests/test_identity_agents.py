"""Identity agents: ``identity().agents.verify`` and ``identity().agent_mandates``.

Contract source: api-gateway ``identity-agent.controller.ts`` / ``dtos/verify-agent.dto.ts``
(POST /api/v1/identity/agents/verify) and ``identity-agent-mandate.controller.ts`` /
``dtos/create-agent-mandate.dto.ts`` (/api/v1/identity/agent-mandates). Same scenarios as
the Node SDK ``test/identity-agent.test.js``. Every key, id, header and reference here is
made up.
"""

from __future__ import annotations

import datetime as dt

import pytest

from lunixi.errors import ApiError, ConfigurationError
from lunixi.identity import (
    IDENTITY_AGENT_SURFACES,
    IDENTITY_ROUTES,
    IdentityAgentErrorCode,
    IdentityAgentMandatesClient,
    IdentityAgentsClient,
)

from .support.recording_transport import error_envelope, json_response
from .support.wire import assert_unsigned, body_of, path_of, query_of

MANDATE_ID = "3b2e8f4a-1c5d-4e7f-9a0b-c1d2e3f4a5b6"
VERIFY_PATH = "/api/v1/identity/agents/verify"
MANDATES_PATH = "/api/v1/identity/agent-mandates"

SIGNATURE = {
    "signature": "sig1=:ZmFrZS1zaWduYXR1cmUtZm9yLXRlc3Rz:",
    "signatureInput": (
        'sig1=("@method" "@authority" "@path" "signature-agent");created=1765180800;'
        'expires=1765181100;nonce="n-test-1";keyid="kid-test";tag="web-bot-auth"'
    ),
    "signatureAgent": '"https://agent.example"',
    "method": "post",
    "authority": "shop.example.com",
    "path": "/mcp?session=abc",
}


def verification(**extra):
    value = {
        "verificationId": "agv_0123456789abcdef0123456789abcdef",
        "snapshotId": "idsnp_agv_0123456789abcdef0123456789abcdef",
        "surface": "mcp",
        "agent": {
            "classification": "verified_agent",
            "declaredBy": "signature",
            "mandate": {"status": "valid", "userConfirmed": False},
            "reasonCodes": [],
        },
        "mandateConsumption": {
            "requested": True,
            "performed": True,
            "outcome": "allowed",
            "replayed": False,
            "status": "active",
            "remainingTotal": "187500",
        },
        "proof": {"verifiable": True, "token": "eyJhbGciOiJFUzI1NiJ9.e30.c2ln", "alg": "ES256"},
        "computedAt": "2026-12-08T10:00:00.000Z",
        "expiresAt": "2026-12-08T10:05:00.000Z",
        "replayed": False,
    }
    value.update(extra)
    return value


def mandate(**extra):
    value = {
        "id": MANDATE_ID,
        "status": "active",
        "subject": {"type": "account", "hash": "h_0f0f0f"},
        "agent": {"issuerId": "agent.example", "actorId": "assistant-01"},
        "limits": {
            "perTransactionMax": "50000",
            "totalMax": "200000",
            "currency": "TRY",
            "maxCount": 10,
        },
        "validFrom": "2026-12-08T00:00:00.000Z",
        "validUntil": "2027-01-08T00:00:00.000Z",
        "signingAlg": "HS256",
        "documentVerifiable": False,
        "revokedAt": None,
    }
    value.update(extra)
    return value


def ok(data, **extra):
    body = {"success": True, "data": data}
    body.update(extra)
    return json_response(body)


NOT_FOUND = {
    "success": False,
    "code": "identity.agent_mandate.not_found",
    "message": "Agent mandate not found.",
    "meta": {"statusCode": 404},
}


def test_identity_exposes_agents_and_agent_mandates(client_factory):
    _, client = client_factory()
    assert isinstance(client.identity().agents, IdentityAgentsClient)
    assert isinstance(client.identity().agent_mandates, IdentityAgentMandatesClient)
    assert IDENTITY_ROUTES["verifyAgent"]["path"] == VERIFY_PATH
    assert IDENTITY_ROUTES["createAgentMandate"]["path"] == MANDATES_PATH
    assert IDENTITY_AGENT_SURFACES == ("api", "mcp")


def test_verify_sends_the_forwarded_signature_mandate_and_context(client_factory):
    transport, client = client_factory(ok(verification(), code="identity.agent_verify.verified"))
    result = client.identity().agents.verify(
        agent_proof={"httpSignature": SIGNATURE},
        surface="mcp",
        idempotency_key="agk_test-0001",
        mandate_id=MANDATE_ID,
        amount="12500",
        currency="TRY",
        subject_ref="customer-test-42",
        context={
            "toolName": "start_payment",
            "productContext": "direct_api",
            "recipientRef": "merchant-order-1",
        },
        consume=True,
    )
    assert result == verification()
    request = transport.last
    assert (request.method, path_of(request)) == ("POST", VERIFY_PATH)
    assert request.header("Idempotency-Key") is None
    assert_unsigned(request)
    body = body_of(request)
    assert body["idempotencyKey"] == "agk_test-0001"
    assert body["amount"] == "12500"
    assert body["agentProof"]["httpSignature"]["method"] == "POST"
    assert body["agentProof"]["httpSignature"]["path"] == "/mcp?session=abc"
    assert body["consume"] is True


def test_verify_without_proof_sends_an_empty_object_and_failure_is_an_answer(client_factory):
    failed = verification(
        agent={"classification": "verification_failed", "mandate": {"status": "none"}},
        proof={"verifiable": False, "alg": "HS256"},
    )
    transport, client = client_factory(ok(failed))
    result = client.identity().agents.verify(
        {"surface": "api", "idempotencyKey": "order-7f3a-0001"}
    )
    assert result["agent"]["classification"] == "verification_failed"
    assert result["proof"]["verifiable"] is False
    assert "token" not in result["proof"]
    assert body_of(transport.last)["agentProof"] == {}
    assert '"agentProof":{}' in transport.last.body


BASE = {"surface": "mcp", "idempotencyKey": "agk_test-0002"}


@pytest.mark.parametrize(
    "extra,message",
    [
        ({"agentProof": {"botTrust": {"token": "x"}}}, "proof_type_unsupported"),
        ({"surface": "browser"}, "surface must be one of api, mcp"),
        ({"idempotencyKey": "short"}, "idempotencyKey has an invalid format"),
        ({"mandateId": MANDATE_ID}, "amount is required with mandateId"),
        ({"amount": "100"}, "amount and currency go together"),
        ({"amount": 125, "currency": "TRY"}, "canonical string in minor units"),
        ({"amount": "12.50", "currency": "TRY"}, "canonical string in minor units"),
        ({"amount": 12.5, "currency": "TRY"}, "canonical string in minor units"),
        ({"mandateId": "not-a-uuid", "amount": "1", "currency": "TRY"}, "mandateId must be a UUID"),
        ({"merchantId": "m_1"}, "does not accept merchantId"),
        ({"context": {"toolName": "bad name"}}, "context.toolName"),
        ({"agentProof": {"httpSignature": {**SIGNATURE, "path": "mcp"}}}, "must start with"),
        ({"consume": "yes"}, "consume must be a boolean"),
    ],
)
def test_verify_refuses_what_the_gateway_refuses_before_sending(client_factory, extra, message):
    transport, client = client_factory()
    with pytest.raises(ConfigurationError, match=message):
        client.identity().agents.verify({**BASE, **extra})
    assert transport.requests_to("/identity/") == []


def test_verify_errors_name_the_field_never_the_value(client_factory):
    transport, client = client_factory()
    secret = "sig1=:c2VjcmV0LXNpZ25hdHVyZQ==:"
    with pytest.raises(ConfigurationError) as caught:
        client.identity().agents.verify(
            {**BASE, "agentProof": {"httpSignature": {**SIGNATURE, "signature": secret * 400}}}
        )
    assert secret not in str(caught.value)
    assert "agentProof.httpSignature.signature" in str(caught.value)
    with pytest.raises(ConfigurationError) as caught:
        client.identity().agents.verify({**BASE, "subjectRef": " customer-with-space "})
    assert "customer-with-space" not in str(caught.value)
    assert "subjectRef" in str(caught.value)
    assert transport.requests_to("/identity/") == []


def test_verify_passes_gateway_errors_through(client_factory):
    transport, client = client_factory(
        json_response(
            error_envelope(
                IdentityAgentErrorCode.VERIFY_IDEMPOTENCY_CONFLICT,
                "Idempotency key was already used with a different request.",
                409,
            ),
            409,
        ),
        json_response(
            error_envelope(
                IdentityAgentErrorCode.VERIFY_VERIFICATION_UNAVAILABLE,
                "Agent verification is temporarily unavailable.",
                503,
            ),
            503,
        ),
    )
    agents = client.identity().agents
    with pytest.raises(ApiError) as caught:
        agents.verify(surface="mcp", idempotency_key="agk_test-0005")
    assert caught.value.status_code == 409
    assert caught.value.code == "identity.agent_verify.idempotency_conflict"
    with pytest.raises(ApiError) as caught:
        agents.verify(surface="mcp", idempotency_key="agk_test-0006")
    assert caught.value.status_code == 503
    assert caught.value.code == "identity.agent_verify.verification_unavailable"
    # A POST without an Idempotency-Key header is sent once: the 503 is not retried.
    assert len(transport.requests_to(VERIFY_PATH)) == 2


def test_create_mandate_sends_string_limits(client_factory):
    transport, client = client_factory(ok(mandate(), code="identity.agent_mandate.created"))
    created = client.identity().agent_mandates.create(
        subject={"type": "account", "id": "customer-test-42"},
        agent={"issuerId": "agent.example", "actorId": "assistant-01"},
        limits={
            "perTransactionMax": "50000",
            "totalMax": "200000",
            "currency": "TRY",
            "maxCount": 10,
        },
        scope={"productContexts": ["direct_api"]},
        valid_until=dt.datetime(2027, 1, 8, 3, 0, tzinfo=dt.timezone(dt.timedelta(hours=3))),
    )
    assert created["documentVerifiable"] is False
    assert "documentJws" not in created
    request = transport.last
    assert (request.method, path_of(request)) == ("POST", MANDATES_PATH)
    body = body_of(request)
    assert body["limits"] == {
        "perTransactionMax": "50000",
        "totalMax": "200000",
        "currency": "TRY",
        "maxCount": 10,
    }
    assert body["validUntil"] == "2027-01-08T00:00:00.000Z"
    assert body["subject"] == {"type": "account", "id": "customer-test-42"}
    assert request.header("Idempotency-Key") is None


VALID_MANDATE = {
    "subject": {"type": "account", "id": "customer-test-42"},
    "agent": {"issuerId": "agent.example"},
    "limits": {"perTransactionMax": "50000", "totalMax": "200000", "currency": "TRY"},
    "validUntil": "2027-01-08T00:00:00Z",
}


@pytest.mark.parametrize(
    "change,message",
    [
        ({"limits": {**VALID_MANDATE["limits"], "perTransactionMax": "300000"}}, "cannot exceed"),
        ({"limits": {**VALID_MANDATE["limits"], "totalMax": 200000}}, "canonical string"),
        ({"limits": {**VALID_MANDATE["limits"], "maxCount": 0}}, "maxCount"),
        ({"subject": {"type": "email", "id": "x"}}, "subject.type must be account"),
        ({"scope": {"productContexts": ["checkout"]}}, r"scope\.productContexts\[0\]"),
        ({"validUntil": None}, "validUntil is required"),
        ({"validUntil": dt.datetime(2027, 1, 8)}, "timezone-aware"),
        ({"merchantId": "m_1"}, "does not accept merchantId"),
    ],
)
def test_create_mandate_refuses_bad_limits_and_fields(client_factory, change, message):
    transport, client = client_factory()
    with pytest.raises(ConfigurationError, match=message):
        client.identity().agent_mandates.create({**VALID_MANDATE, **change})
    assert transport.requests_to("/identity/") == []


def test_get_list_iterate_and_revoke(client_factory):
    page_one = ok(
        [mandate()], pageInfo={"hasMore": True, "nextCursor": "cur_test_2", "totalCount": None}
    )
    page_two = ok([mandate(status="revoked")], pageInfo={"hasMore": False, "nextCursor": None})
    transport, client = client_factory(
        ok(mandate()),
        page_one,
        ok([mandate()], pageInfo={"hasMore": True, "nextCursor": "cur_test_2"}),
        page_two,
        ok(mandate(status="revoked", revokedAt="2026-12-08T11:00:00.000Z")),
        ok(mandate(status="revoked")),
    )
    mandates = client.identity().agent_mandates

    assert mandates.get(MANDATE_ID)["id"] == MANDATE_ID
    assert path_of(transport.last) == f"{MANDATES_PATH}/{MANDATE_ID}"

    first = mandates.list(limit=1, status="active")
    assert transport.last.path == f"{MANDATES_PATH}?limit=1&status=active"
    assert len(first.items) == 1
    assert first.next_cursor == "cur_test_2"
    assert first.has_more is True
    assert first.total_count is None

    statuses = [row["status"] for row in mandates.iterate(limit=1)]
    assert statuses == ["active", "revoked"]
    assert query_of(transport.last)["cursor"] == ["cur_test_2"]

    revoked = mandates.revoke(MANDATE_ID, reason="user_request")
    assert revoked["status"] == "revoked"
    assert (transport.last.method, path_of(transport.last)) == (
        "POST",
        f"{MANDATES_PATH}/{MANDATE_ID}/revoke",
    )
    assert body_of(transport.last) == {"reason": "user_request"}

    mandates.revoke(MANDATE_ID)
    assert transport.last.body == "{}"

    sent = len(transport.requests)
    with pytest.raises(ConfigurationError, match="mandateId must be a UUID"):
        mandates.get("42")
    with pytest.raises(ConfigurationError, match="limit must be an integer"):
        mandates.list(limit=101)
    with pytest.raises(ConfigurationError, match="status must be one of"):
        mandates.list(status="deleted")
    with pytest.raises(ConfigurationError, match="does not accept subjectId"):
        mandates.list(subject_id="x")
    assert len(transport.requests) == sent


@pytest.mark.parametrize("operation", ["get", "revoke", "list"])
def test_a_mandate_that_is_not_found_raises_api_error(client_factory, operation):
    _, client = client_factory(json_response(NOT_FOUND))
    mandates = client.identity().agent_mandates
    with pytest.raises(ApiError) as caught:
        if operation == "list":
            mandates.list()
        else:
            getattr(mandates, operation)(MANDATE_ID)
    assert caught.value.status_code == 404
    assert caught.value.code == IdentityAgentErrorCode.MANDATE_NOT_FOUND
