"""Identity agents: user confirmation (passkey), body digest, verification records, policy.

Contract source: api-gateway ``identity-agent-confirmation-key.controller.ts``,
``identity-agent.controller.ts``, ``identity-agent-mandate.controller.ts`` and the DTOs
``agent-confirmation.dto.ts``, ``agent-confirmation-assertion.dto.ts``,
``agent-mandate-reservation.dto.ts``, ``create-agent-mandate.dto.ts``, ``verify-agent.dto.ts``,
``query-agent-verification.dto.ts``; identity-service ``agent-confirmation.interface.ts``,
``agent-policy.interface.ts``, ``utils/content-digest.ts``. Same scenarios as the Node SDK
``test/identity-agent-confirmation.test.js``. Every key, id, header and reference here is
made up; key material is random bytes generated here.
"""

from __future__ import annotations

import base64
import datetime as dt
import json
import os

import pytest

from lunixi.errors import ApiError, ConfigurationError
from lunixi.identity import (
    IDENTITY_AGENT_CONFIRMATION_ALGORITHMS,
    IDENTITY_AGENT_CONFIRMATION_KEY_STATUSES,
    IDENTITY_AGENT_CONFIRMATION_REASON_CODES,
    IDENTITY_AGENT_CONTENT_DIGEST_ALGORITHMS,
    IDENTITY_AGENT_CONTENT_DIGEST_REASON_CODES,
    IDENTITY_AGENT_MANDATE_CREATE_FIELDS,
    IDENTITY_AGENT_MANDATE_REASON_CODES,
    IDENTITY_AGENT_POLICY_PRESETS,
    IDENTITY_AGENT_RECOMMENDATION_DECISIONS,
    IDENTITY_AGENT_RECOMMENDATION_REASON_CODES,
    IDENTITY_AGENT_RESERVATION_COMMIT_FIELDS,
    IDENTITY_AGENT_RESERVATION_CONFIRM_FIELDS,
    IDENTITY_AGENT_RESERVATION_OUTCOMES,
    IDENTITY_ROUTES,
    IdentityAgentConfirmationKeysClient,
    IdentityAgentErrorCode,
    content_digest,
)

from .support.recording_transport import json_response
from .support.wire import body_of, path_of, query_of

MANDATE_ID = "3b2e8f4a-1c5d-4e7f-9a0b-c1d2e3f4a5b6"
RESERVATION_ID = "7c9e6679-7425-40de-944b-e07fc1f90ae7"
KEY_ID = "5f0c2d1e-8a7b-4c3d-9e2f-1a0b9c8d7e6f"
CHALLENGE_ID = "9a8b7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d"
VERIFICATION_ID = "agv_0123456789abcdef0123456789abcdef"
SUBJECT = {"type": "account", "id": "customer-001"}
EMPTY_DIGEST = "sha-256=:47DEQpj8HBSa+/TImW+5JCeuQeRkm5NMpJWZG3hSuFU=:"
HELLO_DIGEST = "sha-256=:k6I5cakU5erL8KjSUVTNownDwccvu5kU1Hxg88toFYg=:"
KEYS_PATH = "/api/v1/identity/agent-confirmation-keys"
AGENTS_PATH = "/api/v1/identity/agents"
MANDATES_PATH = "/api/v1/identity/agent-mandates"


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def assertion(**extra):
    value = {
        "type": "webauthn",
        "challengeId": CHALLENGE_ID,
        "credentialId": b64url(os.urandom(32)),
        "clientDataJSON": b64url(
            json.dumps({"type": "webauthn.get", "challenge": "test"}).encode("utf-8")
        ),
        "authenticatorData": b64url(os.urandom(37)),
        "signature": b64url(os.urandom(70)),
    }
    value.update(extra)
    return {key: entry for key, entry in value.items() if entry is not None}


def jwk():
    """A made-up P-256 public JWK (random coordinates; the SDK checks the shape only)."""
    return {"kty": "EC", "crv": "P-256", "x": b64url(os.urandom(32)), "y": b64url(os.urandom(32))}


MANDATE_REQUEST = {
    "subject": SUBJECT,
    "agent": {"issuerId": "agent.example"},
    "limits": {"perTransactionMax": "50000", "totalMax": "200000", "currency": "TRY"},
    "validUntil": "2027-01-08T00:00:00Z",
    "confirmationAbove": "0",
}


def ok(data, **extra):
    body = {"success": True, "data": data}
    body.update(extra)
    return json_response(body)


def failure(code, message, status):
    return {"success": False, "code": code, "message": message, "meta": {"statusCode": status}}


# ── Routes and values ───────────────────────────────────────────────────────


def test_routes_of_the_new_calls():
    expected = {
        "registerAgentConfirmationKey": ("POST", KEYS_PATH),
        "listAgentConfirmationKeys": ("POST", f"{KEYS_PATH}/query"),
        "revokeAgentConfirmationKey": ("POST", f"{KEYS_PATH}/:keyId/revoke"),
        "createAgentMandateConfirmationChallenge": (
            "POST",
            f"{MANDATES_PATH}/confirmation-challenges",
        ),
        "listAgentMandateReservations": ("GET", f"{MANDATES_PATH}/:mandateId/reservations"),
        "createAgentReservationConfirmationChallenge": (
            "POST",
            f"{AGENTS_PATH}/reservations/:reservationId/confirmation-challenge",
        ),
        "listAgentVerifications": ("GET", f"{AGENTS_PATH}/verifications"),
        "getAgentVerification": ("GET", f"{AGENTS_PATH}/verifications/:verificationId"),
        "getAgentPolicy": ("GET", f"{AGENTS_PATH}/policy"),
    }
    for name, (method, path) in expected.items():
        assert (IDENTITY_ROUTES[name]["method"], IDENTITY_ROUTES[name]["path"]) == (method, path)
    assert "confirmation" in IDENTITY_ROUTES["commitAgentReservation"]["optional"]
    assert "confirmation" in IDENTITY_ROUTES["createAgentMandate"]["optional"]
    assert (
        "confirmation" not in IDENTITY_ROUTES["createAgentMandateConfirmationChallenge"]["optional"]
    )


def test_value_lists_follow_the_server_lists():
    assert IDENTITY_AGENT_RECOMMENDATION_DECISIONS == ("allow", "deny", "require_confirmation")
    assert IDENTITY_AGENT_POLICY_PRESETS == ("strict", "balanced", "observe")
    assert IDENTITY_AGENT_RECOMMENDATION_REASON_CODES == (
        "agent_proof_failed",
        "agent_proof_missing",
        "mandate_not_provided",
        "mandate_refused",
        "confirmation_required",
        "session_not_active",
        "session_binding_mismatch",
        "body_not_bound",
        "agent_operations_suspended",
    )
    assert len(IDENTITY_AGENT_CONFIRMATION_REASON_CODES) == 17
    assert IDENTITY_AGENT_CONFIRMATION_REASON_CODES[-1] == "sign_count_regressed"
    assert IDENTITY_AGENT_CONFIRMATION_ALGORITHMS == ("ES256", "RS256", "EdDSA")
    assert IDENTITY_AGENT_CONFIRMATION_KEY_STATUSES == ("active", "revoked")
    assert IDENTITY_AGENT_CONTENT_DIGEST_ALGORITHMS == ("sha-256", "sha-512")
    assert len(IDENTITY_AGENT_CONTENT_DIGEST_REASON_CODES) == 7
    assert IDENTITY_AGENT_RESERVATION_OUTCOMES[-10:-7] == (
        "confirmation_required",
        "confirmation_invalid",
        "confirmed",
    )
    assert IDENTITY_AGENT_RESERVATION_CONFIRM_FIELDS == ("confirmation", "idempotencyKey")
    assert IDENTITY_AGENT_MANDATE_REASON_CODES[-6] == "confirmation_required"
    assert "confirmation" in IDENTITY_AGENT_RESERVATION_COMMIT_FIELDS
    assert IDENTITY_AGENT_MANDATE_CREATE_FIELDS[-1] == "confirmation"
    assert IdentityAgentErrorCode.MANDATE_CONFIRMATION_INVALID == (
        "identity.agent_mandate.confirmation_invalid"
    )
    assert IdentityAgentErrorCode.VERIFICATION_NOT_FOUND == "identity.agent_verification.not_found"


# ── content_digest ──────────────────────────────────────────────────────────


def test_content_digest_fixed_vectors_and_refusals():
    assert content_digest("") == EMPTY_DIGEST
    assert content_digest(b"") == EMPTY_DIGEST
    assert content_digest('{"hello":"world"}') == HELLO_DIGEST
    assert content_digest(b'{"hello":"world"}') == HELLO_DIGEST
    assert content_digest(bytearray(b'{"hello":"world"}')) == HELLO_DIGEST
    assert content_digest(memoryview(b'{"hello":"world"}')) == HELLO_DIGEST
    assert content_digest('{"hello":"world"}', "sha-512").startswith("sha-512=:")
    for bad in (None, 42, {}, ["a"], "\ud800"):
        with pytest.raises(ConfigurationError):
            content_digest(bad)
    with pytest.raises(ConfigurationError, match="algorithm must be one of sha-256, sha-512"):
        content_digest("", "md5")


# ── agents.verify: body digest ──────────────────────────────────────────────


def test_verify_forwards_content_digest_and_body_digest(client_factory):
    answer = {
        "verificationId": VERIFICATION_ID,
        "bodyBound": True,
        "bodyDigestAlgorithm": "sha-256",
        "recommendation": {
            "decision": "allow",
            "reasonCodes": [],
            "policy": "strict",
            "policyVersion": 2,
        },
    }
    transport, client = client_factory(ok(answer))
    result = client.identity().agents.verify(
        agent_proof={
            "httpSignature": {
                "signature": "sig1=:dGVzdA==:",
                "method": "POST",
                "authority": "shop.example.com",
                "path": "/mcp",
                "contentDigest": HELLO_DIGEST,
                "bodyDigest": content_digest('{"hello":"world"}'),
            }
        },
        surface="mcp",
        idempotency_key="verify-test-0101",
    )
    assert result == answer
    sent = body_of(transport.last)["agentProof"]["httpSignature"]
    assert sent["contentDigest"] == HELLO_DIGEST
    assert sent["bodyDigest"] == HELLO_DIGEST


@pytest.mark.parametrize(
    "extra,message",
    [
        ({"bodyDigest": "md5=:AAAA:"}, "bodyDigest has an invalid format"),
        ({"bodyDigest": "sha-256=:AAAA"}, "bodyDigest has an invalid format"),
        ({"bodyDigest": "sha-256=:AA AA:"}, "bodyDigest has an invalid format"),
        ({"bodyDigest": "sha-256=:AAAA:, sha-512=:BBBB:"}, "bodyDigest has an invalid format"),
        ({"bodyDigest": "sha-512=:" + "A" * 200 + ":"}, "bodyDigest is longer than 160"),
        ({"contentDigest": "x" * 8193}, "contentDigest is longer than 8192"),
    ],
)
def test_verify_refuses_bad_digests_naming_the_field(client_factory, extra, message):
    transport, client = client_factory()
    signature = {"method": "POST", "authority": "shop.example.com", "path": "/mcp", **extra}
    with pytest.raises(ConfigurationError, match=message) as caught:
        client.identity().agents.verify(
            agent_proof={"httpSignature": signature},
            surface="api",
            idempotency_key="verify-test-0102",
        )
    assert "AAAA" not in str(caught.value)
    assert transport.requests_to("/identity/") == []


# ── Confirmation keys ───────────────────────────────────────────────────────


def test_confirmation_keys_register_list_and_revoke(client_factory):
    key = {"id": KEY_ID, "status": "active", "subject": {"type": "account", "hash": "h1"}}
    page = ok([key], pageInfo={"hasMore": True, "nextCursor": "c1", "totalCount": None})
    transport, client = client_factory(ok(key), page, ok({**key, "status": "revoked"}))
    keys = client.identity().agent_confirmation_keys
    assert isinstance(keys, IdentityAgentConfirmationKeysClient)
    public_key = {**jwk(), "use": "sig"}
    credential_id = b64url(os.urandom(32))

    assert (
        keys.register(
            subject=SUBJECT,
            credential_id=credential_id,
            public_key=public_key,
            algorithm="ES256",
            rp_id="shop.example.com",
        )
        == key
    )
    assert (transport.last.method, path_of(transport.last)) == ("POST", KEYS_PATH)
    assert body_of(transport.last) == {
        "subject": SUBJECT,
        "credentialId": credential_id,
        "publicKey": public_key,
        "algorithm": "ES256",
        "rpId": "shop.example.com",
    }

    listed = keys.list(subject=SUBJECT, status="active", limit=10)
    assert listed.items == [key]
    assert listed.next_cursor == "c1"
    assert (transport.last.method, path_of(transport.last)) == ("POST", f"{KEYS_PATH}/query")
    assert body_of(transport.last) == {"subject": SUBJECT, "status": "active", "limit": 10}
    assert "customer-001" not in transport.last.url

    assert keys.revoke(KEY_ID)["status"] == "revoked"
    assert (transport.last.method, path_of(transport.last)) == (
        "POST",
        f"{KEYS_PATH}/{KEY_ID}/revoke",
    )
    assert body_of(transport.last) is None


@pytest.mark.parametrize(
    "change,message",
    [
        ({"publicKey": {**jwk(), "d": "c2VjcmV0"}}, "publicKey does not accept d"),
        ({"algorithm": "RS256"}, "publicKey does not match algorithm RS256"),
        ({"algorithm": "PS256"}, "algorithm must be one of ES256, RS256, EdDSA"),
        (
            {"publicKey": {"kty": "EC", "crv": "P-256", "x": "AAAA"}},
            "publicKey.y is required for ES256",
        ),
        ({"publicKey": {**jwk(), "x": "not base64url!"}}, "publicKey.x has an invalid format"),
        ({"publicKey": {**jwk(), "use": "enc"}}, "publicKey.use must be one of sig"),
        ({"credentialId": "a" * 1365}, "credentialId is longer than 1364"),
        ({"credentialId": "with+plus"}, "credentialId has an invalid format"),
        ({"rpId": "a" * 254}, "rpId is longer than 253"),
        ({"rpId": None}, "rpId is required"),
        ({"subject": {"type": "email", "id": "x"}}, "subject.type must be account"),
        ({"attestation": "x"}, "does not accept attestation"),
    ],
)
def test_confirmation_key_register_refuses_bad_keys(client_factory, change, message):
    transport, client = client_factory()
    request = {
        "subject": SUBJECT,
        "credentialId": b64url(os.urandom(16)),
        "publicKey": jwk(),
        "algorithm": "ES256",
        "rpId": "shop.example.com",
        **change,
    }
    with pytest.raises(ConfigurationError, match=message):
        client.identity().agent_confirmation_keys.register(request)
    assert transport.requests_to("/identity/") == []


def test_confirmation_key_list_and_revoke_refuse_bad_input(client_factory):
    transport, client = client_factory()
    keys = client.identity().agent_confirmation_keys
    with pytest.raises(ConfigurationError, match="status must be one of active, revoked"):
        keys.list(subject=SUBJECT, status="expired")
    with pytest.raises(ConfigurationError, match="limit must be an integer from 1 to 100"):
        keys.list(subject=SUBJECT, limit=101)
    with pytest.raises(ConfigurationError, match="subject must be an object"):
        keys.list(status="active")
    with pytest.raises(ConfigurationError, match="keyId must be a UUID"):
        keys.revoke("key-1")
    assert transport.requests_to("/identity/") == []


@pytest.mark.parametrize("status", [404, 200])
def test_a_confirmation_key_that_is_not_found_raises_api_error(client_factory, status):
    not_found = failure(
        "identity.agent_confirmation_key.not_found", "Confirmation key not found.", 404
    )
    _, client = client_factory(json_response(not_found, status), json_response(not_found, status))
    keys = client.identity().agent_confirmation_keys
    for call in (lambda: keys.revoke(KEY_ID), lambda: keys.list(subject=SUBJECT)):
        with pytest.raises(ApiError) as caught:
            call()
        assert caught.value.status_code == 404
        assert caught.value.code == IdentityAgentErrorCode.CONFIRMATION_KEY_NOT_FOUND


# ── Challenges and confirmation ─────────────────────────────────────────────


def test_mandate_challenge_is_bound_to_the_create_body_without_confirmation(client_factory):
    challenge = {
        "challengeId": CHALLENGE_ID,
        "challenge": b64url(os.urandom(32)),
        "purpose": "mandate_create",
        "expiresAt": "2026-12-08T10:05:00.000Z",
    }
    created = {"id": MANDATE_ID, "userConfirmation": {"method": "passkey", "confirmed": True}}
    transport, client = client_factory(ok(challenge), ok(created))
    mandates = client.identity().agent_mandates
    confirmation = assertion()

    assert mandates.create_confirmation_challenge(
        {**MANDATE_REQUEST, "confirmation": confirmation}
    ) == (challenge)
    assert (transport.last.method, path_of(transport.last)) == (
        "POST",
        f"{MANDATES_PATH}/confirmation-challenges",
    )
    challenge_body = body_of(transport.last)
    assert "confirmation" not in challenge_body

    mandates.create({**MANDATE_REQUEST, "confirmation": confirmation})
    create_body = body_of(transport.last)
    assert create_body.pop("confirmation") == confirmation
    assert create_body == challenge_body


def test_reservation_challenge_and_commit_with_confirmation(client_factory):
    challenge = {
        "challengeId": CHALLENGE_ID,
        "challenge": "Y2hhbGxlbmdl",
        "purpose": "reservation_commit",
        "expiresAt": "2026-12-08T10:05:00.000Z",
    }
    step = {"reservationId": RESERVATION_ID, "outcome": "committed", "applied": True}
    invalid = {
        "reservationId": RESERVATION_ID,
        "outcome": "confirmation_invalid",
        "applied": False,
        "confirmationReason": "signature_invalid",
    }
    transport, client = client_factory(ok(challenge), ok(step), ok(invalid))
    agents = client.identity().agents

    assert agents.create_reservation_confirmation_challenge(RESERVATION_ID) == challenge
    assert (transport.last.method, path_of(transport.last)) == (
        "POST",
        f"{AGENTS_PATH}/reservations/{RESERVATION_ID}/confirmation-challenge",
    )
    assert body_of(transport.last) is None

    confirmation = assertion()
    assert (
        agents.commit_reservation(
            RESERVATION_ID,
            idempotency_key="commit-test-0101",
            amount="12500",
            confirmation=confirmation,
        )
        == step
    )
    assert body_of(transport.last)["confirmation"] == confirmation

    answer = agents.commit_reservation(
        RESERVATION_ID, idempotency_key="commit-test-0102", confirmation=assertion()
    )
    assert (answer["outcome"], answer["confirmationReason"]) == (
        "confirmation_invalid",
        "signature_invalid",
    )
    with pytest.raises(ConfigurationError, match="reservationId must be a UUID"):
        agents.create_reservation_confirmation_challenge("res-1")


def test_confirm_reservation_posts_the_assertion_and_the_hold_stays_open(client_factory):
    confirmed = {
        "reservationId": RESERVATION_ID,
        "outcome": "confirmed",
        "applied": True,
        "reservationStatus": "reserved",
        "userConfirmed": True,
    }
    invalid = {
        "reservationId": RESERVATION_ID,
        "outcome": "confirmation_invalid",
        "applied": False,
        "userConfirmed": False,
        "confirmationReason": "challenge_used",
    }
    transport, client = client_factory(ok(confirmed), ok(invalid))
    agents = client.identity().agents
    confirmation = assertion()
    assert (
        agents.confirm_reservation(
            RESERVATION_ID, confirmation=confirmation, idempotency_key="confirm-test-0001"
        )
        == confirmed
    )
    assert (transport.last.method, path_of(transport.last)) == (
        "POST",
        f"{AGENTS_PATH}/reservations/{RESERVATION_ID}/confirm",
    )
    assert body_of(transport.last) == {
        "confirmation": confirmation,
        "idempotencyKey": "confirm-test-0001",
    }
    answer = agents.confirm_reservation(
        RESERVATION_ID, {"confirmation": assertion(), "idempotencyKey": "confirm-test-0002"}
    )
    assert (answer["outcome"], answer["confirmationReason"]) == (
        "confirmation_invalid",
        "challenge_used",
    )
    assert IDENTITY_ROUTES["confirmAgentReservation"]["path"] == (
        f"{AGENTS_PATH}/reservations/:reservationId/confirm"
    )


@pytest.mark.parametrize(
    "reservation_id,options,message",
    [
        (RESERVATION_ID, {"idempotencyKey": "confirm-test-0003"}, "confirmation is required"),
        (RESERVATION_ID, {"confirmation": assertion()}, "idempotencyKey is required"),
        (
            RESERVATION_ID,
            {"confirmation": assertion(type="passkey"), "idempotencyKey": "confirm-test-0004"},
            "confirmation.type must be webauthn",
        ),
        (
            RESERVATION_ID,
            {"confirmation": assertion(), "idempotencyKey": "confirm-test-0005", "amount": "1"},
            "does not accept amount",
        ),
        (
            "res-1",
            {"confirmation": assertion(), "idempotencyKey": "confirm-test-0006"},
            "reservationId must be a UUID",
        ),
    ],
)
def test_confirm_reservation_refuses_bad_input(client_factory, reservation_id, options, message):
    transport, client = client_factory()
    with pytest.raises(ConfigurationError, match=message):
        client.identity().agents.confirm_reservation(reservation_id, options)
    assert transport.requests_to("/identity/") == []


@pytest.mark.parametrize("status", [404, 200])
def test_confirm_reservation_not_found_raises_api_error(client_factory, status):
    not_found = failure(
        "identity.agent_mandate.reservation_not_found", "Reservation not found.", 404
    )
    _, client = client_factory(json_response(not_found, status))
    with pytest.raises(ApiError) as caught:
        client.identity().agents.confirm_reservation(
            RESERVATION_ID, confirmation=assertion(), idempotency_key="confirm-test-0007"
        )
    assert caught.value.status_code == 404
    assert caught.value.code == IdentityAgentErrorCode.RESERVATION_NOT_FOUND


def test_confirmation_accepts_snake_case_member_names(client_factory):
    transport, client = client_factory(ok({"applied": True}))
    confirmation = assertion()
    snake = {
        "type": "webauthn",
        "challenge_id": confirmation["challengeId"],
        "credential_id": confirmation["credentialId"],
        "client_data_json": confirmation["clientDataJSON"],
        "authenticator_data": confirmation["authenticatorData"],
        "signature": confirmation["signature"],
    }
    client.identity().agents.commit_reservation(
        RESERVATION_ID, idempotency_key="commit-test-0104", confirmation=snake
    )
    assert body_of(transport.last)["confirmation"] == confirmation


@pytest.mark.parametrize(
    "confirmation,message",
    [
        ("yes", "confirmation must be an object"),
        (assertion(type="passkey"), "confirmation.type must be webauthn"),
        (assertion(challengeId="challenge-1"), "confirmation.challengeId must be a UUID"),
        (assertion(credentialId="a" * 1365), "confirmation.credentialId is longer than 1364"),
        (assertion(clientDataJSON="a" * 4097), "confirmation.clientDataJSON is longer than 4096"),
        (
            assertion(authenticatorData="a" * 2049),
            "confirmation.authenticatorData is longer than 2048",
        ),
        (assertion(signature="a" * 1025), "confirmation.signature is longer than 1024"),
        (assertion(signature="abc="), "confirmation.signature has an invalid format"),
        (assertion(signature=None), "confirmation.signature is required"),
        ({**assertion(), "userHandle": "x"}, "confirmation does not accept userHandle"),
    ],
)
def test_confirmation_shape_and_sizes_are_checked(client_factory, confirmation, message):
    transport, client = client_factory()
    with pytest.raises(ConfigurationError, match=message):
        client.identity().agents.commit_reservation(
            RESERVATION_ID, idempotency_key="commit-test-0103", confirmation=confirmation
        )
    with pytest.raises(ConfigurationError, match=message):
        client.identity().agent_mandates.create({**MANDATE_REQUEST, "confirmation": confirmation})
    assert transport.requests_to("/identity/") == []


def test_create_with_a_confirmation_that_is_not_accepted_raises_api_error(client_factory):
    body = failure(
        "identity.agent_mandate.confirmation_invalid",
        "User confirmation could not be verified; request a new challenge.",
        400,
    )
    body["details"] = {"reason": "challenge_expired"}
    _, client = client_factory(json_response(body, 400))
    with pytest.raises(ApiError) as caught:
        client.identity().agent_mandates.create({**MANDATE_REQUEST, "confirmation": assertion()})
    assert caught.value.status_code == 400
    assert caught.value.code == IdentityAgentErrorCode.MANDATE_CONFIRMATION_INVALID


@pytest.mark.parametrize("status", [404, 200])
def test_a_reservation_challenge_for_a_hold_not_found_raises_api_error(client_factory, status):
    not_found = failure(
        "identity.agent_mandate.reservation_not_found", "Reservation not found.", 404
    )
    _, client = client_factory(json_response(not_found, status))
    with pytest.raises(ApiError) as caught:
        client.identity().agents.create_reservation_confirmation_challenge(RESERVATION_ID)
    assert caught.value.status_code == 404
    assert caught.value.code == IdentityAgentErrorCode.RESERVATION_NOT_FOUND


def test_a_reservation_challenge_for_a_hold_that_is_not_open_raises_api_error(client_factory):
    not_open = failure(
        "identity.agent_mandate.reservation_not_open", "Reservation is not open.", 409
    )
    _, client = client_factory(json_response(not_open, 409))
    with pytest.raises(ApiError) as caught:
        client.identity().agents.create_reservation_confirmation_challenge(RESERVATION_ID)
    assert caught.value.status_code == 409
    assert caught.value.code == IdentityAgentErrorCode.RESERVATION_NOT_OPEN


# ── Reservations of a mandate ───────────────────────────────────────────────


def test_list_reservations_of_a_mandate(client_factory):
    item = {"id": RESERVATION_ID, "status": "reserved", "amount": "12500", "currency": "TRY"}
    page = ok([item], pageInfo={"hasMore": False, "nextCursor": None, "totalCount": None})
    transport, client = client_factory(page)
    mandates = client.identity().agent_mandates
    listed = mandates.list_reservations(MANDATE_ID, status="reserved", limit=20, cursor="c0")
    assert listed.items == [item]
    assert listed.has_more is False
    assert transport.last.method == "GET"
    assert path_of(transport.last) == f"{MANDATES_PATH}/{MANDATE_ID}/reservations"
    assert query_of(transport.last) == {"status": ["reserved"], "limit": ["20"], "cursor": ["c0"]}

    sent = len(transport.requests)
    with pytest.raises(ConfigurationError, match="status must be one of reserved, committed"):
        mandates.list_reservations(MANDATE_ID, status="rejected")
    with pytest.raises(ConfigurationError, match="limit must be an integer from 1 to 100"):
        mandates.list_reservations(MANDATE_ID, limit=0)
    with pytest.raises(ConfigurationError, match="mandateId must be a UUID"):
        mandates.list_reservations("m-1")
    with pytest.raises(ConfigurationError, match="does not accept from"):
        mandates.list_reservations(MANDATE_ID, **{"from": "x"})
    assert len(transport.requests) == sent


@pytest.mark.parametrize("status", [404, 200])
def test_list_reservations_of_a_mandate_not_found_raises_api_error(client_factory, status):
    not_found = failure("identity.agent_mandate.not_found", "Agent mandate not found.", 404)
    _, client = client_factory(json_response(not_found, status))
    with pytest.raises(ApiError) as caught:
        client.identity().agent_mandates.list_reservations(MANDATE_ID)
    assert caught.value.status_code == 404
    assert caught.value.code == IdentityAgentErrorCode.MANDATE_NOT_FOUND


# ── Verification records and policy ─────────────────────────────────────────


def test_list_and_get_verifications(client_factory):
    record = {"verificationId": VERIFICATION_ID, "classification": "verified_agent"}
    page = ok([record], pageInfo={"hasMore": True, "nextCursor": "n1", "totalCount": None})
    transport, client = client_factory(page, ok(record))
    agents = client.identity().agents
    listed = agents.list_verifications(
        limit=50,
        classification="verified_agent",
        mandate_id=MANDATE_ID,
        action="transfer.fast",
        recommendation="deny",
        created_from=dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc),
        created_to="2026-12-08T23:59:59Z",
    )
    assert listed.items == [record]
    assert listed.next_cursor == "n1"
    assert transport.last.method == "GET"
    assert path_of(transport.last) == f"{AGENTS_PATH}/verifications"
    query = query_of(transport.last)
    assert query["createdFrom"] == ["2026-12-01T00:00:00.000Z"]
    assert query["recommendation"] == ["deny"]
    assert query["mandateId"] == [MANDATE_ID]

    assert agents.get_verification(VERIFICATION_ID) == record
    assert (transport.last.method, path_of(transport.last)) == (
        "GET",
        f"{AGENTS_PATH}/verifications/{VERIFICATION_ID}",
    )


@pytest.mark.parametrize(
    "filters,message",
    [
        ({"classification": "human"}, "classification must be one of"),
        ({"recommendation": "review"}, "recommendation must be one of allow, deny"),
        ({"mandateId": "m-1"}, "mandateId must be a UUID"),
        ({"action": "Transfer"}, "action has an invalid format"),
        ({"createdFrom": "yesterday"}, "createdFrom must be an ISO 8601 timestamp"),
        (
            {"createdFrom": "2026-12-08T00:00:00Z", "createdTo": "2026-12-01T00:00:00Z"},
            "createdFrom cannot be after createdTo",
        ),
        ({"limit": 101}, "limit must be an integer from 1 to 100"),
        ({"subjectRef": "customer-001"}, "does not accept subjectRef"),
    ],
)
def test_verification_filters_are_checked(client_factory, filters, message):
    transport, client = client_factory()
    with pytest.raises(ConfigurationError, match=message) as caught:
        client.identity().agents.list_verifications(**filters)
    assert "customer-001" not in str(caught.value)
    assert transport.requests_to("/identity/") == []


@pytest.mark.parametrize("value", ["agv_XYZ", MANDATE_ID, 42])
def test_get_verification_refuses_an_id_that_is_not_a_verification_id(client_factory, value):
    transport, client = client_factory()
    with pytest.raises(ConfigurationError, match="verificationId has an invalid format"):
        client.identity().agents.get_verification(value)
    assert transport.requests_to("/identity/") == []


@pytest.mark.parametrize("status", [404, 200])
def test_a_verification_record_that_is_not_found_raises_api_error(client_factory, status):
    not_found = failure(
        "identity.agent_verification.not_found", "Agent verification not found.", 404
    )
    _, client = client_factory(json_response(not_found, status))
    with pytest.raises(ApiError) as caught:
        client.identity().agents.get_verification(VERIFICATION_ID)
    assert caught.value.status_code == 404
    assert caught.value.code == IdentityAgentErrorCode.VERIFICATION_NOT_FOUND


def test_get_policy(client_factory):
    transport, client = client_factory(ok({"policy": None, "history": []}))
    assert client.identity().agents.get_policy() == {"policy": None, "history": []}
    assert (transport.last.method, path_of(transport.last)) == ("GET", f"{AGENTS_PATH}/policy")
    assert body_of(transport.last) is None
