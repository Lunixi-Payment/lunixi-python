"""Wallet customer session + portal BFF client: routes, signing, checks, typed errors, token refresh.

Mirrors ``node/test/wallet-customer-session.test.js``. No test reaches the
network: a thread-safe gateway double answers the token exchange and hands
every other request to a responder.
"""

from __future__ import annotations

import threading
import time
from typing import Any, Callable, Dict, List, Optional

import pytest

from lunixi.auth.canonical_request import digest_for_body
from lunixi.errors import (
    ApiError,
    ConfigurationError,
    WalletCustomerRefreshReusedError,
    WalletCustomerRevokeIncompleteError,
    WalletCustomerSessionBindingError,
    WalletCustomerSessionError,
    WalletCustomerSessionExpiredError,
    WalletCustomerSessionNotIssuedError,
    WalletCustomerUpstreamError,
)
from lunixi.http.transport import HttpResponse, TransportError
from lunixi.wallet import (
    WALLET_CUSTOMER_PASSWORD_POLICY_CODES,
    WALLET_PORTAL_ROUTES,
    WALLET_ROUTES,
    InMemoryWalletCustomerTokenStore,
    WalletCustomerSessionErrorCode,
    WalletCustomerSessionRevokeReason,
    WalletPortalClient,
)
from lunixi.wallet.customer_tokens import WalletCustomerTokens

from .conftest import TEST_ACCESS_TOKEN, make_client, token_response
from .support.recording_transport import RecordedRequest, envelope, json_response
from .support.wire import assert_signed, body_of, path_of, query_of

PROGRAM = "10000000-0000-4000-8000-000000000001"
CHALLENGE = "b0000000-0000-4000-8000-00000000000b"
OPERATION = "50000000-0000-4000-8000-000000000005"
ACCOUNT = "40000000-0000-4000-8000-000000000004"
QR = "70000000-0000-4000-8000-000000000007"
LOYALTY = "c0000000-0000-4000-8000-00000000000c"
CHANGE = "e0000000-0000-4000-8000-00000000000e"
TARGET = {
    "programId": PROGRAM,
    "externalCustomerId": "cust-1",
    "clientInstanceId": "wp-7f3c9a1e2b4d",
}
START = {**TARGET, "clientLabel": "Mağaza: example.com", "locale": "tr"}
CUSTOMER_KEY = f"{PROGRAM}:cust-1"
TOKEN_PATH = "/api/v1/auth/token"
REFRESH_PATH = "/api/v1/wallet/customer-sessions/refresh"


def ok(data: Any = None) -> HttpResponse:
    return json_response(envelope(data if data is not None else {}))


def error(status: int, code: str, headers: Optional[Dict[str, str]] = None) -> HttpResponse:
    return json_response({"code": code, "message": "refused"}, status, headers)


class Gateway:
    """Answers the token exchange itself and every other request through ``responder``; thread-safe."""

    def __init__(self, responder: Callable[[RecordedRequest], HttpResponse]) -> None:
        self._lock = threading.Lock()
        self.responder = responder
        self.requests: List[RecordedRequest] = []
        self.token_requests: List[RecordedRequest] = []

    def send(self, method, url, headers, body, timeout):  # noqa: ANN001 - transport seam
        request = RecordedRequest(method, url, headers, body, timeout)
        if path_of(request) == TOKEN_PATH:
            with self._lock:
                self.token_requests.append(request)
            return token_response()
        with self._lock:
            self.requests.append(request)
        return self.responder(request)


@pytest.fixture
def gateway(test_key_pair):
    """``build(responder)`` → ``(gateway, client)``; the client retries up to twice."""
    private_key, _ = test_key_pair

    def build(responder: Optional[Callable[[RecordedRequest], HttpResponse]] = None):
        double = Gateway(responder or (lambda request: ok()))
        return double, make_client(double, private_key, max_retries=2)

    return build


def now() -> int:
    return int(time.time())


def issued(n: int, expires_in: int = 900) -> Dict[str, Any]:
    return {
        "tokenType": "Bearer",
        "accessToken": f"at_cust_access_{n}",
        "refreshToken": f"at_custr_refresh_{n}",
        "sessionId": "cs_session_1",
        "expiresIn": expires_in,
        "refreshExpiresAt": now() + 30 * 86400,
    }


def stored(n: int, expires_at: Optional[int] = None) -> Dict[str, Any]:
    return {
        "accessToken": f"at_cust_access_{n}",
        "refreshToken": f"at_custr_refresh_{n}",
        "sessionId": "cs_session_1",
        "expiresAt": now() + 900 if expires_at is None else expires_at,
        "refreshExpiresAt": now() + 30 * 86400,
    }


def is_refresh(request: RecordedRequest) -> bool:
    return path_of(request) == REFRESH_PATH


def bearer_of(request: RecordedRequest) -> str:
    return (request.header("Authorization") or "").replace("Bearer ", "", 1)


def assert_gateway_verifies(request: RecordedRequest, public_key: str) -> None:
    """The signature verifies over METHOD, path + query, X-Date, X-Nonce and the digest of the sent bytes."""
    assert_signed(request, public_key)
    if request.body is not None:
        assert request.header("Digest") == digest_for_body(request.body)
    else:
        assert request.header("Digest") is None


# ── Route table ──────────────────────────────────────────────────────────────


def test_the_customer_session_routes_match_the_gateway_contract():
    start = WALLET_ROUTES["startCustomerSession"]
    assert (start["method"], start["path"], start["idempotencyKey"]) == (
        "POST",
        "/api/v1/wallet/customer-sessions",
        True,
    )
    assert list(start["required"]) == [
        "programId",
        "externalCustomerId",
        "clientInstanceId",
        "clientLabel",
        "locale",
    ]
    assert list(start["optional"]) == ["password"]
    resend = WALLET_ROUTES["resendCustomerSession"]
    assert resend["path"] == "/api/v1/wallet/customer-sessions/resend"
    assert resend["idempotencyKey"] is False and resend["idempotencyKeyOptional"] is True
    assert list(resend["required"]) == [
        "programId",
        "externalCustomerId",
        "clientInstanceId",
        "challengeId",
    ]
    assert list(resend["optional"]) == ["locale"]
    complete = WALLET_ROUTES["completeCustomerSession"]
    assert complete["path"] == "/api/v1/wallet/customer-sessions/complete"
    assert complete["idempotencyKeyOptional"] is True
    assert list(complete["required"]) == [
        "programId",
        "externalCustomerId",
        "clientInstanceId",
        "challengeId",
        "code",
    ]
    assert list(complete["optional"]) == ["newPassword", "locale"]
    refresh = WALLET_ROUTES["refreshCustomerSession"]
    assert refresh["path"] == REFRESH_PATH
    assert refresh["idempotencyKey"] is False and "idempotencyKeyOptional" not in refresh
    assert list(refresh["required"]) == ["refreshToken"]
    revoke = WALLET_ROUTES["revokeCustomerSession"]
    assert (revoke["method"], revoke["path"]) == ("DELETE", "/api/v1/wallet/customer-sessions")
    assert list(revoke["query"]) == [
        "programId",
        "externalCustomerId",
        "clientInstanceId",
        "reason",
    ]
    assert list(revoke["requiredQuery"]) == ["programId", "externalCustomerId", "clientInstanceId"]
    assert "required" not in revoke, "no body"
    assert "customerContact" in WALLET_ROUTES["createEndUser"]["optional"]
    assert len(WALLET_ROUTES) == 159
    assert WalletCustomerSessionRevokeReason.ALL == (
        "USER_DELETED",
        "WALLET_DETACHED",
        "CREDENTIALS_CHANGED",
    )
    # K6: no channel parameter anywhere in the customer session surface.
    for name in ("startCustomerSession", "resendCustomerSession", "completeCustomerSession"):
        fields = [*WALLET_ROUTES[name]["required"], *WALLET_ROUTES[name].get("optional", ())]
        for forbidden in (
            "otpChannel",
            "channel",
            "endUserId",
            "customerIdentityId",
            "tenantId",
            "storeDisplayName",
        ):
            assert forbidden not in fields, f"{name} must not take {forbidden}"


def test_the_portal_routes_never_take_an_end_user_id_or_an_otp_channel():
    assert len(WALLET_PORTAL_ROUTES) == 33
    for name, route in WALLET_PORTAL_ROUTES.items():
        assert route["path"].startswith("/api/portal/v1/wallet/"), name
        fields = [*route.get("required", ()), *route.get("optional", ()), *route.get("query", ())]
        for forbidden in ("endUserId", "otpChannel", "otpDestination", "customerIdentityId"):
            assert forbidden not in fields, f"{name} must not take {forbidden}"
    routes = WALLET_PORTAL_ROUTES
    assert routes["startOperationStepUp"]["path"] == (
        "/api/portal/v1/wallet/me/operations/:operationId/step-up"
    )
    assert routes["verifyOperationStepUp"]["path"] == (
        "/api/portal/v1/wallet/me/operations/:operationId/step-up/verify"
    )
    assert routes["completeQrPay"]["path"] == "/api/portal/v1/wallet/me/qr/pay/:qrId/complete"
    assert routes["revokePaymentCode"]["method"] == "DELETE"
    assert routes["startPhoneVerification"]["path"] == (
        "/api/portal/v1/wallet/me/phone-verification/start"
    )
    assert routes["completePhoneVerification"]["path"] == (
        "/api/portal/v1/wallet/me/phone-verification/complete"
    )
    assert routes["startEmailChange"]["path"] == "/api/portal/v1/wallet/auth/email-change"
    assert routes["startEmailChange"]["idempotencyKey"] is True
    assert routes["startEmailChange"]["required"] == ("newEmail", "password")
    assert routes["getEmailChange"]["path"] == "/api/portal/v1/wallet/auth/email-change/:changeId"
    assert routes["resendEmailChange"]["path"] == (
        "/api/portal/v1/wallet/auth/email-change/:changeId/resend"
    )
    assert routes["verifyCurrentEmailChange"]["path"] == (
        "/api/portal/v1/wallet/auth/email-change/:changeId/current"
    )
    assert routes["completeEmailChange"]["path"] == (
        "/api/portal/v1/wallet/auth/email-change/:changeId/complete"
    )
    for name in (
        "getEmailChange",
        "resendEmailChange",
        "verifyCurrentEmailChange",
        "completeEmailChange",
    ):
        assert routes[name]["idempotencyKey"] is False, name


# ── Local validation ─────────────────────────────────────────────────────────


def _session_cases():
    return [
        (lambda s: s.start(START), "Idempotency-Key is required"),
        (
            lambda s: s.start({**START, "clientLabel": "<script>"}, idempotency_key="k1"),
            "clientLabel has an invalid format",
        ),
        (
            lambda s: s.start({**START, "clientLabel": "a"}, idempotency_key="k1"),
            "clientLabel has an invalid format",
        ),
        (
            lambda s: s.start({**START, "clientLabel": "-shop"}, idempotency_key="k1"),
            "clientLabel has an invalid format",
        ),
        (
            lambda s: s.start({**START, "clientLabel": "Shop\nexample"}, idempotency_key="k1"),
            "clientLabel has an invalid format",
        ),
        (
            lambda s: s.start({**START, "clientLabel": 'Shop "x"'}, idempotency_key="k1"),
            "clientLabel has an invalid format",
        ),
        (
            lambda s: s.start({**START, "clientLabel": "S" * 65}, idempotency_key="k1"),
            "clientLabel has an invalid format",
        ),
        (
            lambda s: s.start({**START, "clientInstanceId": "short"}, idempotency_key="k1"),
            "clientInstanceId has an invalid format",
        ),
        (
            lambda s: s.start({**START, "clientInstanceId": ".wp-7f3c9a1e"}, idempotency_key="k1"),
            "clientInstanceId has an invalid format",
        ),
        (
            lambda s: s.start({**START, "clientInstanceId": "wp 7f3c9a1e2b"}, idempotency_key="k1"),
            "clientInstanceId has an invalid format",
        ),
        (
            lambda s: s.start({**START, "clientInstanceId": "w" * 129}, idempotency_key="k1"),
            "clientInstanceId has an invalid format",
        ),
        (
            lambda s: s.start({**START, "clientInstanceId": "wp-7f3c9a1e\n"}, idempotency_key="k1"),
            "clientInstanceId has an invalid format",
        ),
        (
            lambda s: s.start({**START, "locale": "Turkish"}, idempotency_key="k1"),
            "locale has an invalid format",
        ),
        (
            lambda s: s.start({**START, "programId": "not-a-uuid"}, idempotency_key="k1"),
            "programId has an invalid format",
        ),
        (
            lambda s: s.start({**START, "externalCustomerId": "x" * 129}, idempotency_key="k1"),
            "externalCustomerId must be at most 128",
        ),
        (
            lambda s: s.start({**START, "password": "p" * 257}, idempotency_key="k1"),
            "password must be at most 256",
        ),
        (
            lambda s: s.start({**START, "otpChannel": "SMS"}, idempotency_key="k1"),
            "does not accept otpChannel",
        ),
        (
            lambda s: s.start({**START, "endUserId": OPERATION}, idempotency_key="k1"),
            "does not accept endUserId",
        ),
        (
            lambda s: s.start({**START, "storeDisplayName": "Shop"}, idempotency_key="k1"),
            "does not accept storeDisplayName",
        ),
        (lambda s: s.start(START, idempotency_key="k1", end_user_ip="not-an-ip"), "end_user_ip"),
        (lambda s: s.resend({**TARGET, "challengeId": "abc"}), "challengeId has an invalid format"),
        (
            lambda s: s.complete({**TARGET, "challengeId": CHALLENGE, "code": "12a456"}),
            "code has an invalid format",
        ),
        (
            lambda s: s.complete({**TARGET, "challengeId": CHALLENGE, "code": "123"}),
            "code has an invalid format",
        ),
        (
            lambda s: s.complete({**TARGET, "challengeId": CHALLENGE, "code": "12345678901"}),
            "code has an invalid format",
        ),
        (
            lambda s: s.complete({**TARGET, "challengeId": CHALLENGE, "code": 123456}),
            "code must be a string",
        ),
        (
            lambda s: s.complete(
                {**TARGET, "challengeId": CHALLENGE, "code": "123456", "newPassword": "short"}
            ),
            "newPassword must be at least 8",
        ),
        (lambda s: s.complete({**TARGET, "challengeId": CHALLENGE}), "requires code"),
        (lambda s: s.refresh("at_cust_access_not_refresh"), "refreshToken has an invalid format"),
        (
            lambda s: s.revoke(program_id=PROGRAM, external_customer_id="cust-1"),
            "requires clientInstanceId",
        ),
        (
            lambda s: s.revoke({**TARGET, "reason": "LOGOUT"}),
            "reason must be one of USER_DELETED, WALLET_DETACHED, CREDENTIALS_CHANGED",
        ),
        (lambda s: s.revoke({**TARGET, "endUserId": OPERATION}), "does not accept the filter"),
    ]


@pytest.mark.parametrize("run, message", _session_cases())
def test_customer_session_fields_are_validated_before_anything_is_sent(gateway, run, message):
    double, client = gateway()
    with pytest.raises(ConfigurationError, match=message):
        run(client.wallet().customer_sessions)
    assert double.requests == [] and double.token_requests == []


def test_snake_case_keywords_become_the_wire_names(gateway):
    double, client = gateway()
    client.wallet().customer_sessions.start(
        program_id=PROGRAM,
        external_customer_id="cust-1",
        client_instance_id="wp-7f3c9a1e2b4d",
        client_label="Mağaza: example.com",
        locale="tr",
        idempotency_key="start-1",
    )
    assert body_of(double.requests[0]) == START


def test_a_refresh_takes_no_key_resend_and_complete_send_one_only_when_given(gateway):
    double, client = gateway()
    sessions = client.wallet().customer_sessions
    sessions.resend({**TARGET, "challengeId": CHALLENGE}, idempotency_key="resend-1")
    sessions.resend({**TARGET, "challengeId": CHALLENGE})
    sessions.complete(
        {**TARGET, "challengeId": CHALLENGE, "code": "123456"}, idempotency_key="complete-1"
    )
    assert double.requests[0].header("Idempotency-Key") == "resend-1"
    assert double.requests[1].header("Idempotency-Key") is None
    assert double.requests[2].header("Idempotency-Key") == "complete-1"
    with pytest.raises(ConfigurationError, match="does not take an Idempotency-Key"):
        sessions.refresh("at_custr_refresh_1", idempotency_key="refresh-1")
    with pytest.raises(ConfigurationError, match="does not take an Idempotency-Key"):
        sessions.revoke(TARGET, idempotency_key="revoke-1")
    assert len(double.requests) == 3


@pytest.mark.parametrize(
    "change, message",
    [
        (
            {"customerContact": {"email": "ayse@example.com", "phone": "+90"}},
            "customerContact does not accept phone",
        ),
        ({"customerContact": {"email": "not-an-email"}}, "customerContact.email"),
        ({"customerContact": {"email": "a" * 150 + "@example.com"}}, "customerContact.email"),
        ({"customerContact": "ayse@example.com"}, "customerContact must be a mapping"),
        (
            {"externalCustomerId": None, "customerContact": {"email": "ayse@example.com"}},
            "requires externalCustomerId with customerContact",
        ),
        (
            {"accountType": "BUSINESS", "customerContact": {"email": "ayse@example.com"}},
            "only with accountType PERSONAL",
        ),
    ],
)
def test_customer_contact_on_create_end_user_is_checked(gateway, change, message):
    double, client = gateway()
    base = {
        "programId": PROGRAM,
        "accountType": "PERSONAL",
        "phone": "+905301234567",
        "externalCustomerId": "cust-1",
    }
    with pytest.raises(ConfigurationError, match=message):
        client.wallet().end_users.create({**base, **change}, idempotency_key="eu-1")
    assert double.requests == []


def test_customer_contact_is_sent_trimmed(gateway):
    double, client = gateway()
    client.wallet().end_users.create(
        program_id=PROGRAM,
        account_type="PERSONAL",
        phone="+905301234567",
        external_customer_id="cust-1",
        customer_contact={"email": "  ayse@example.com "},
        idempotency_key="eu-1",
    )
    assert body_of(double.requests[0])["customerContact"] == {"email": "ayse@example.com"}


def test_trimmed_fields_the_end_user_ip_header_and_a_signed_revoke_query(gateway, test_key_pair):
    double, client = gateway()
    sessions = client.wallet().customer_sessions
    sessions.start(
        {**START, "externalCustomerId": "  cust-1 ", "clientLabel": " Mağaza: example.com "},
        idempotency_key="start-1",
        end_user_ip="2001:db8::1",
    )
    start = double.requests[0]
    assert body_of(start)["externalCustomerId"] == "cust-1"
    assert body_of(start)["clientLabel"] == "Mağaza: example.com"
    assert start.header("X-Lunixi-End-User-Ip") == "2001:db8::1"
    assert start.header("Idempotency-Key") == "start-1"
    sessions.revoke(**TARGET, reason=WalletCustomerSessionRevokeReason.CREDENTIALS_CHANGED)
    revoke = double.requests[1]
    assert revoke.method == "DELETE"
    assert revoke.body is None
    assert path_of(revoke) == "/api/v1/wallet/customer-sessions"
    assert {key: value[0] for key, value in query_of(revoke).items()} == {
        **TARGET,
        "reason": "CREDENTIALS_CHANGED",
    }
    for request in double.requests:
        assert_gateway_verifies(request, test_key_pair[1])
        assert request.header("Authorization") == f"Bearer {TEST_ACCESS_TOKEN}"


# ── Typed errors and no re-sending ───────────────────────────────────────────


def test_complete_is_sent_once_and_not_issued_is_typed(gateway):
    double, client = gateway(
        lambda request: error(503, "WALLET_CUSTOMER_SESSION_NOT_ISSUED", {"retry-after": "1"})
    )
    with pytest.raises(WalletCustomerSessionNotIssuedError) as raised:
        client.wallet().customer_sessions.complete(
            {**TARGET, "challengeId": CHALLENGE, "code": "123456"}, idempotency_key="complete-1"
        )
    assert raised.value.status_code == 503
    assert raised.value.code == "WALLET_CUSTOMER_SESSION_NOT_ISSUED"
    assert raised.value.retry_after == 1
    assert len(double.requests) == 1, "a consumed code is never re-sent, even with a key"


def test_an_upstream_error_is_a_typed_service_error_sent_once(gateway):
    double, client = gateway(lambda request: error(502, "AUTH_UPSTREAM_ERROR"))
    with pytest.raises(WalletCustomerUpstreamError) as raised:
        client.wallet().customer_sessions.start(START, idempotency_key="start-1")
    assert raised.value.status_code == 502
    assert raised.value.code == WalletCustomerSessionErrorCode.UPSTREAM_ERROR
    assert raised.value.retryable is False and raised.value.session_ended is False
    assert len(double.requests) == 1, "not retried, even with a key and max_retries=2"

    refresh_gateway, refreshing = gateway(
        lambda request: error(502, "AUTH_UPSTREAM_ERROR") if is_refresh(request) else ok()
    )
    store = InMemoryWalletCustomerTokenStore()
    store.set(CUSTOMER_KEY, stored(1, expires_at=now() - 1))
    with pytest.raises(WalletCustomerUpstreamError) as through_portal:
        refreshing.wallet().portal(CUSTOMER_KEY, store).get_me()
    assert through_portal.value.customer_key == CUSTOMER_KEY
    assert store.get(CUSTOMER_KEY)["refreshToken"] == "at_custr_refresh_1", "the record is kept"
    assert len(refresh_gateway.requests) == 1


def test_revoke_incomplete_is_typed(gateway):
    double, client = gateway(lambda request: error(503, "WALLET_CUSTOMER_REVOKE_INCOMPLETE"))
    with pytest.raises(WalletCustomerRevokeIncompleteError) as raised:
        client.wallet().customer_sessions.revoke({**TARGET, "reason": "USER_DELETED"})
    assert raised.value.status_code == 503
    assert len(double.requests) == 1


def test_the_error_code_table_carries_only_the_codes_the_gateway_returns():
    codes = [
        value
        for name, value in vars(WalletCustomerSessionErrorCode).items()
        if name.isupper() and isinstance(value, str)
    ]
    for removed in (
        "AUTH_PASSWORD_POLICY_VIOLATION",
        "AUTH_PASSWORD_SETUP_REQUIRED",
        "AUTH_PASSWORD_REQUIRED",
        "AUTH_PASSWORD_NOT_ALLOWED",
    ):
        assert removed not in codes
        assert removed not in WALLET_CUSTOMER_PASSWORD_POLICY_CODES
    assert WalletCustomerSessionErrorCode.PERMISSION_FORBIDDEN == "auth.permission.forbidden"
    assert "WALLET_INSUFFICIENT_SCOPE" not in codes
    for code in (
        "AUTH_CREDENTIAL_BINDING_MISMATCH",
        "AUTH_INTERNAL_ERROR",
        "WALLET_CUSTOMER_REVOKE_INCOMPLETE",
        "WALLET_STORE_NAME_UNAVAILABLE",
        "AUTH_MERCHANT_SESSION_RATE_LIMITED",
        "AUTH_CUSTOMER_PASSWORD_REQUIRED",
        "AUTH_MERCHANT_SESSION_PASSWORD_NOT_EXPECTED",
        "AUTH_UPSTREAM_ERROR",
    ):
        assert code in codes, code
    assert all(
        code.startswith("AUTH_CUSTOMER_PASSWORD_") for code in WALLET_CUSTOMER_PASSWORD_POLICY_CODES
    )


def test_a_401_on_a_customer_session_route_is_not_answered_by_re_sending(gateway):
    double, client = gateway(lambda request: error(401, "AUTH_INVALID_CREDENTIALS"))
    with pytest.raises(ApiError) as raised:
        client.wallet().customer_sessions.start(
            {**START, "password": "wrong-pass"}, idempotency_key="start-1"
        )
    assert raised.value.code == "AUTH_INVALID_CREDENTIALS"
    assert len(double.requests) == 1
    assert len(double.token_requests) == 1, "no second merchant token is minted"


def test_refresh_errors_are_typed_and_a_refresh_is_sent_once(gateway):
    reused_gateway, reused = gateway(lambda request: error(401, "AUTH_REFRESH_REUSED"))
    with pytest.raises(WalletCustomerRefreshReusedError) as raised:
        reused.wallet().customer_sessions.refresh("at_custr_refresh_1")
    assert raised.value.session_ended is True
    assert len(reused_gateway.requests) == 1, "a refresh token is never sent twice"

    binding_gateway, binding = gateway(lambda request: error(401, "AUTH_SESSION_BINDING_MISMATCH"))
    with pytest.raises(WalletCustomerSessionBindingError) as raised_binding:
        binding.wallet().customer_sessions.refresh("at_custr_refresh_1")
    assert raised_binding.value.session_ended is False

    def network(request):
        raise TransportError("socket hang up")

    network_gateway, broken = gateway(network)
    with pytest.raises(ApiError):
        broken.wallet().customer_sessions.refresh("at_custr_refresh_1")
    assert len(network_gateway.requests) == 1, "no retry: the gateway may have rotated it"

    server_gateway, server = gateway(lambda request: error(502, "BAD_GATEWAY"))
    with pytest.raises(ApiError):
        server.wallet().customer_sessions.complete(
            {**TARGET, "challengeId": CHALLENGE, "code": "123456"}, idempotency_key="c-1"
        )
    assert len(server_gateway.requests) == 1, "complete is not retried after a 5xx"


# ── Portal: Bearer + signature ───────────────────────────────────────────────


def test_portal_calls_carry_the_customer_bearer_token_and_the_signature(gateway, test_key_pair):
    double, client = gateway()
    store = InMemoryWalletCustomerTokenStore()
    portal = client.wallet().portal(CUSTOMER_KEY, store)
    assert isinstance(portal, WalletPortalClient)
    portal.save_session(issued(1))
    portal.get_me()
    portal.quote_w2w(
        source_wallet_account_id=ACCOUNT,
        destination_wallet_no="5810763412",
        amount="12550",
        currency="TRY",
    )
    portal.get_loyalty_balance(LOYALTY, lot_limit=10)
    for request in double.requests:
        assert request.header("Authorization") == "Bearer at_cust_access_1"
        assert request.header("X-Key-Id")
        assert_gateway_verifies(request, test_key_pair[1])
    assert path_of(double.requests[0]) == "/api/portal/v1/wallet/me"
    assert double.requests[1].header("Digest"), "a body is digested and the digest signed"
    assert double.requests[2].path == (
        f"/api/portal/v1/wallet/me/loyalty/balance?loyaltyProgramId={LOYALTY}&lotLimit=10"
    )
    assert double.token_requests == [], "no merchant access token is minted for portal calls"


PORTAL_INVOCATIONS: Dict[str, Callable[[WalletPortalClient], Any]] = {
    "getMe": lambda p: p.get_me(),
    "getBalances": lambda p: p.get_balances(),
    "listWallets": lambda p: p.list_wallets(),
    "getLimits": lambda p: p.get_limits(operation_type="W2W", currency="TRY"),
    "getKycLevel": lambda p: p.get_kyc_level(),
    "listOperations": lambda p: p.list_operations(statuses=["COMPLETED", "FAILED"], limit=20),
    "getOperation": lambda p: p.get_operation(OPERATION),
    "getOperationReceipt": lambda p: p.get_operation_receipt(OPERATION),
    "startCardTopup": lambda p: p.start_card_topup(
        credit_wallet_account_id=ACCOUNT,
        amount="25000",
        currency="TRY",
        return_url="https://shop.example/return",
        idempotency_key="topup-1",
    ),
    "getTopup": lambda p: p.get_topup(OPERATION),
    "quoteW2W": lambda p: p.quote_w2w(
        source_wallet_account_id=ACCOUNT,
        destination_wallet_no="5810763412",
        amount="12550",
        currency="TRY",
    ),
    "initiateW2W": lambda p: p.initiate_w2w(
        source_wallet_account_id=ACCOUNT,
        destination_wallet_no="5810763412",
        amount="12550",
        currency="TRY",
        locale="tr",
        idempotency_key="w2w-init-1",
    ),
    "completeW2W": lambda p: p.complete_w2w(
        OPERATION,
        integrity_hash="a" * 64,
        nonce="b" * 32,
        trusted_action_token="tat_1",
        idempotency_key="w2w-complete-1",
    ),
    "startOperationStepUp": lambda p: p.start_operation_step_up(
        OPERATION, password="wallet-pass-2026", locale="tr", idempotency_key="stepup_req_0001"
    ),
    "verifyOperationStepUp": lambda p: p.verify_operation_step_up(
        OPERATION, challenge_id=CHALLENGE, code="123456"
    ),
    "priceQrPay": lambda p: p.price_qr_pay(
        payload="LNX1|MERCHANT_DYNAMIC|TRY|sig", source_wallet_account_id=ACCOUNT
    ),
    "payQr": lambda p: p.pay_qr(
        payload="LNX1|P2P_STATIC|TRY|sig",
        source_wallet_account_id=ACCOUNT,
        amount="7500",
        idempotency_key="qr-pay-1",
    ),
    "completeQrPay": lambda p: p.complete_qr_pay(
        QR,
        operation_id=OPERATION,
        integrity_hash="a" * 64,
        nonce="b" * 32,
        otp_code="123456",
        idempotency_key="qr-complete-1",
    ),
    "mintPaymentCode": lambda p: p.mint_payment_code("TRY"),
    "revokePaymentCode": lambda p: p.revoke_payment_code(),
    "listLoyaltyPrograms": lambda p: p.list_loyalty_programs(),
    "getLoyaltyBalance": lambda p: p.get_loyalty_balance(LOYALTY),
    "getLoyaltyHistory": lambda p: p.get_loyalty_history(LOYALTY, limit=50),
    "redeemLoyaltyPoints": lambda p: p.redeem_loyalty_points(
        loyalty_program_id=LOYALTY,
        wallet_account_id=ACCOUNT,
        points="500",
        idempotency_key="redeem-key-0001",
    ),
    "getCashback": lambda p: p.get_cashback(limit=10),
    "getTier": lambda p: p.get_tier(),
    "startPhoneVerification": lambda p: p.start_phone_verification(locale="tr"),
    "completePhoneVerification": lambda p: p.complete_phone_verification(
        challenge_id=CHALLENGE, code="483920"
    ),
    "startEmailChange": lambda p: p.start_email_change(
        new_email="new@example.com",
        password="wallet-pass-2026",
        locale="tr",
        idempotency_key="email-change-key-0001",
    ),
    "getEmailChange": lambda p: p.get_email_change(CHANGE),
    "resendEmailChange": lambda p: p.resend_email_change(CHANGE, locale="tr"),
    "verifyCurrentEmailChange": lambda p: p.verify_current_email_change(CHANGE, code="123456"),
    "completeEmailChange": lambda p: p.complete_email_change(CHANGE, code="654321", locale="tr"),
}


def test_every_portal_route_is_reachable_signed_and_keyed_as_its_route_says(gateway, test_key_pair):
    import re

    double, client = gateway()
    portal = client.wallet().portal(CUSTOMER_KEY, InMemoryWalletCustomerTokenStore())
    portal.save_session(issued(1))
    assert sorted(PORTAL_INVOCATIONS) == sorted(WALLET_PORTAL_ROUTES)
    for name, invoke in PORTAL_INVOCATIONS.items():
        before = len(double.requests)
        invoke(portal)
        assert len(double.requests) == before + 1, name
        request = double.requests[before]
        route = WALLET_PORTAL_ROUTES[name]
        assert request.method == route["method"], name
        pattern = "^" + re.sub(r":[A-Za-z]+", "[^/]+", route["path"]) + "$"
        assert re.match(pattern, path_of(request)), name
        assert bool(request.header("Idempotency-Key")) is route["idempotencyKey"], name
        assert_gateway_verifies(request, test_key_pair[1])
        assert request.header("Authorization") == "Bearer at_cust_access_1", name
        if request.body is not None:
            allowed = {*route.get("required", ()), *route.get("optional", ())}
            for key in body_of(request):
                assert key in allowed, f"{name}: {key}"
    listing = next(
        r for r in double.requests if path_of(r) == "/api/portal/v1/wallet/me/operations"
    )
    assert query_of(listing)["statuses"] == ["COMPLETED,FAILED"]
    redeem = next(r for r in double.requests if path_of(r).endswith("/me/loyalty/redeem"))
    assert body_of(redeem)["idempotencyKey"] == "redeem-key-0001", (
        "the redeem key travels in the body"
    )
    assert redeem.header("Idempotency-Key") is None


def test_price_qr_pay_is_unkeyed_and_pay_qr_carries_the_quote(gateway, test_key_pair):
    double, client = gateway()
    portal = client.wallet().portal(CUSTOMER_KEY, InMemoryWalletCustomerTokenStore())
    portal.save_session(issued(1))
    dynamic = "LNX1|MERCHANT_DYNAMIC|TRY|sig"
    with pytest.raises(ConfigurationError, match="sourceWalletAccountId has an invalid format"):
        portal.price_qr_pay(payload=dynamic, source_wallet_account_id="not-a-uuid")
    with pytest.raises(ConfigurationError, match="priceQuoteId must be at most 128"):
        portal.pay_qr(
            payload=dynamic,
            source_wallet_account_id=ACCOUNT,
            price_quote_id="q" * 129,
            idempotency_key="qr-pay-1",
        )
    assert double.requests == []
    portal.price_qr_pay(payload=dynamic, source_wallet_account_id=ACCOUNT)
    portal.pay_qr(
        payload=dynamic,
        source_wallet_account_id=ACCOUNT,
        price_quote_id="q-1",
        idempotency_key="qr-pay-1",
    )
    price, pay = double.requests
    assert (price.method, path_of(price)) == ("POST", "/api/portal/v1/wallet/me/qr/pay/price")
    assert price.header("Idempotency-Key") is None
    assert body_of(price) == {"payload": dynamic, "sourceWalletAccountId": ACCOUNT}
    assert_gateway_verifies(price, test_key_pair[1])
    assert path_of(pay) == "/api/portal/v1/wallet/me/qr/pay"
    assert pay.header("Idempotency-Key") == "qr-pay-1"
    assert body_of(pay)["priceQuoteId"] == "q-1"


def test_phone_verification_sends_the_optional_key_only_when_given_and_signs_an_empty_body(
    gateway, test_key_pair
):
    double, client = gateway()
    portal = client.wallet().portal(CUSTOMER_KEY, InMemoryWalletCustomerTokenStore())
    portal.save_session(issued(1))
    portal.start_phone_verification(idempotency_key="phone-verify-key-0001")
    portal.start_phone_verification()
    assert path_of(double.requests[0]) == "/api/portal/v1/wallet/me/phone-verification/start"
    assert double.requests[0].header("Idempotency-Key") == "phone-verify-key-0001"
    assert double.requests[1].header("Idempotency-Key") is None
    for request in double.requests:
        assert request.body == "{}"
        assert request.header("Authorization") == "Bearer at_cust_access_1"
        assert_gateway_verifies(request, test_key_pair[1])


def test_email_change_routes_key_and_body_and_completion_forgets_the_session(
    gateway, test_key_pair
):
    def responder(request: RecordedRequest) -> HttpResponse:
        if path_of(request).endswith("/complete"):
            return ok({"changeId": CHANGE, "phase": "COMPLETED", "reauthRequired": True})
        return ok({"changeId": CHANGE, "phase": "CURRENT", "reauthRequired": False})

    double, client = gateway(responder)
    store = InMemoryWalletCustomerTokenStore()
    portal = client.wallet().portal(CUSTOMER_KEY, store)
    portal.save_session(issued(1))
    portal.start_email_change(
        {"newEmail": "new@example.com", "password": "wallet-pass-2026"},
        idempotency_key="email-change-key-0001",
    )
    portal.resend_email_change(CHANGE)
    portal.verify_current_email_change(CHANGE, code="123456")
    assert portal.has_session() is True
    done = portal.complete_email_change(CHANGE, code="654321")
    assert done["reauthRequired"] is True
    base = "/api/portal/v1/wallet/auth/email-change"
    assert [path_of(r) for r in double.requests] == [
        base,
        f"{base}/{CHANGE}/resend",
        f"{base}/{CHANGE}/current",
        f"{base}/{CHANGE}/complete",
    ]
    assert double.requests[0].header("Idempotency-Key") == "email-change-key-0001"
    assert body_of(double.requests[0]) == {
        "newEmail": "new@example.com",
        "password": "wallet-pass-2026",
    }
    for request in double.requests[1:]:
        assert request.header("Idempotency-Key") is None
    for request in double.requests:
        assert request.header("Authorization") == "Bearer at_cust_access_1"
        assert_gateway_verifies(request, test_key_pair[1])
    assert store.get(CUSTOMER_KEY) is None, (
        "the platform ended the sessions: the stored tokens are deleted"
    )
    assert portal.has_session() is False


def test_an_email_change_completion_without_reauth_keeps_the_session(gateway):
    _, client = gateway(
        lambda request: ok({"changeId": CHANGE, "phase": "NEW", "reauthRequired": False})
    )
    portal = client.wallet().portal(CUSTOMER_KEY, InMemoryWalletCustomerTokenStore())
    portal.save_session(issued(1))
    portal.complete_email_change(CHANGE, code="654321")
    assert portal.has_session() is True


def test_portal_end_user_ip_is_checked_once_and_sent_on_every_portal_call(gateway, test_key_pair):
    double, client = gateway()
    store = InMemoryWalletCustomerTokenStore()
    for bad in ("not-an-ip", "300.1.1.1", "", 42):
        with pytest.raises(ConfigurationError, match="end_user_ip must be an IPv4 or IPv6 address"):
            client.wallet().portal(CUSTOMER_KEY, store, end_user_ip=bad)  # type: ignore[arg-type]
    portal = client.wallet().portal(CUSTOMER_KEY, store, end_user_ip=" 203.0.113.7 ")
    assert portal.end_user_ip == "203.0.113.7"
    portal.save_session(issued(1))
    portal.get_me()
    portal.start_email_change(
        new_email="new@example.com",
        password="wallet-pass-2026",
        idempotency_key="email-change-key-0001",
    )
    client.wallet().portal(CUSTOMER_KEY, store, end_user_ip="2001:db8::1").get_balances()
    client.wallet().portal(CUSTOMER_KEY, store).get_tier()
    ips = [request.header("X-Lunixi-End-User-Ip") for request in double.requests]
    assert ips == ["203.0.113.7", "203.0.113.7", "2001:db8::1", None]
    for request in double.requests:
        assert_gateway_verifies(request, test_key_pair[1])


def _portal_cases():
    return [
        (
            lambda p: p.start_operation_step_up(OPERATION, password="p", idempotency_key="short"),
            "invalid format",
        ),
        (
            lambda p: p.start_operation_step_up(
                OPERATION, password="p", idempotency_key="has space 123"
            ),
            "invalid format",
        ),
        (
            lambda p: p.start_operation_step_up(OPERATION, password="p"),
            "Idempotency-Key is required",
        ),
        (
            lambda p: p.verify_operation_step_up(OPERATION, challenge_id=CHALLENGE, code="1234"),
            "code has an invalid format",
        ),
        (
            lambda p: p.initiate_w2w(
                source_wallet_account_id=ACCOUNT,
                amount="100",
                currency="TRY",
                otp_channel="SMS",
                idempotency_key="k1",
            ),
            "does not accept otpChannel",
        ),
        (
            lambda p: p.quote_w2w(source_wallet_account_id=ACCOUNT, amount=125.5, currency="TRY"),
            "minor units",
        ),
        (
            lambda p: p.quote_w2w(
                source_wallet_account_id=ACCOUNT,
                amount="100",
                currency="TRY",
                destination_wallet_no="123",
            ),
            "destinationWalletNo has an invalid format",
        ),
        (
            lambda p: p.initiate_w2w(
                source_wallet_account_id=ACCOUNT, amount="100", currency="TRY"
            ),
            "Idempotency-Key is required",
        ),
        (lambda p: p.get_loyalty_balance(None), "requires loyaltyProgramId"),  # type: ignore[arg-type]
        (lambda p: p.get_loyalty_history(LOYALTY, limit=201), "limit must be an integer"),
        (lambda p: p.list_operations(end_user_id="x"), "does not accept the filter"),
        (lambda p: p.list_operations(statuses=["completed"]), "statuses has an invalid value"),
        (
            lambda p: p.redeem_loyalty_points(
                loyalty_program_id=LOYALTY,
                wallet_account_id=ACCOUNT,
                points="5",
                idempotency_key="short",
            ),
            "idempotencyKey must be at least 8",
        ),
        (lambda p: p.start_phone_verification(idempotency_key="too-short-key"), "invalid format"),
        (lambda p: p.start_phone_verification(locale="Turkish"), "locale has an invalid format"),
        (
            lambda p: p.start_phone_verification(locale="tr", channel="EMAIL"),
            "does not accept channel",
        ),
        (
            lambda p: p.complete_phone_verification(challenge_id=CHALLENGE, code="12"),
            "code has an invalid format",
        ),
        (
            lambda p: p.complete_phone_verification(
                challenge_id=CHALLENGE, code="123456", idempotency_key="phone-verify-key-0001"
            ),
            "does not take an Idempotency-Key",
        ),
        (
            lambda p: p.start_card_topup(
                credit_wallet_account_id=ACCOUNT,
                amount="100",
                currency="TRY",
                buyer="x",
                idempotency_key="t-1",
            ),
            "buyer must be a mapping",
        ),
        (
            lambda p: p.start_email_change(new_email="new@example.com", password="p"),
            "Idempotency-Key is required",
        ),
        (
            lambda p: p.start_email_change(
                new_email="new@example.com", password="p", idempotency_key="short-key"
            ),
            "invalid format",
        ),
        (
            lambda p: p.start_email_change(
                new_email="not-an-address", password="p", idempotency_key="email-change-key-0001"
            ),
            "newEmail has an invalid format",
        ),
        (
            lambda p: p.start_email_change(
                new_email="a" * 150 + "@example.com",
                password="p",
                idempotency_key="email-change-key-0001",
            ),
            "newEmail must be at most 160",
        ),
        (
            lambda p: p.start_email_change(
                new_email="new@example.com", idempotency_key="email-change-key-0001"
            ),
            "requires password",
        ),
        (
            lambda p: p.start_email_change(
                new_email="new@example.com",
                password="p",
                channel="EMAIL",
                idempotency_key="email-change-key-0001",
            ),
            "does not accept channel",
        ),
        (
            lambda p: p.verify_current_email_change(CHANGE, code="12345"),
            "code has an invalid format",
        ),
        (
            lambda p: p.complete_email_change(CHANGE, code="1234567890a"),
            "code has an invalid format",
        ),
        (
            lambda p: p.resend_email_change(CHANGE, locale="tr", new_email="x@example.com"),
            "does not accept newEmail",
        ),
        (lambda p: p.get_email_change(""), "changeId is required"),
    ]


@pytest.mark.parametrize("run, message", _portal_cases())
def test_portal_calls_are_validated_before_anything_is_sent(gateway, run, message):
    double, client = gateway()
    portal = client.wallet().portal(CUSTOMER_KEY, InMemoryWalletCustomerTokenStore())
    portal.save_session(issued(1))
    with pytest.raises(ConfigurationError, match=message):
        run(portal)
    assert double.requests == []


# ── Token store contract ─────────────────────────────────────────────────────


def test_token_store_contract_records_copies_missing_sessions_and_malformed_stores(gateway):
    double, client = gateway()
    store = InMemoryWalletCustomerTokenStore()
    wallet = client.wallet()
    with pytest.raises(ConfigurationError):
        wallet.portal("", store)
    with pytest.raises(ConfigurationError):

        class Incomplete:
            def get(self, key):
                return None

            def set(self, key, record):
                return None

        wallet.portal(CUSTOMER_KEY, Incomplete())
    with pytest.raises(ConfigurationError):
        wallet.portal(CUSTOMER_KEY, store, refresh_skew_seconds=-1)
    portal = wallet.portal(CUSTOMER_KEY, store)

    assert portal.has_session() is False
    with pytest.raises(WalletCustomerSessionExpiredError) as missing:
        portal.get_me()
    assert missing.value.status_code == 0
    assert missing.value.session_ended is True
    assert missing.value.customer_key == CUSTOMER_KEY
    assert double.requests == [], "nothing is sent without a session"

    before = now()
    saved = portal.save_session(issued(1, expires_in=900))
    assert saved["sessionId"] == "cs_session_1"
    record = store.get(CUSTOMER_KEY)
    assert sorted(record) == [
        "accessToken",
        "expiresAt",
        "refreshExpiresAt",
        "refreshToken",
        "sessionId",
    ]
    assert before + 900 <= record["expiresAt"] <= now() + 900
    record["accessToken"] = "tampered"
    assert store.get(CUSTOMER_KEY)["accessToken"] == "at_cust_access_1", (
        "the store hands out copies"
    )
    assert portal.has_session() is True

    with pytest.raises(ApiError):
        portal.save_session(
            {
                "accessToken": "at_live_x",
                "refreshToken": "at_custr_1",
                "expiresIn": 900,
                "refreshExpiresAt": 1,
            }
        )
    with pytest.raises(ApiError):
        portal.save_session({**issued(2), "expiresIn": 0})

    portal.forget_session()
    assert store.get(CUSTOMER_KEY) is None

    class Broken:
        def get(self, key):
            return {"accessToken": "x"}

        def set(self, key, record):
            return None

        def delete(self, key):
            return None

    with pytest.raises(ConfigurationError):
        wallet.portal(CUSTOMER_KEY, Broken()).get_me()


# ── Refresh: single flight, reuse, other processes ───────────────────────────


def refreshing_responder(delay_seconds: float = 0.05):
    rotation = {"n": 1}
    lock = threading.Lock()

    def respond(request: RecordedRequest) -> HttpResponse:
        if is_refresh(request):
            time.sleep(delay_seconds)
            with lock:
                rotation["n"] += 1
                n = rotation["n"]
            return ok(issued(n))
        return ok({"ok": True})

    return respond


def test_an_expiring_access_token_is_refreshed_once_for_many_concurrent_calls(gateway):
    double, client = gateway(refreshing_responder())
    store = InMemoryWalletCustomerTokenStore()
    store.set(CUSTOMER_KEY, stored(1, expires_at=now() + 5))
    first = client.wallet().portal(CUSTOMER_KEY, store)
    second = client.wallet().portal(CUSTOMER_KEY, store)
    calls = [first.get_me, first.get_balances, first.get_tier, second.get_me, second.list_wallets]
    failures: List[BaseException] = []
    barrier = threading.Barrier(len(calls))

    def run(call):
        try:
            barrier.wait()
            call()
        except BaseException as failure:  # pragma: no cover - reported below
            failures.append(failure)

    threads = [threading.Thread(target=run, args=(call,)) for call in calls]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert failures == []
    refreshes = [r for r in double.requests if is_refresh(r)]
    assert len(refreshes) == 1, "one refresh per customer, shared by every portal client"
    assert body_of(refreshes[0]) == {"refreshToken": "at_custr_refresh_1"}
    assert refreshes[0].header("Authorization") == f"Bearer {TEST_ACCESS_TOKEN}", (
        "the refresh is a signed merchant call"
    )
    for request in double.requests:
        if not is_refresh(request):
            assert bearer_of(request) == "at_cust_access_2"
    assert store.get(CUSTOMER_KEY)["refreshToken"] == "at_custr_refresh_2"


def test_a_401_customer_session_invalid_refreshes_once_and_re_sends(gateway):
    rotation = {"n": 1}

    def respond(request):
        if is_refresh(request):
            rotation["n"] += 1
            return ok(issued(rotation["n"]))
        if bearer_of(request) == "at_cust_access_1":
            return error(401, "AUTH_CUSTOMER_SESSION_INVALID")
        return ok({"id": "me"})

    double, client = gateway(respond)
    store = InMemoryWalletCustomerTokenStore()
    store.set(CUSTOMER_KEY, stored(1))
    assert client.wallet().portal(CUSTOMER_KEY, store).get_me() == {"id": "me"}
    assert ["refresh" if is_refresh(r) else bearer_of(r) for r in double.requests] == [
        "at_cust_access_1",
        "refresh",
        "at_cust_access_2",
    ]


def test_a_token_still_refused_after_a_refresh_ends_the_session(gateway):
    double, client = gateway(
        lambda request: (
            ok(issued(2)) if is_refresh(request) else error(401, "AUTH_CUSTOMER_SESSION_INVALID")
        )
    )
    store = InMemoryWalletCustomerTokenStore()
    store.set(CUSTOMER_KEY, stored(1))
    with pytest.raises(WalletCustomerSessionExpiredError) as raised:
        client.wallet().portal(CUSTOMER_KEY, store).get_me()
    assert raised.value.session_ended is True
    assert len([r for r in double.requests if is_refresh(r)]) == 1
    assert store.get(CUSTOMER_KEY) is None


def test_refresh_reuse_deletes_the_record_and_a_binding_error_keeps_it(gateway):
    reused_gateway, reused = gateway(
        lambda request: error(401, "AUTH_REFRESH_REUSED") if is_refresh(request) else ok()
    )
    store = InMemoryWalletCustomerTokenStore()
    store.set(CUSTOMER_KEY, stored(1, expires_at=now() - 1))
    with pytest.raises(WalletCustomerRefreshReusedError) as raised:
        reused.wallet().portal(CUSTOMER_KEY, store).get_me()
    assert raised.value.customer_key == CUSTOMER_KEY
    assert store.get(CUSTOMER_KEY) is None
    assert len(reused_gateway.requests) == 1, "only the refresh was sent"

    _, binding = gateway(lambda request: error(401, "AUTH_SESSION_BINDING_MISMATCH"))
    kept = InMemoryWalletCustomerTokenStore()
    kept.set(CUSTOMER_KEY, stored(1))
    with pytest.raises(WalletCustomerSessionBindingError) as raised_binding:
        binding.wallet().portal(CUSTOMER_KEY, kept).get_me()
    assert raised_binding.value.session_ended is False
    assert kept.get(CUSTOMER_KEY)["accessToken"] == "at_cust_access_1"


def test_an_expired_refresh_token_is_not_sent_and_the_record_is_deleted(gateway):
    double, client = gateway()
    store = InMemoryWalletCustomerTokenStore()
    store.set(CUSTOMER_KEY, {**stored(1, expires_at=now() - 10), "refreshExpiresAt": now() - 1})
    with pytest.raises(WalletCustomerSessionExpiredError):
        client.wallet().portal(CUSTOMER_KEY, store).get_me()
    assert double.requests == []
    assert store.get(CUSTOMER_KEY) is None


def test_a_refresh_made_by_another_process_is_picked_up():
    sent: List[str] = []

    def refresh(token):
        sent.append(token)
        return issued(9)

    tokens = WalletCustomerTokens(refresh)
    store = InMemoryWalletCustomerTokenStore()
    store.set(CUSTOMER_KEY, stored(2))
    # The caller still holds token 1 (it read the store before the other process refreshed).
    record = tokens.refresh(CUSTOMER_KEY, store, "at_cust_access_1")
    assert record["accessToken"] == "at_cust_access_2"
    assert sent == []


def test_refresh_in_progress_waits_and_never_re_sends_the_refresh_token():
    sent: List[str] = []
    store = InMemoryWalletCustomerTokenStore()
    store.set(CUSTOMER_KEY, stored(1, expires_at=now() - 1))

    def refresh(token):
        sent.append(token)
        raise WalletCustomerSessionError(
            "in progress", status_code=409, code="AUTH_REFRESH_IN_PROGRESS"
        )

    waits: List[float] = []

    def sleep(seconds):
        waits.append(seconds)
        if len(waits) == 2:
            store.set(CUSTOMER_KEY, stored(2))  # the other process stored its rotation

    tokens = WalletCustomerTokens(refresh, sleep=sleep)
    record = tokens.refresh(CUSTOMER_KEY, store, "at_cust_access_1")
    assert record["accessToken"] == "at_cust_access_2"
    assert sent == ["at_custr_refresh_1"], "sent once"
    assert waits == [0.25, 0.5]

    stuck_waits: List[float] = []
    stuck = WalletCustomerTokens(refresh, sleep=stuck_waits.append)
    store.set(CUSTOMER_KEY, stored(3, expires_at=now() - 1))
    with pytest.raises(WalletCustomerSessionError) as raised:
        stuck.refresh(CUSTOMER_KEY, store, "at_cust_access_3")
    assert raised.value.code == "AUTH_REFRESH_IN_PROGRESS"
    assert raised.value.session_ended is False
    assert raised.value.customer_key == CUSTOMER_KEY
    assert stuck_waits == [0.25, 0.5, 1.0, 1.5]
    assert store.get(CUSTOMER_KEY)["refreshToken"] == "at_custr_refresh_3", "the record is kept"


def test_a_store_with_with_lock_runs_each_refresh_inside_the_lock():
    locks: List[str] = []

    class LockingStore(InMemoryWalletCustomerTokenStore):
        def with_lock(self, customer_key, work):
            locks.append(customer_key)
            return work()

    store = LockingStore()
    store.set(CUSTOMER_KEY, stored(1, expires_at=now() - 1))
    sent: List[str] = []
    started = threading.Event()
    release = threading.Event()

    def refresh(token):
        sent.append(token)
        started.set()
        release.wait(5)
        return issued(2)

    tokens = WalletCustomerTokens(refresh)
    results: List[Any] = []
    leader = threading.Thread(
        target=lambda: results.append(tokens.refresh(CUSTOMER_KEY, store, "at_cust_access_1"))
    )
    leader.start()
    assert started.wait(5)
    followers = [
        threading.Thread(
            target=lambda: results.append(tokens.refresh(CUSTOMER_KEY, store, "at_cust_access_1"))
        )
        for _ in range(2)
    ]
    for follower in followers:
        follower.start()
    time.sleep(0.2)
    release.set()
    for thread in (leader, *followers):
        thread.join(5)
    assert [record["accessToken"] for record in results] == ["at_cust_access_2"] * 3
    assert locks == [CUSTOMER_KEY]
    assert sent == ["at_custr_refresh_1"]
