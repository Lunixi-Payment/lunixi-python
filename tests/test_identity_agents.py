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
    IDENTITY_AGENT_ACTION_CATALOG_VERSION,
    IDENTITY_AGENT_ACTION_FAMILIES,
    IDENTITY_AGENT_ACTION_LIMIT_FORMS,
    IDENTITY_AGENT_ACTION_NATURES,
    IDENTITY_AGENT_ACTION_RISKS,
    IDENTITY_AGENT_ACTIONS,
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
        agent={"issuerId": "agent.example"},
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
    assert body["agent"] == {"issuerId": "agent.example"}
    assert request.header("Idempotency-Key") is None
    # A mandate created earlier with an actor still reads it.
    assert created["agent"]["actorId"] == "assistant-01"


@pytest.mark.parametrize(
    "agent",
    [
        {"issuerId": "agent.example", "actorId": "assistant-secret-01"},
        {"issuerId": "agent.example", "actor_id": "assistant-secret-01"},
        {"issuerId": "agent.example", "actorId": None},
    ],
)
@pytest.mark.parametrize("operation", ["create", "create_confirmation_challenge"])
def test_create_mandate_refuses_agent_actor_id_naming_the_field(client_factory, agent, operation):
    transport, client = client_factory()
    with pytest.raises(ConfigurationError) as caught:
        getattr(client.identity().agent_mandates, operation)({**VALID_MANDATE, "agent": agent})
    assert str(caught.value) == (
        "agent.actorId is not supported: a mandate is granted to the publisher's agent "
        "(agent.issuerId)."
    )
    assert "assistant-secret-01" not in str(caught.value)
    assert transport.requests_to("/identity/") == []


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


@pytest.mark.parametrize("status", [404, 200])
@pytest.mark.parametrize("operation", ["get", "revoke", "list"])
def test_a_mandate_that_is_not_found_raises_api_error(client_factory, operation, status):
    # The gateway answers HTTP 404; an HTTP 200 envelope with success: false is raised the same way.
    _, client = client_factory(json_response(NOT_FOUND, status))
    mandates = client.identity().agent_mandates
    with pytest.raises(ApiError) as caught:
        if operation == "list":
            mandates.list()
        else:
            getattr(mandates, operation)(MANDATE_ID)
    assert caught.value.status_code == 404
    assert caught.value.code == IdentityAgentErrorCode.MANDATE_NOT_FOUND


# ── Action scope and two-step reservation ───────────────────────────────────

RESERVATION_ID = "7c9e6679-7425-40de-944b-e07fc1f90ae7"
RESERVATIONS_PATH = "/api/v1/identity/agents/reservations"
DIGEST = "sha256:" + "0a" * 32


def test_verify_sends_reserve_action_digest_and_scope_context(client_factory):
    reservation = {
        "requested": True,
        "performed": True,
        "outcome": "allowed",
        "reservationId": RESERVATION_ID,
        "expiresAt": "2026-12-08T10:05:00.000Z",
        "reservationStatus": "reserved",
        "status": "active",
        "availableTotal": "187500",
    }
    transport, client = client_factory(ok(verification(mandateReservation=reservation)))
    context = {
        "toolName": "create_transfer",
        "recipientRef": "TR000000000000000000000001",
        "accountRef": "account-001",
        "lookbackDays": 0,
        "instrumentRef": "card-001",
        "institutionRef": "institution-001",
    }
    result = client.identity().agents.verify(
        agent_proof={"httpSignature": SIGNATURE},
        surface="mcp",
        idempotency_key="agk_test-0101",
        mandate_id=MANDATE_ID,
        amount="12500",
        currency="TRY",
        subject_ref="customer-001",
        context=context,
        reserve=True,
        reserve_ttl_seconds=120,
        action="transfer.fast",
        arguments_digest=DIGEST,
    )
    assert result["mandateReservation"]["reservationId"] == RESERVATION_ID
    body = body_of(transport.last)
    assert body["reserve"] is True
    assert body["reserveTtlSeconds"] == 120
    assert body["action"] == "transfer.fast"
    assert body["argumentsDigest"] == DIGEST
    assert "consume" not in body
    assert body["context"] == context


@pytest.mark.parametrize("action", ["account.balance_read", "custom:loyalty.redeem"])
def test_verify_accepts_mandate_id_without_amount_when_action_is_given(client_factory, action):
    transport, client = client_factory(ok(verification()))
    client.identity().agents.verify(
        surface="api",
        idempotency_key="agk-0000-0102",
        mandate_id=MANDATE_ID,
        action=action,
    )
    body = body_of(transport.last)
    assert "amount" not in body
    assert body["action"] == action


@pytest.mark.parametrize(
    "extra,message",
    [
        ({"reserve": True, "consume": True}, "reserve and consume cannot both be true"),
        ({"reserveTtlSeconds": 60}, "reserveTtlSeconds is only accepted with reserve"),
        ({"reserve": False, "reserveTtlSeconds": 60}, "only accepted with reserve"),
        (
            {"reserve": True, "reserveTtlSeconds": 9},
            "reserveTtlSeconds must be an integer from 10 to 900",
        ),
        ({"reserve": True, "reserveTtlSeconds": 901}, "from 10 to 900"),
        ({"reserve": True, "reserveTtlSeconds": 30.0}, "from 10 to 900"),
        ({"reserve": True, "reserveTtlSeconds": True}, "from 10 to 900"),
        ({"reserve": "yes"}, "reserve must be a boolean"),
        ({"action": "Transfer.Fast"}, "action has an invalid format"),
        ({"action": "transfer"}, "action has an invalid format"),
        ({"action": "custom:"}, "action has an invalid format"),
        ({"argumentsDigest": "sha256:" + "0A" * 32}, "argumentsDigest has an invalid format"),
        (
            {"argumentsDigest": "sha256:" + "0a" * 32 + "\n"},
            "argumentsDigest has an invalid format",
        ),
        ({"mandateId": MANDATE_ID}, "amount is required with mandateId unless action is given"),
        ({"action": "transfer.fast", "amount": "100"}, "amount and currency go together"),
        (
            {"context": {"lookbackDays": 3661}},
            "context.lookbackDays must be an integer from 0 to 3660",
        ),
        ({"context": {"lookbackDays": "30"}}, "context.lookbackDays"),
        ({"context": {"accountRef": " account-001"}}, "context.accountRef has an invalid format"),
        ({"context": {"instrumentRef": "x" * 257}}, "context.instrumentRef is longer than 256"),
        ({"context": {"institutionRef": 42}}, "context.institutionRef must be a string"),
        ({"context": {"merchantRef": "x"}}, "context does not accept merchantRef"),
    ],
)
def test_verify_refuses_bad_reserve_action_digest_and_context(client_factory, extra, message):
    transport, client = client_factory()
    with pytest.raises(ConfigurationError, match=message):
        client.identity().agents.verify({**BASE, **extra})
    assert transport.requests_to("/identity/") == []


STEP = {
    "mandateId": MANDATE_ID,
    "reservationId": RESERVATION_ID,
    "outcome": "committed",
    "applied": True,
    "replayed": False,
    "reservationStatus": "committed",
    "status": "active",
    "consumedTotal": "12500",
    "consumedCount": 1,
    "availableTotal": "187500",
}


def test_commit_and_release_reservation_post_to_the_reservation_routes(client_factory):
    transport, client = client_factory(
        ok(STEP, code="identity.agent_mandate.reservation_committed"),
        ok(
            {**STEP, "outcome": "reservation_committed", "applied": False},
            code="identity.agent_mandate.release_rejected",
        ),
        ok(STEP),
    )
    agents = client.identity().agents
    committed = agents.commit_reservation(
        RESERVATION_ID, amount="12500", arguments_digest=DIGEST, idempotency_key="commit-test-0001"
    )
    assert committed["applied"] is True
    request = transport.last
    assert (request.method, path_of(request)) == (
        "POST",
        f"{RESERVATIONS_PATH}/{RESERVATION_ID}/commit",
    )
    assert body_of(request) == {
        "amount": "12500",
        "argumentsDigest": DIGEST,
        "idempotencyKey": "commit-test-0001",
    }
    assert request.header("Idempotency-Key") is None

    released = agents.release_reservation(RESERVATION_ID, {"idempotencyKey": "release-test-0001"})
    assert released["applied"] is False
    assert released["outcome"] == "reservation_committed"
    assert path_of(transport.last) == f"{RESERVATIONS_PATH}/{RESERVATION_ID}/release"
    assert body_of(transport.last) == {"idempotencyKey": "release-test-0001"}

    agents.commit_reservation(RESERVATION_ID, idempotency_key="commit-test-0002")
    assert body_of(transport.last) == {"idempotencyKey": "commit-test-0002"}
    assert IDENTITY_ROUTES["commitAgentReservation"]["path"] == (
        "/api/v1/identity/agents/reservations/:reservationId/commit"
    )
    assert IDENTITY_ROUTES["releaseAgentReservation"]["path"] == (
        "/api/v1/identity/agents/reservations/:reservationId/release"
    )


@pytest.mark.parametrize(
    "operation,reservation_id,options,message",
    [
        (
            "commit",
            "not-a-uuid",
            {"idempotencyKey": "commit-test-0003"},
            "reservationId must be a UUID",
        ),
        ("commit", RESERVATION_ID, {}, "idempotencyKey is required"),
        (
            "commit",
            RESERVATION_ID,
            {"idempotencyKey": "commit-test-0004", "amount": 12500},
            "canonical string",
        ),
        (
            "commit",
            RESERVATION_ID,
            {"idempotencyKey": "commit-test-0005", "amount": "0"},
            "canonical string",
        ),
        (
            "commit",
            RESERVATION_ID,
            {"idempotencyKey": "commit-test-0006", "argumentsDigest": "md5:00"},
            "argumentsDigest has an invalid format",
        ),
        (
            "commit",
            RESERVATION_ID,
            {"idempotencyKey": "commit-test-0007", "merchantId": "m_1"},
            "does not accept merchantId",
        ),
        (
            "release",
            RESERVATION_ID,
            {"idempotencyKey": "short"},
            "idempotencyKey has an invalid format",
        ),
        (
            "release",
            RESERVATION_ID,
            {"idempotencyKey": "release-test-0002", "amount": "1"},
            "does not accept amount",
        ),
        ("release", 42, {"idempotencyKey": "release-test-0003"}, "reservationId must be a UUID"),
    ],
)
def test_commit_and_release_refuse_bad_input(
    client_factory, operation, reservation_id, options, message
):
    transport, client = client_factory()
    agents = client.identity().agents
    method = agents.commit_reservation if operation == "commit" else agents.release_reservation
    with pytest.raises(ConfigurationError, match=message):
        method(reservation_id, options)
    assert transport.requests_to("/identity/") == []


@pytest.mark.parametrize("status", [404, 200])
def test_a_reservation_that_is_not_found_raises_api_error(client_factory, status):
    not_found = {
        "success": False,
        "code": "identity.agent_mandate.reservation_not_found",
        "message": "Agent mandate reservation not found.",
        "meta": {"statusCode": 404},
    }
    _, client = client_factory(json_response(not_found, status))
    with pytest.raises(ApiError) as caught:
        client.identity().agents.commit_reservation(
            RESERVATION_ID, idempotency_key="commit-test-0008"
        )
    assert caught.value.status_code == 404
    assert caught.value.code == IdentityAgentErrorCode.RESERVATION_NOT_FOUND


def test_create_mandate_sends_actions_tools_audience_velocity_and_confirmation_above(
    client_factory,
):
    transport, client = client_factory(ok(mandate(actionCatalogVersion=1)))
    actions = [
        {
            "code": "transfer.fast",
            "limits": {
                "perTransactionMax": "25000",
                "totalMax": "100000",
                "maxCount": 20,
                "allowList": {
                    "recipientRefs": ["TR000000000000000000000001"],
                    "institutionRefs": ["institution-001"],
                },
            },
            "requiresConfirmation": True,
        },
        {
            "code": "account.transactions_read",
            "limits": {"dataScope": {"accountRefs": ["account-001"], "lookbackDays": 90}},
        },
        {
            "code": "custom:loyalty.redeem",
            "attributes": {
                "nature": "commitment",
                "limitForms": ["count"],
                "risk": "low",
                "reversible": True,
            },
        },
    ]
    velocity = [
        {"windowSeconds": 86400, "maxAmount": "100000", "maxCount": 10},
        {"windowSeconds": 60, "maxCount": 2},
    ]
    client.identity().agent_mandates.create(
        {
            **VALID_MANDATE,
            "actions": actions,
            "tools": ["create_transfer", "read_transactions"],
            "audience": "mcp.example.com",
            "velocity": velocity,
            "confirmationAbove": "0",
        }
    )
    body = body_of(transport.last)
    assert body["actions"] == actions
    assert body["tools"] == ["create_transfer", "read_transactions"]
    assert body["audience"] == "mcp.example.com"
    assert body["velocity"] == velocity
    assert body["confirmationAbove"] == "0"
    assert '"maxAmount":"100000"' in transport.last.body


@pytest.mark.parametrize(
    "change,message",
    [
        ({"actions": []}, "actions must be a list of 1 to 50 entries"),
        (
            {"actions": [{"code": f"custom:a{index}"} for index in range(51)]},
            "actions must be a list of 1 to 50",
        ),
        ({"actions": [{}]}, r"actions\[0\]\.code is required"),
        ({"actions": [{"code": "Transfer.fast"}]}, r"actions\[0\]\.code has an invalid format"),
        (
            {"actions": [{"code": "transfer.fast"}, {"code": "transfer.fast"}]},
            r"actions\[1\]\.code is listed twice",
        ),
        (
            {"actions": [{"code": "transfer.fast", "scope": {}}]},
            r"actions\[0\] does not accept scope",
        ),
        (
            {"actions": [{"code": "custom:x", "attributes": {"nature": "gift"}}]},
            "attributes.nature must be one of",
        ),
        (
            {"actions": [{"code": "custom:x", "attributes": {"limitForms": []}}]},
            "attributes.limitForms must be a list of 1 to 4",
        ),
        (
            {"actions": [{"code": "custom:x", "attributes": {"limitForms": ["time"]}}]},
            r"limitForms\[0\] must be one of",
        ),
        (
            {"actions": [{"code": "custom:x", "attributes": {"risk": "extreme"}}]},
            "attributes.risk must be one of",
        ),
        (
            {"actions": [{"code": "custom:x", "attributes": {"reversible": "no"}}]},
            "attributes.reversible must be a boolean",
        ),
        (
            {"actions": [{"code": "transfer.fast", "limits": {"perTransactionMax": 100}}]},
            "canonical string",
        ),
        (
            {
                "actions": [
                    {
                        "code": "transfer.fast",
                        "limits": {"perTransactionMax": "300", "totalMax": "200"},
                    }
                ]
            },
            "cannot exceed",
        ),
        (
            {"actions": [{"code": "transfer.fast", "limits": {"maxCount": 0}}]},
            "limits.maxCount must be an integer from 1 to 1000000",
        ),
        (
            {"actions": [{"code": "account.balance_read", "limits": {"dataScope": {}}}]},
            "dataScope needs accountRefs or lookbackDays",
        ),
        (
            {
                "actions": [
                    {"code": "account.balance_read", "limits": {"dataScope": {"lookbackDays": 0}}}
                ]
            },
            "lookbackDays must be an integer from 1 to 3660",
        ),
        (
            {
                "actions": [
                    {"code": "account.balance_read", "limits": {"dataScope": {"accountRefs": []}}}
                ]
            },
            "accountRefs must be a list of 1 to 50",
        ),
        (
            {"actions": [{"code": "transfer.fast", "limits": {"allowList": {}}}]},
            "allowList needs recipientRefs",
        ),
        (
            {
                "actions": [
                    {"code": "transfer.fast", "limits": {"allowList": {"recipientRefs": [" x"]}}}
                ]
            },
            r"recipientRefs\[0\] has an invalid format",
        ),
        (
            {"actions": [{"code": "transfer.fast", "requiresConfirmation": 1}]},
            "requiresConfirmation must be a boolean",
        ),
        ({"tools": []}, "tools must be a list of 1 to 50 entries"),
        ({"tools": ["bad tool"]}, r"tools\[0\] has an invalid format"),
        ({"audience": "a" * 261}, "audience is longer than 260"),
        ({"velocity": []}, "velocity must be a list of 1 to 5 entries"),
        (
            {"velocity": [{"windowSeconds": 59, "maxCount": 1}]},
            "windowSeconds must be an integer from 60 to 2678400",
        ),
        ({"velocity": [{"windowSeconds": 2678401, "maxCount": 1}]}, "from 60 to 2678400"),
        ({"velocity": [{"windowSeconds": 3600}]}, r"velocity\[0\] needs maxAmount or maxCount"),
        (
            {
                "velocity": [
                    {"windowSeconds": 3600, "maxCount": 1},
                    {"windowSeconds": 3600, "maxCount": 2},
                ]
            },
            r"velocity\[1\]\.windowSeconds is listed twice",
        ),
        ({"velocity": [{"windowSeconds": 3600, "maxAmount": 100}]}, "canonical string"),
        ({"confirmationAbove": 0}, "confirmationAbove must be a canonical string"),
        ({"confirmationAbove": "-1"}, "confirmationAbove must be a canonical string"),
        ({"confirmationAbove": "01"}, "confirmationAbove must be a canonical string"),
    ],
)
def test_create_mandate_refuses_bad_scope_fields(client_factory, change, message):
    transport, client = client_factory()
    with pytest.raises(ConfigurationError, match=message):
        client.identity().agent_mandates.create({**VALID_MANDATE, **change})
    assert transport.requests_to("/identity/") == []


def test_action_catalog_constants():
    assert IDENTITY_AGENT_ACTION_CATALOG_VERSION == 2
    assert len(IDENTITY_AGENT_ACTION_FAMILIES) == 14
    assert IDENTITY_AGENT_ACTION_FAMILIES[-1] == "auth"
    assert len(IDENTITY_AGENT_ACTIONS) == 76
    assert len(set(IDENTITY_AGENT_ACTIONS)) == 76
    assert IDENTITY_AGENT_ACTIONS[0] == "account.balance_read"
    assert IDENTITY_AGENT_ACTIONS[69] == "support.document_request"
    assert IDENTITY_AGENT_ACTIONS[70:] == (
        "auth.login",
        "auth.token_refresh",
        "auth.logout",
        "auth.signup",
        "auth.password_reset",
        "auth.session_list",
    )
    for code in IDENTITY_AGENT_ACTIONS:
        assert code.split(".")[0] in IDENTITY_AGENT_ACTION_FAMILIES, code
    assert IDENTITY_AGENT_ACTION_NATURES == (
        "money_movement",
        "commitment",
        "setting_change",
        "data_read",
        "access",
    )
    assert IDENTITY_AGENT_ACTION_LIMIT_FORMS == ("amount", "count", "data_scope", "allow_list")
    assert IDENTITY_AGENT_ACTION_RISKS == ("low", "medium", "high")
