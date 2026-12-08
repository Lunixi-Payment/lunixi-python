"""Identity agents: bulk revoke and emergency stop (P18), delegation chain (P20), agent history
and trust layers (P19), endpoint domains (K11), the shared publisher directory (P21) and
no-money mandates.

Contract source: api-gateway ``identity-agent-mandate.controller.ts``,
``identity-agent.controller.ts``, ``dtos/create-agent-mandate.dto.ts``,
``dtos/agent-policy.dto.ts``, ``dtos/verify-agent.dto.ts``, ``dtos/agent-registry.dto.ts``;
identity-service ``agent-endpoint-domain.policy.ts``. Same scenarios as the Node SDK
``test/identity-agent-controls.test.js``. Every id, key, domain and reference here is made up.
"""

from __future__ import annotations

import pytest

from lunixi.errors import ApiError, ConfigurationError
from lunixi.identity import (
    IDENTITY_AGENT_CONSUMPTION_SKIP_REASONS,
    IDENTITY_AGENT_DELEGATION_MAX_DEPTH,
    IDENTITY_AGENT_DELEGATION_REFUSAL_REASONS,
    IDENTITY_AGENT_MANDATE_CREATE_FIELDS,
    IDENTITY_AGENT_MANDATE_REASON_CODES,
    IDENTITY_AGENT_MANDATE_SEARCH_FIELDS,
    IDENTITY_AGENT_RECOMMENDATION_REASON_CODES,
    IDENTITY_AGENT_RESERVATION_OUTCOMES,
    IDENTITY_AGENT_RESERVATION_RELEASE_REASONS,
    IDENTITY_AGENT_REVOKE_ALL_BATCH_LIMIT,
    IDENTITY_AGENT_VERIFY_INCLUDE_VALUES,
    IDENTITY_ROUTES,
    IdentityAgentErrorCode,
)

from .support.recording_transport import json_response
from .support.wire import body_of, path_of, query_of

MANDATE_ID = "3b2e8f4a-1c5d-4e7f-9a0b-c1d2e3f4a5b6"
DOMAIN_ID = "5d6e7f80-9a1b-4c2d-8e3f-4a5b6c7d8e9f"
SUBJECT = "customer-test-001"
AGENTS_PATH = "/api/v1/identity/agents"
MANDATES_PATH = "/api/v1/identity/agent-mandates"
PROOF = {
    "httpSignature": {
        "signature": "sig1=:dGVzdA==:",
        "signatureInput": 'sig1=("@method" "@authority" "@path");created=1765180800;nonce="n1";keyid="k1";tag="web-bot-auth"',
        "signatureAgent": '"https://agent.example"',
        "method": "POST",
        "authority": "mcp.shop.example",
        "path": "/mcp",
    }
}
MANDATE_REQUEST = {
    "subject": {"type": "account", "id": SUBJECT},
    "agent": {"issuerId": "agent.example.com"},
    "limits": {"perTransactionMax": "50000", "totalMax": "200000", "currency": "TRY"},
    "validUntil": "2027-01-08T00:00:00Z",
}


def ok(data):
    return json_response({"success": True, "data": data})


def identity_calls(transport):
    return [r for r in transport.requests if "/identity/" in path_of(r)]


def test_value_lists_append_the_new_members_in_server_order():
    assert IDENTITY_AGENT_MANDATE_REASON_CODES[-4:] == (
        "agent_operations_suspended",
        "issuer_inactive",
        "parent_not_active",
        "amount_not_allowed",
    )
    assert IDENTITY_AGENT_RESERVATION_OUTCOMES[-3:] == (
        "agent_operations_suspended",
        "issuer_inactive",
        "parent_not_active",
    )
    assert IDENTITY_AGENT_CONSUMPTION_SKIP_REASONS[-1] == "agent_operations_suspended"
    assert IDENTITY_AGENT_RECOMMENDATION_REASON_CODES[-1] == "agent_operations_suspended"
    assert IDENTITY_AGENT_RESERVATION_RELEASE_REASONS[-1] == "mandate_revoked"
    assert IDENTITY_AGENT_VERIFY_INCLUDE_VALUES == ("trust", "agentHistory")
    assert IDENTITY_AGENT_MANDATE_CREATE_FIELDS[-3:] == ("integrity", "delegation", "confirmation")
    assert len(IDENTITY_AGENT_DELEGATION_REFUSAL_REASONS) == 17
    assert IDENTITY_AGENT_DELEGATION_MAX_DEPTH == 3
    assert IDENTITY_AGENT_REVOKE_ALL_BATCH_LIMIT == 500
    assert (
        IdentityAgentErrorCode.MANDATE_DELEGATION_REFUSED
        == "identity.agent_mandate.delegation_refused"
    )
    assert IDENTITY_ROUTES["setAgentEmergencyStop"]["method"] == "PUT"
    assert IDENTITY_ROUTES["removeAgentEndpointDomain"]["method"] == "DELETE"
    assert "limits" not in IDENTITY_ROUTES["createAgentMandate"]["required"]


def test_revoke_all_sends_exactly_one_selector(client_factory):
    result = {"selector": "issuer", "mandatesRevoked": 2, "hasMore": False, "batchLimit": 500}
    transport, client = client_factory(ok(result))
    mandates = client.identity().agent_mandates
    assert (
        mandates.revoke_all({"issuerId": "agent.example.com", "reason": "publisher_incident"})
        == result
    )
    assert (transport.last.method, path_of(transport.last)) == (
        "POST",
        f"{MANDATES_PATH}/revoke-all",
    )
    assert body_of(transport.last) == {
        "issuerId": "agent.example.com",
        "reason": "publisher_incident",
    }
    with pytest.raises(ConfigurationError, match="Exactly one of subjectRef or issuerId"):
        mandates.revoke_all({})
    with pytest.raises(ConfigurationError) as caught:
        mandates.revoke_all(subject_ref=SUBJECT, issuer_id="agent.example.com")
    assert SUBJECT not in str(caught.value)
    with pytest.raises(ConfigurationError, match="issuerId has an invalid format"):
        mandates.revoke_all(issuer_id="bad issuer")
    assert len(identity_calls(transport)) == 1


def test_search_posts_the_customer_id_in_the_body_and_returns_a_page(client_factory):
    page = json_response(
        {
            "success": True,
            "data": [{"id": MANDATE_ID, "status": "active"}],
            "pageInfo": {"hasMore": True, "nextCursor": "cur_test_2", "totalCount": None},
        }
    )
    empty = json_response({"success": True, "data": [], "pageInfo": {"hasMore": False}})
    transport, client = client_factory(page, empty)
    mandates = client.identity().agent_mandates
    found = mandates.search(
        {
            "subjectRef": SUBJECT,
            "status": "active",
            "issuerId": "agent.example.com",
            "limit": 20,
            "cursor": "cur_test_1",
        }
    )
    assert (transport.last.method, path_of(transport.last)) == ("POST", f"{MANDATES_PATH}/search")
    assert SUBJECT not in transport.last.url
    assert body_of(transport.last) == {
        "subjectRef": SUBJECT,
        "status": "active",
        "issuerId": "agent.example.com",
        "limit": 20,
        "cursor": "cur_test_1",
    }
    assert found.items == [{"id": MANDATE_ID, "status": "active"}]
    assert found.has_more is True
    assert found.next_cursor == "cur_test_2"
    mandates.search(subject_ref=SUBJECT)
    assert body_of(transport.last) == {"subjectRef": SUBJECT}
    assert IDENTITY_AGENT_MANDATE_SEARCH_FIELDS == (
        "subjectRef",
        "status",
        "issuerId",
        "limit",
        "cursor",
    )
    assert IDENTITY_ROUTES["searchAgentMandates"]["method"] == "POST"

    with pytest.raises(ConfigurationError, match="subjectRef is required"):
        mandates.search({})
    with pytest.raises(ConfigurationError) as caught:
        mandates.search(subject_ref=f" {SUBJECT}")
    assert SUBJECT not in str(caught.value)
    with pytest.raises(ConfigurationError, match="status must be one of"):
        mandates.search(subject_ref=SUBJECT, status="paused")
    with pytest.raises(ConfigurationError, match="issuerId has an invalid format"):
        mandates.search(subject_ref=SUBJECT, issuer_id="bad issuer")
    with pytest.raises(ConfigurationError, match="limit must be an integer from 1 to 100"):
        mandates.search(subject_ref=SUBJECT, limit=101)
    with pytest.raises(ConfigurationError, match="does not accept parentMandateId"):
        mandates.search(subject_ref=SUBJECT, parent_mandate_id=MANDATE_ID)
    assert len(identity_calls(transport)) == 2


def test_emergency_stop(client_factory):
    transport, client = client_factory(
        ok({"suspended": False, "history": []}), ok({"changed": True})
    )
    agents = client.identity().agents
    agents.get_emergency_stop()
    assert (transport.last.method, path_of(transport.last)) == (
        "GET",
        f"{AGENTS_PATH}/policy/emergency-stop",
    )
    agents.set_emergency_stop(suspended=True, reason="incident")
    assert transport.last.method == "PUT"
    assert body_of(transport.last) == {"suspended": True, "reason": "incident"}
    with pytest.raises(ConfigurationError, match="reason is required"):
        agents.set_emergency_stop(suspended=True)
    with pytest.raises(ConfigurationError, match="reason is required"):
        agents.set_emergency_stop(suspended=True, reason="   ")
    with pytest.raises(ConfigurationError, match="suspended must be a boolean"):
        agents.set_emergency_stop(suspended="yes")
    assert len(identity_calls(transport)) == 2


def test_delegation_settings_and_create_delegation(client_factory):
    transport, client = client_factory(ok({"id": MANDATE_ID}), ok({"id": MANDATE_ID, "depth": 1}))
    mandates = client.identity().agent_mandates
    mandates.create({**MANDATE_REQUEST, "delegation": {"allowed": True, "maxDepth": 2}})
    assert body_of(transport.last)["delegation"] == {"allowed": True, "maxDepth": 2}
    mandates.create_delegation(
        MANDATE_ID,
        {
            **MANDATE_REQUEST,
            "agent": {"issuerId": "helper.agent.example"},
            "agentProof": PROOF,
            "idempotencyKey": "delegate-test-0001",
        },
    )
    assert path_of(transport.last) == f"{MANDATES_PATH}/{MANDATE_ID}/delegations"
    body = body_of(transport.last)
    assert body["idempotencyKey"] == "delegate-test-0001"
    assert body["agentProof"]["httpSignature"]["authority"] == "mcp.shop.example"
    assert "confirmation" not in body

    with pytest.raises(ConfigurationError, match="delegation.maxDepth is required"):
        mandates.create({**MANDATE_REQUEST, "delegation": {"allowed": True}})
    with pytest.raises(ConfigurationError, match="from 1 to 3"):
        mandates.create({**MANDATE_REQUEST, "delegation": {"allowed": True, "maxDepth": 4}})
    with pytest.raises(ConfigurationError, match="only accepted with allowed: true"):
        mandates.create({**MANDATE_REQUEST, "delegation": {"allowed": False, "maxDepth": 1}})
    base = {**MANDATE_REQUEST, "agentProof": PROOF, "idempotencyKey": "delegate-test-0002"}
    with pytest.raises(ConfigurationError, match="does not accept confirmation"):
        mandates.create_delegation(MANDATE_ID, {**base, "confirmation": {}})
    with pytest.raises(ConfigurationError, match="agentProof.httpSignature is required"):
        mandates.create_delegation(MANDATE_ID, {**base, "agentProof": {}})
    with pytest.raises(ConfigurationError, match="idempotencyKey is required"):
        mandates.create_delegation(
            MANDATE_ID, {k: v for k, v in base.items() if k != "idempotencyKey"}
        )
    assert len(identity_calls(transport)) == 2


def test_delegation_refusal_is_an_api_error(client_factory):
    refusal = {
        "success": False,
        "code": "identity.agent_mandate.delegation_refused",
        "message": "Refused.",
        "details": {"field": "limits.totalMax", "reason": "exceeds_parent"},
    }
    _, client = client_factory(json_response(refusal, 400))
    with pytest.raises(ApiError) as caught:
        client.identity().agent_mandates.create_delegation(
            MANDATE_ID,
            {**MANDATE_REQUEST, "agentProof": PROOF, "idempotencyKey": "delegate-test-0003"},
        )
    assert caught.value.status_code == 400
    assert caught.value.code == IdentityAgentErrorCode.MANDATE_DELEGATION_REFUSED


def test_chain_and_parent_mandate_filter(client_factory):
    chain = {
        "mandateId": MANDATE_ID,
        "depth": 0,
        "ancestors": [],
        "children": [],
        "childrenHasMore": False,
    }
    transport, client = client_factory(
        ok(chain), json_response({"success": True, "data": [], "pageInfo": {"hasMore": False}})
    )
    mandates = client.identity().agent_mandates
    assert mandates.get_chain(MANDATE_ID) == chain
    assert path_of(transport.last) == f"{MANDATES_PATH}/{MANDATE_ID}/chain"
    mandates.list(parent_mandate_id=MANDATE_ID)
    assert query_of(transport.last)["parentMandateId"] == [MANDATE_ID]
    with pytest.raises(ConfigurationError, match="parentMandateId must be a UUID"):
        mandates.list(parent_mandate_id="nope")


def test_no_money_mandate(client_factory):
    transport, client = client_factory(ok({"id": MANDATE_ID}), ok({"id": MANDATE_ID}))
    mandates = client.identity().agent_mandates
    request = {k: v for k, v in MANDATE_REQUEST.items() if k != "limits"}
    request["actions"] = [{"code": "account.balance_read"}, {"code": "account.transactions_read"}]
    mandates.create(request)
    assert "limits" not in body_of(transport.last)
    mandates.create({**request, "limits": {"maxCount": 20}})
    assert body_of(transport.last)["limits"] == {"maxCount": 20}
    no_actions = {k: v for k, v in request.items() if k != "actions"}
    with pytest.raises(
        ConfigurationError, match="required unless actions lists only catalog actions"
    ):
        mandates.create(no_actions)
    with pytest.raises(ConfigurationError, match="required unless"):
        mandates.create({**request, "actions": [{"code": "custom:report_export"}]})
    with pytest.raises(ConfigurationError, match="confirmationAbove needs the money limits"):
        mandates.create({**request, "confirmationAbove": "0"})
    with pytest.raises(
        ConfigurationError, match=r"velocity\[0\]\.maxAmount needs the money limits"
    ):
        mandates.create({**request, "velocity": [{"windowSeconds": 3600, "maxAmount": "100"}]})
    assert len(identity_calls(transport)) == 2


def test_verify_include_and_issuer_history(client_factory):
    not_found = {
        "success": False,
        "code": "identity.agent_history.issuer_not_found",
        "message": "Agent issuer not found.",
    }
    transport, client = client_factory(
        ok({"verificationId": "agv_test"}),
        ok({"issuerId": "agent.example.com"}),
        json_response(not_found, 404),
    )
    agents = client.identity().agents
    base = {"agentProof": PROOF, "surface": "mcp", "idempotencyKey": "verify-test-0001"}
    agents.verify({**base, "include": ["trust", "agentHistory"]})
    assert body_of(transport.last)["include"] == ["trust", "agentHistory"]
    with pytest.raises(
        ConfigurationError, match=r"include\[0\] must be one of trust, agentHistory"
    ):
        agents.verify({**base, "include": ["score"]})
    with pytest.raises(ConfigurationError, match=r"include\[1\] is listed twice"):
        agents.verify({**base, "include": ["trust", "trust"]})
    agents.get_issuer_history("agent.example.com", key_id="k1")
    assert path_of(transport.last) == f"{AGENTS_PATH}/issuers/agent.example.com/history"
    assert query_of(transport.last)["keyId"] == ["k1"]
    with pytest.raises(ApiError) as caught:
        agents.get_issuer_history("agent.example.com")
    assert caught.value.status_code == 404
    assert caught.value.code == IdentityAgentErrorCode.HISTORY_ISSUER_NOT_FOUND
    with pytest.raises(ConfigurationError, match="issuerId has an invalid format"):
        agents.get_issuer_history("bad issuer")


def test_endpoint_domains(client_factory):
    domain = {
        "id": DOMAIN_ID,
        "domain": "mcp.shop.example",
        "createdBy": "api-key:kid_1",
        "createdAt": "2026-12-08T10:00:00.000Z",
    }
    transport, client = client_factory(
        ok({"items": [domain], "maxItems": 50}),
        ok({"added": True, "domain": domain}),
        ok({"removed": True, "domain": domain}),
    )
    agents = client.identity().agents
    assert agents.list_endpoint_domains()["maxItems"] == 50
    agents.add_endpoint_domain(domain="API.Shop.Example:8443")
    assert body_of(transport.last) == {"domain": "API.Shop.Example:8443"}
    agents.remove_endpoint_domain(DOMAIN_ID)
    assert (transport.last.method, path_of(transport.last)) == (
        "DELETE",
        f"{AGENTS_PATH}/endpoint-domains/{DOMAIN_ID}",
    )


@pytest.mark.parametrize(
    "value, message",
    [
        ("https://mcp.shop.example", "must not have a scheme"),
        ("mcp.shop.example/path", "must not have a path"),
        ("*.shop.example", "must not be a wildcard"),
        ("user@mcp.shop.example", "must not contain user info"),
        ("mcp shop.example", "must not contain whitespace"),
        ("192.0.2.10", "not an IP address"),
        ("[2001:db8::1]:443", "not an IP address"),
        ("localhost", "invalid host name"),
        ("mcp.shop.123", "invalid host name"),
        ("-mcp.shop.example", "invalid host name"),
        ("mcp.shop.example:0", "invalid port"),
        ("mcp.shop.example:08443", "invalid port"),
        ("mcp.shop.example:65536", "invalid port"),
        ("", "domain is required"),
    ],
)
def test_endpoint_domain_is_checked_before_sending(client_factory, value, message):
    transport, client = client_factory()
    with pytest.raises(ConfigurationError, match=message):
        client.identity().agents.add_endpoint_domain(domain=value)
    assert identity_calls(transport) == []


def test_publisher_directory(client_factory):
    suspended = {
        "success": False,
        "code": "identity.agent_publisher_directory.entry_suspended",
        "message": "Suspended.",
    }
    transport, client = client_factory(
        ok({"items": []}),
        ok({"changed": True, "entry": {"directoryId": "example-agent"}}),
        ok({"changed": True, "directoryId": "example-agent"}),
        json_response(suspended, 409),
    )
    agents = client.identity().agents
    agents.list_publisher_directory()
    assert path_of(transport.last) == f"{AGENTS_PATH}/publisher-directory"
    agents.enable_publisher_directory_entry("example-agent")
    assert (transport.last.method, path_of(transport.last)) == (
        "POST",
        f"{AGENTS_PATH}/publisher-directory/example-agent/enable",
    )
    agents.disable_publisher_directory_entry("example-agent")
    assert (transport.last.method, path_of(transport.last)) == (
        "DELETE",
        f"{AGENTS_PATH}/publisher-directory/example-agent",
    )
    with pytest.raises(ApiError) as caught:
        agents.enable_publisher_directory_entry("example-agent")
    assert caught.value.status_code == 409
    assert caught.value.code == IdentityAgentErrorCode.PUBLISHER_DIRECTORY_ENTRY_SUSPENDED
    with pytest.raises(ConfigurationError, match="directoryId has an invalid format"):
        agents.enable_publisher_directory_entry("Example Agent")
