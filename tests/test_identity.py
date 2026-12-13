"""Identity signals: bearer-only routes, the analyze body and the shared-device helpers.

Names in the fixtures are fictional.
"""

from __future__ import annotations

import re

import pytest

from lunixi.errors import ConfigurationError
from lunixi.identity import (
    IDENTITY_ROUTES,
    IdentityClient,
    identity_link_reasons,
    is_identity_device_shared,
)

from .support.recording_transport import envelope, json_response
from .support.wire import assert_unsigned, body_of, path_of


def ok(data):
    return json_response(envelope(data))


def test_routes_are_bearer_only_under_identity(client_factory):
    _, client = client_factory()
    assert isinstance(client.identity(), IdentityClient)
    prefixes = (
        "/api/v1/identity/live-sessions",
        "/api/v1/identity/agents/",
        "/api/v1/identity/agent-mandates",
        "/api/v1/identity/agent-confirmation-keys",
    )
    for name, route in IDENTITY_ROUTES.items():
        assert route["stepUp"] is False, name
        assert route["path"].startswith(prefixes), name


def test_analyze_sync_sends_the_signal_body_and_returns_the_trace(client_factory):
    analysis = {
        "traceId": "tr_1",
        "analysisStatus": "completed",
        "riskFlags": ["same_device_cluster"],
        "identitySnapshot": {"decisionGrade": True},
    }
    transport, client = client_factory(ok(analysis), ok({"traceId": "tr_2"}))
    identity = client.identity()
    result = identity.analyze_sync(
        subject_type="user",
        subject_id="42",
        device={"deviceId": "fp_1", "ipAddress": "203.0.113.7"},
        account={"accountId": "42"},
    )
    assert result == analysis
    request = transport.last
    assert path_of(request) == "/api/v1/identity/live-sessions/analyze-sync"
    assert_unsigned(request)
    assert body_of(request)["device"] == {"deviceId": "fp_1", "ipAddress": "203.0.113.7"}
    assert body_of(request)["subjectType"] == "user"

    identity.analyze(payment_id="pay_1")
    assert path_of(transport.last) == "/api/v1/identity/live-sessions/analyze"
    sent = body_of(transport.last)
    assert sent.pop("requestNonce")
    assert sent == {"paymentId": "pay_1"}


def test_analyze_sends_a_generated_request_nonce_or_the_callers_own(client_factory):
    transport, client = client_factory(
        ok({"traceId": "tr_1"}), ok({"traceId": "tr_2"}), ok({"traceId": "tr_3"})
    )
    identity = client.identity()
    request = {"paymentId": "pay_1"}
    identity.analyze_sync(request)
    first = body_of(transport.last)["requestNonce"]
    identity.analyze(request)
    second = body_of(transport.last)["requestNonce"]
    assert re.fullmatch(r"[0-9a-f]{32}", first)
    assert re.fullmatch(r"[0-9a-f]{32}", second)
    assert first != second
    assert "requestNonce" not in request

    identity.analyze_sync(
        payment_id="pay_1",
        request_nonce="nonce-fixture-1",
        telemetry={"agentSignals": {"schemaVersion": 1}},
    )
    assert body_of(transport.last)["requestNonce"] == "nonce-fixture-1"
    assert body_of(transport.last)["telemetry"] == {"agentSignals": {"schemaVersion": 1}}


@pytest.mark.parametrize("nonce", ["", "   ", "n" * 201, 42])
def test_a_bad_request_nonce_is_refused_before_sending(client_factory, nonce):
    transport, client = client_factory()
    with pytest.raises(ConfigurationError, match="requestNonce must be"):
        client.identity().analyze_sync(request_nonce=nonce)
    assert transport.requests == []


@pytest.mark.parametrize(
    "fields, message",
    [
        ({"subjectId": "42"}, "subjectType and subjectId go together"),
        ({"verdict": "allow"}, "does not accept verdict"),
        ({"device": "fp_1"}, "device must be a mapping"),
    ],
)
def test_a_broken_analyze_body_is_refused_before_sending(client_factory, fields, message):
    transport, client = client_factory()
    with pytest.raises(ConfigurationError, match=message):
        client.identity().analyze_sync(fields)
    assert transport.requests == []


def test_account_links_detect_a_shared_device(client_factory):
    links = {
        "totalLinkedSessions": 3,
        "linkedAccounts": ["h_a"],
        "sessions": [
            {"linkReasons": ["same_fingerprint"]},
            {"linkReasons": ["same_fingerprint", "same_ip_asn"]},
        ],
    }
    transport, client = client_factory(ok(links))
    result = client.identity().account_links("tr_1")
    assert path_of(transport.last) == "/api/v1/identity/live-sessions/tr_1/account-links"
    assert is_identity_device_shared(result) is True
    assert is_identity_device_shared(result, 3) is False
    assert identity_link_reasons(result) == ["same_fingerprint", "same_ip_asn"]
    assert is_identity_device_shared({"linkedAccounts": []}) is False


def test_session_reads_related_sessions_timeline_top_sources_and_lists(client_factory):
    transport, client = client_factory(*(ok({"items": [{"traceId": "tr_1"}]}) for _ in range(5)))
    identity = client.identity()
    identity.get_session("tr_1")
    identity.related_sessions("tr_1", 5)
    identity.timeline("tr_1")
    identity.top_sources(days=7, limit=10)
    page = identity.list_sessions(device_id="fp_1")
    session, related, timeline, sources, sessions = transport.requests[1:]
    assert path_of(session) == "/api/v1/identity/live-sessions/tr_1"
    assert related.url.endswith("/api/v1/identity/live-sessions/tr_1/related-sessions?limit=5")
    assert path_of(timeline) == "/api/v1/identity/live-sessions/tr_1/timeline"
    assert sources.url.endswith("/api/v1/identity/live-sessions/top-sources?days=7&limit=10")
    assert sessions.url.endswith("/api/v1/identity/live-sessions?deviceId=fp_1")
    assert page.items == [{"traceId": "tr_1"}]
    with pytest.raises(ConfigurationError, match="does not accept the filter"):
        identity.list_sessions(email="ada@example.com")
    assert len(transport.requests) == 6
