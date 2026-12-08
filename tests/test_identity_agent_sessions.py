"""Identity agent sessions: ``identity().agents.open_session`` / ``introspect_session`` /
``refresh_session`` / ``end_session`` and ``identity().agent_mandates.list_sessions``.

Contract source: api-gateway ``identity-agent.controller.ts`` (POST
/api/v1/identity/agents/sessions, .../sessions/introspect, .../sessions/{sessionId}/refresh,
.../sessions/{sessionId}/end), ``identity-agent-mandate.controller.ts`` (GET
/api/v1/identity/agent-mandates/{id}/sessions), ``dtos/agent-session.dto.ts``,
``dtos/verify-agent.dto.ts`` (``sessionToken``), ``dtos/query-agent-verification.dto.ts``
(``sessionId``); identity-service ``interfaces/agent-session.interface.ts``,
``services/agent-session.policy.ts``. Same scenarios as the Node SDK
``test/identity-agent-session.test.js``. Every key, id, token, header and reference here is
made up.
"""

from __future__ import annotations

import pytest

from lunixi.errors import ApiError, ConfigurationError
from lunixi.identity import (
    IDENTITY_AGENT_CONSUMPTION_SKIP_REASONS,
    IDENTITY_AGENT_SESSION_BINDINGS,
    IDENTITY_AGENT_SESSION_END_REASONS,
    IDENTITY_AGENT_SESSION_LOOKUP_STATUSES,
    IDENTITY_AGENT_SESSION_OPEN_FIELDS,
    IDENTITY_AGENT_SESSION_REQUESTED_END_REASONS,
    IDENTITY_AGENT_SESSION_STATUSES,
    IDENTITY_AGENT_VERIFY_FIELDS,
    IDENTITY_ROUTES,
    IdentityAgentErrorCode,
)

from .support.recording_transport import json_response
from .support.wire import assert_unsigned, body_of, path_of, query_of

MANDATE_ID = "3b2e8f4a-1c5d-4e7f-9a0b-c1d2e3f4a5b6"
SESSION_ID = "6d1f2a3b-4c5d-4e6f-8a7b-9c0d1e2f3a4b"
SESSIONS_PATH = "/api/v1/identity/agents/sessions"
TOKEN = "ags_" + "Z" * 20 + "q" * 23

SIGNATURE = {
    "signature": "sig1=:ZmFrZS1zaWduYXR1cmUtZm9yLXRlc3Rz:",
    "signatureInput": (
        'sig1=("@method" "@authority" "@path" "signature-agent");created=1765180800;'
        'nonce="n-test-1";keyid="kid-test";tag="web-bot-auth"'
    ),
    "signatureAgent": '"https://agent.example"',
    "method": "POST",
    "authority": "shop.example.com",
    "path": "/login",
}

OPEN_REQUEST = {
    "agentProof": {"httpSignature": SIGNATURE},
    "surface": "api",
    "mandateId": MANDATE_ID,
    "subjectRef": "customer-001",
    "idempotencyKey": "login-test-0001",
    "ttlSeconds": 900,
    "idleTimeoutSeconds": 300,
    "context": {"toolName": "login"},
}

SESSION_VIEW = {
    "id": SESSION_ID,
    "mandateId": MANDATE_ID,
    "status": "active",
    "endReason": None,
    "agent": {"issuerId": "https://agent.example", "keyId": "kid-test"},
    "verificationId": "agv_0123456789abcdef0123456789abcdef",
    "subjectErased": False,
}


def ok(data, **extra):
    body = {"success": True, "data": data}
    body.update(extra)
    return json_response(body)


def test_open_session_posts_the_login_body_and_returns_the_token_once(client_factory):
    session = {
        "opened": True,
        "id": SESSION_ID,
        "mandateId": MANDATE_ID,
        "token": TOKEN,
        "tokenReturned": True,
        "expiresAt": "2026-12-08T10:15:00.000Z",
        "idleExpiresAt": "2026-12-08T10:05:00.000Z",
    }
    transport, client = client_factory(ok({"replayed": False, "session": session}))
    opened = client.identity().agents.open_session(OPEN_REQUEST)
    request = transport.last
    assert (request.method, path_of(request)) == ("POST", SESSIONS_PATH)
    assert request.header("Idempotency-Key") is None
    assert_unsigned(request)
    assert body_of(request) == OPEN_REQUEST
    assert opened["session"]["opened"] is True
    assert opened["session"]["token"] == TOKEN
    assert "ags_" not in request.url


def test_open_session_accepts_snake_case_names(client_factory):
    transport, client = client_factory(
        ok({"session": {"opened": False, "reason": "session_limit"}})
    )
    answer = client.identity().agents.open_session(
        agent_proof={"httpSignature": SIGNATURE},
        surface="mcp",
        mandate_id=MANDATE_ID,
        subject_ref="customer-001",
        idempotency_key="login-test-0002",
        idle_timeout_seconds=60,
    )
    assert answer["session"] == {"opened": False, "reason": "session_limit"}
    assert body_of(transport.last)["idleTimeoutSeconds"] == 60


def test_open_session_replay_has_no_token(client_factory):
    replay = {
        "opened": True,
        "id": SESSION_ID,
        "mandateId": MANDATE_ID,
        "tokenReturned": False,
        "expiresAt": "2026-12-08T10:15:00.000Z",
        "idleExpiresAt": None,
    }
    _, client = client_factory(ok({"replayed": True, "session": replay}))
    again = client.identity().agents.open_session(OPEN_REQUEST)
    assert again["replayed"] is True
    assert again["session"]["tokenReturned"] is False
    assert "token" not in again["session"]


@pytest.mark.parametrize(
    "change, message",
    [
        ({"agentProof": None}, "agentProof is required"),
        ({"subjectRef": None}, "subjectRef is required"),
        ({"idempotencyKey": None}, "idempotencyKey is required"),
        ({"mandateId": None}, "mandateId must be a UUID"),
        ({"surface": "web"}, "surface must be one of"),
        ({"ttlSeconds": 59}, "ttlSeconds must be an integer from 60 to 86400"),
        ({"ttlSeconds": 86401}, "ttlSeconds must be an integer from 60 to 86400"),
        ({"idleTimeoutSeconds": 3601}, "idleTimeoutSeconds must be an integer from 60 to 3600"),
        ({"context": {"productContext": "kyc"}}, "context does not accept productContext"),
        ({"consume": True}, "does not accept consume"),
    ],
)
def test_open_session_refuses_what_the_gateway_refuses(client_factory, change, message):
    transport, client = client_factory()
    request = {**OPEN_REQUEST, **change}
    with pytest.raises(ConfigurationError, match=message):
        client.identity().agents.open_session(request)
    assert transport.requests_to("/identity/") == []


def test_introspect_session_sends_the_token_in_the_body(client_factory):
    found = {
        "session": {"status": "active", "id": SESSION_ID, "binding": "matched"},
        "checkedAt": "2026-12-08T10:05:00.000Z",
    }
    transport, client = client_factory(
        ok(found), ok({"session": {"status": "not_found"}, "checkedAt": "2026-12-08T10:05:00Z"})
    )
    agents = client.identity().agents
    answer = agents.introspect_session(
        session_token=TOKEN, agent_proof={"httpSignature": SIGNATURE}
    )
    assert path_of(transport.last) == f"{SESSIONS_PATH}/introspect"
    assert body_of(transport.last) == {
        "sessionToken": TOKEN,
        "agentProof": {"httpSignature": SIGNATURE},
    }
    assert answer["session"]["binding"] == "matched"
    agents.introspect_session({"sessionToken": TOKEN})
    assert body_of(transport.last) == {"sessionToken": TOKEN}


def test_a_malformed_token_is_refused_naming_the_field_never_the_token(client_factory):
    transport, client = client_factory()
    agents = client.identity().agents
    secret = "ags_not-a-real-token-but-secret"
    for run in (
        lambda: agents.introspect_session(session_token=secret),
        lambda: agents.verify(
            {"surface": "mcp", "idempotencyKey": "verify-test-0001", "sessionToken": secret}
        ),
    ):
        with pytest.raises(
            ConfigurationError, match="sessionToken has an invalid format"
        ) as caught:
            run()
        assert secret not in str(caught.value)
    with pytest.raises(ConfigurationError, match="sessionToken is required"):
        agents.introspect_session({})
    assert transport.requests_to("/identity/") == []


def test_verify_sends_session_token_and_the_answer_carries_session_evidence(client_factory):
    answer = {
        "mandateReservation": {
            "requested": True,
            "performed": False,
            "skippedReason": "session_not_active",
        },
        "session": {"status": "expired", "binding": "matched"},
    }
    transport, client = client_factory(ok(answer))
    result = client.identity().agents.verify(
        agent_proof={"httpSignature": SIGNATURE},
        surface="mcp",
        idempotency_key="verify-test-0001",
        mandate_id=MANDATE_ID,
        action="account.balance_read",
        subject_ref="customer-001",
        reserve=True,
        session_token=TOKEN,
    )
    assert body_of(transport.last)["sessionToken"] == TOKEN
    assert result["session"]["status"] == "expired"
    assert "sessionToken" in IDENTITY_AGENT_VERIFY_FIELDS


def test_refresh_and_end_post_to_the_session_routes(client_factory):
    transport, client = client_factory(
        ok({"refreshed": True, "replayed": False, "session": SESSION_VIEW}),
        ok({"ended": True, "session": {**SESSION_VIEW, "status": "ended", "endReason": "logout"}}),
        ok({"ended": False, "session": SESSION_VIEW}),
    )
    agents = client.identity().agents
    refreshed = agents.refresh_session(
        SESSION_ID, idempotency_key="refresh-test-0001", ttl_seconds=1800
    )
    assert (transport.last.method, path_of(transport.last)) == (
        "POST",
        f"{SESSIONS_PATH}/{SESSION_ID}/refresh",
    )
    assert body_of(transport.last) == {"idempotencyKey": "refresh-test-0001", "ttlSeconds": 1800}
    assert refreshed["refreshed"] is True

    ended = agents.end_session(SESSION_ID)
    assert path_of(transport.last) == f"{SESSIONS_PATH}/{SESSION_ID}/end"
    assert transport.last.body == "{}"
    assert ended["ended"] is True
    agents.end_session(SESSION_ID, end_reason="ended_by_merchant")
    assert body_of(transport.last) == {"endReason": "ended_by_merchant"}

    sent = len(transport.requests)
    with pytest.raises(ConfigurationError, match="sessionId must be a UUID"):
        agents.refresh_session("42", idempotency_key="refresh-test-0001")
    with pytest.raises(ConfigurationError, match="idempotencyKey is required"):
        agents.refresh_session(SESSION_ID)
    with pytest.raises(ConfigurationError, match="ttlSeconds"):
        agents.refresh_session(SESSION_ID, idempotency_key="refresh-test-0001", ttl_seconds=10)
    with pytest.raises(
        ConfigurationError, match="endReason must be one of logout, ended_by_merchant"
    ):
        agents.end_session(SESSION_ID, end_reason="expired")
    assert len(transport.requests) == sent


@pytest.mark.parametrize("status", [404, 200])
def test_a_session_that_is_not_found_raises_api_error(client_factory, status):
    not_found = {
        "success": False,
        "code": "identity.agent_session.not_found",
        "message": "Agent session not found.",
        "meta": {"statusCode": 404},
    }
    _, client = client_factory(json_response(not_found, status))
    with pytest.raises(ApiError) as caught:
        client.identity().agents.end_session(SESSION_ID)
    assert caught.value.status_code == 404
    assert caught.value.code == IdentityAgentErrorCode.SESSION_NOT_FOUND


def test_list_sessions_and_verifications_by_session_id(client_factory):
    page = ok(
        [SESSION_VIEW], pageInfo={"hasMore": True, "nextCursor": "cur_test_2", "totalCount": None}
    )
    empty = ok([], pageInfo={"hasMore": False, "nextCursor": None, "totalCount": None})
    transport, client = client_factory(page, empty)
    listed = client.identity().agent_mandates.list_sessions(MANDATE_ID, limit=10, status="active")
    assert path_of(transport.last) == f"/api/v1/identity/agent-mandates/{MANDATE_ID}/sessions"
    assert query_of(transport.last) == {"limit": ["10"], "status": ["active"]}
    assert listed.items == [SESSION_VIEW]
    assert listed.next_cursor == "cur_test_2"
    assert listed.has_more is True

    client.identity().agents.list_verifications(session_id=SESSION_ID)
    assert query_of(transport.last) == {"sessionId": [SESSION_ID]}

    sent = len(transport.requests)
    with pytest.raises(ConfigurationError, match="status must be one of active, ended, expired"):
        client.identity().agent_mandates.list_sessions(MANDATE_ID, status="not_found")
    with pytest.raises(ConfigurationError, match="limit must be an integer"):
        client.identity().agent_mandates.list_sessions(MANDATE_ID, limit=0)
    with pytest.raises(ConfigurationError, match="sessionId must be a UUID"):
        client.identity().agents.list_verifications(session_id="x")
    assert len(transport.requests) == sent


def test_session_value_lists_follow_the_server_lists():
    assert IDENTITY_AGENT_SESSION_STATUSES == ("active", "ended", "expired")
    assert IDENTITY_AGENT_SESSION_LOOKUP_STATUSES == ("active", "ended", "expired", "not_found")
    assert IDENTITY_AGENT_SESSION_END_REASONS == (
        "logout",
        "mandate_revoked",
        "subject_erased",
        "expired",
        "idle_timeout",
        "ended_by_merchant",
    )
    assert IDENTITY_AGENT_SESSION_REQUESTED_END_REASONS == ("logout", "ended_by_merchant")
    assert IDENTITY_AGENT_SESSION_BINDINGS == (
        "matched",
        "issuer_mismatch",
        "key_mismatch",
        "proof_failed",
        "proof_missing",
    )
    assert IDENTITY_AGENT_CONSUMPTION_SKIP_REASONS[5:] == (
        "session_not_active",
        "session_binding_mismatch",
        "session_limit",
        "catalog_version_unsupported",
        "agent_operations_suspended",
    )
    assert IDENTITY_AGENT_SESSION_OPEN_FIELDS[:5] == (
        "agentProof",
        "surface",
        "mandateId",
        "subjectRef",
        "idempotencyKey",
    )
    assert IDENTITY_ROUTES["openAgentSession"]["path"] == SESSIONS_PATH
    assert IDENTITY_ROUTES["listAgentMandateSessions"]["path"] == (
        "/api/v1/identity/agent-mandates/:mandateId/sessions"
    )
