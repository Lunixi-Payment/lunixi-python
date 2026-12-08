"""Identity signals — ``/api/v1/identity/*``, ``client.identity()``.

Bearer-only. The browser fingerprint SDK produces a ``traceId``; your server
reads the linked accounts of that trace and flags or blocks when the device is
shared ("one person, many accounts",
:func:`~lunixi.identity.values.is_identity_device_shared`).

This is a signal surface: it carries risk flags, reason codes, similarity
probabilities and the identity snapshot, not an allow / review / block verdict
(that is the fraud decision). Calls return the envelope's ``data``;
:meth:`IdentityClient.list_sessions` returns a :class:`~lunixi.http.envelope.Page`.
Bodies and filters are checked against
:data:`~lunixi.identity.values.IDENTITY_ROUTES` before sending.

``client.identity().agents`` verifies an agent that called your API or MCP
tool without a browser; ``client.identity().agent_mandates`` records what a
user allowed an agent to do; ``client.identity().agent_confirmation_keys`` holds
the passkeys your users confirm with. They accept an API key only.
"""

from __future__ import annotations

from typing import Any, Dict, Iterator, Mapping, Optional

from .._routes import (
    compact,
    data_of,
    merge_request,
    paginate,
    plain_mapping,
    route_page,
    send_route,
    wire_fields,
)
from ..api_client import ApiClient
from ..errors import ApiError, ConfigurationError
from ..http.envelope import Page
from .agent_request import (
    commit_reservation_body,
    confirm_reservation_body,
    confirmation_key_query,
    confirmation_key_register_body,
    create_mandate_body,
    mandate_challenge_body,
    mandate_list_query,
    release_reservation_body,
    reservation_list_query,
    revoke_body,
    to_confirmation_key_id,
    to_mandate_id,
    to_reservation_id,
    to_verification_id,
    verification_list_query,
    verify_body,
)
from .values import IDENTITY_ROUTES

__all__ = [
    "IdentityClient",
    "IdentityAgentsClient",
    "IdentityAgentMandatesClient",
    "IdentityAgentConfirmationKeysClient",
]

Request = Optional[Mapping[str, Any]]

_NESTED = ("customer", "device", "session", "source", "account", "metadata")


def _call(api: ApiClient, name: str, **options: Any) -> Any:
    return send_route(api, IDENTITY_ROUTES, name, **options)


class IdentityClient:
    """Device and account-linking signals of a browser trace.

    Attributes:
        agents: :class:`IdentityAgentsClient` — agent verification without a browser.
        agent_mandates: :class:`IdentityAgentMandatesClient` — agent mandates.
        agent_confirmation_keys: :class:`IdentityAgentConfirmationKeysClient` — user
            confirmation keys (passkeys).
    """

    def __init__(self, api: ApiClient) -> None:
        self._api = api
        self.agents = IdentityAgentsClient(api)
        self.agent_mandates = IdentityAgentMandatesClient(api)
        self.agent_confirmation_keys = IdentityAgentConfirmationKeysClient(api)

    def analyze_sync(self, request: Request = None, **fields: Any) -> Any:
        """Synchronous analysis: optional ``subjectType``, ``subjectId``, ``productContext``,
        ``integrationMode``, ``customer``, ``device``, ``session``, ``source``, ``account``,
        ``metadata``, ``paymentId``.

        Returns ``{traceId, analysisStatus, riskFlags, reasonCodes, identitySnapshot, …}``.
        """
        return data_of(_call(self._api, "analyzeSync", body=_analyze_body(request, fields)))

    def analyze(self, request: Request = None, **fields: Any) -> Any:
        """Queues the analysis and returns the ``traceId`` at once."""
        return data_of(_call(self._api, "analyze", body=_analyze_body(request, fields)))

    def account_links(self, trace_id: str) -> Any:
        """Other accounts seen on this device / fingerprint / IP (account keys hashed)."""
        return data_of(_call(self._api, "accountLinks", params={"traceId": trace_id}))

    def get_session(self, trace_id: str) -> Any:
        return data_of(_call(self._api, "getSession", params={"traceId": trace_id}))

    def related_sessions(self, trace_id: str, limit: Optional[int] = None) -> Any:
        """Recent sessions of the same device-identity cluster."""
        params = {"traceId": trace_id}
        query = compact({"limit": limit})
        return data_of(_call(self._api, "relatedSessions", params=params, query=query))

    def timeline(self, trace_id: str) -> Any:
        """Session summary and recorded lifecycle events."""
        return data_of(_call(self._api, "timeline", params={"traceId": trace_id}))

    def top_sources(self, **filters: Any) -> Any:
        """Source domains ranked by repeated risky activity; filters ``days``, ``limit``."""
        return data_of(_call(self._api, "topSources", query=filters))

    def list_sessions(self, **filters: Any) -> Page:
        """Filters: ``fingerprintId``, ``deviceId``, ``paymentId``, ``limit``."""
        return route_page(_call(self._api, "listSessions", query=filters))


class IdentityAgentsClient:
    """Agent verification without a browser — ``POST /api/v1/identity/agents/verify``,
    ``client.identity().agents``. Call it from your server with your API key.

    The answer is evidence, not an allow / deny decision, and it never starts a
    payment: your own rule decides. An agent that could not be verified is an
    answer (``agent.classification`` ``verification_failed`` or ``none``), not
    an error.
    """

    def __init__(self, api: ApiClient) -> None:
        self._api = api

    def verify(self, request: Request = None, **fields: Any) -> Any:
        """Verifies the agent proof that reached your server and checks (optionally
        debits) an agent mandate.

        Fields: ``agentProof`` (``{"httpSignature": {signature, signatureInput,
        signatureAgent, method, authority, path, query?, contentDigest?,
        bodyDigest?}}``, or none),
        ``surface`` (``api`` | ``mcp``), ``idempotencyKey``, ``mandateId``,
        ``amount``, ``currency``, ``subjectRef``, ``context`` (``toolName``,
        ``productContext``, ``recipientRef``, ``accountRef``, ``lookbackDays``,
        ``instrumentRef``, ``institutionRef``), ``consume``, ``reserve``,
        ``reserveTtlSeconds``, ``action``, ``argumentsDigest``; snake-case
        keyword names work too (``idempotency_key=``). Only an HTTP message signature is
        accepted as proof; ``agentProof.botTrust`` is refused before sending.
        The idempotency key travels in the body: the same key for a retry of the
        same request returns the first answer (``replayed: True``) and the
        mandate is not debited twice; the same key with another request is 409
        ``identity.agent_verify.idempotency_conflict``.

        ``reserve=True`` holds the amount (or count) instead of debiting it; the
        answer then carries ``mandateReservation`` with ``reservationId`` and
        ``expiresAt``. Confirm the hold with :meth:`commit_reservation` once your
        tool succeeded, give it back with :meth:`release_reservation` when it
        failed. A hold that is neither is given back when it expires
        (``reserveTtlSeconds``, 10-900, default 300). ``action`` names what the
        agent is about to do (``transfer.fast``, ``custom:<name>``);
        ``argumentsDigest`` (:func:`~lunixi.identity.arguments_digest`) binds the
        hold to the exact tool arguments.

        When the agent's signature covers the request body, forward the request's
        ``Content-Digest`` header as ``httpSignature.contentDigest`` and the digest
        of the body you received as ``httpSignature.bodyDigest``
        (:func:`~lunixi.identity.content_digest`); the raw body is never sent.

        Returns ``{verificationId, snapshotId, surface, agent, mandateConsumption,
        mandateReservation?, action?, proof, bodyBound, bodyDigestAlgorithm?,
        recommendation?, computedAt, expiresAt, replayed}``. ``proof.token`` (the
        signed evidence) is present only when ``proof.verifiable`` is true.
        ``bodyBound`` is true when the body you received is the one the agent
        signed. ``recommendation`` (``{decision: allow | deny |
        require_confirmation, reasonCodes, policy, policyVersion, wouldDecide?,
        wouldDecideReasonCodes?}``) is present only when you chose an agent policy
        in the panel: advice about this agent call, not a payment or fraud
        decision; Lunixi never acts on it and your own rule decides.
        """
        body = verify_body(_merged(request, fields, "agents.verify request"))
        return _data_or_raise(_call(self._api, "verifyAgent", body=body))

    def commit_reservation(
        self, reservation_id: str, request: Request = None, **fields: Any
    ) -> Any:
        """Confirms a hold made by :meth:`verify` with ``reserve=True``, once your
        tool succeeded. Fields: ``amount``, ``argumentsDigest`` (both must be the
        ones of the hold), ``idempotencyKey`` (``idempotency_key=`` works too),
        ``confirmation`` (the user's passkey assertion ``{type: "webauthn",
        challengeId, credentialId, clientDataJSON, authenticatorData,
        signature}`` for a challenge of
        :meth:`create_reservation_confirmation_challenge`; required when the
        mandate asks for the user's confirmation, always verified when given).

        Returns ``{mandateId, reservationId, outcome, applied, replayed,
        reservationStatus, releaseReason?, status, consumedTotal, consumedCount,
        availableTotal, userConfirmed, confirmationRequired?,
        confirmationReason?}``; ``userConfirmed`` (every step answer) says whether a
        verified confirmation is recorded on the hold. A hold confirmed with
        :meth:`confirm_reservation` needs no ``confirmation`` here. A hold that cannot be confirmed (expired,
        released, different amount or arguments) is an answer with
        ``applied: False`` and the ``outcome``, not an error.
        ``confirmation_required`` (no confirmation) and ``confirmation_invalid``
        (not accepted; why in ``confirmationReason``) leave the hold open until
        it expires. A reservation that is not found raises
        :class:`~lunixi.errors.ApiError` (``status_code`` 404, code
        ``identity.agent_mandate.reservation_not_found``).
        """
        params = {"reservationId": to_reservation_id(reservation_id)}
        body = commit_reservation_body(_merged(request, fields, "agents.commitReservation options"))
        return _data_or_raise(_call(self._api, "commitAgentReservation", params=params, body=body))

    def confirm_reservation(
        self, reservation_id: str, request: Request = None, **fields: Any
    ) -> Any:
        """Verifies the user's passkey confirmation of an open hold BEFORE your tool
        runs, and records it on the hold. Fields: ``confirmation`` (the assertion for
        a challenge of :meth:`create_reservation_confirmation_challenge`),
        ``idempotencyKey``. The hold stays open: commit it (no assertion needed any
        more) once your tool succeeded, or release it when the tool failed (the
        amount comes back).

        Returns the step answer of :meth:`commit_reservation`: ``outcome``
        ``confirmed`` (``userConfirmed: True``; an already confirmed hold answers
        ``confirmed`` with ``applied: False``), or, with ``applied: False``,
        ``confirmation_invalid`` (why in ``confirmationReason``),
        ``reservation_expired``, ``reservation_committed``, ``reservation_released``.
        A reservation that is not found raises :class:`~lunixi.errors.ApiError`
        (``status_code`` 404, code ``identity.agent_mandate.reservation_not_found``).
        """
        params = {"reservationId": to_reservation_id(reservation_id)}
        body = confirm_reservation_body(
            _merged(request, fields, "agents.confirmReservation options")
        )
        return _data_or_raise(_call(self._api, "confirmAgentReservation", params=params, body=body))

    def release_reservation(
        self, reservation_id: str, request: Request = None, **fields: Any
    ) -> Any:
        """Gives a hold back, when your tool failed or your own rule refused.
        Field: ``idempotencyKey``. A confirmed hold is never given back
        (``applied: False``, ``outcome: reservation_committed``). Same answer and
        not-found rule as :meth:`commit_reservation`.
        """
        params = {"reservationId": to_reservation_id(reservation_id)}
        body = release_reservation_body(
            _merged(request, fields, "agents.releaseReservation options")
        )
        return _data_or_raise(_call(self._api, "releaseAgentReservation", params=params, body=body))

    def create_reservation_confirmation_challenge(self, reservation_id: str) -> Any:
        """A single-use challenge for the user's passkey prompt, bound to this open
        hold (its amount, currency, action and arguments digest). Valid for 5
        minutes and never past the hold's expiry.

        Returns ``{challengeId, challenge, purpose: "reservation_commit",
        expiresAt}``: pass ``challenge`` (base64url) to the passkey prompt on your
        page, then send the assertion with ``challengeId`` as ``confirmation`` to
        :meth:`commit_reservation`. Not found raises
        :class:`~lunixi.errors.ApiError` 404
        ``identity.agent_mandate.reservation_not_found``; a hold that is no longer
        open 409 ``identity.agent_mandate.reservation_not_open``.
        """
        params = {"reservationId": to_reservation_id(reservation_id)}
        return _data_or_raise(
            _call(self._api, "createAgentReservationConfirmationChallenge", params=params)
        )

    def list_verifications(self, **filters: Any) -> Page:
        """The durable record of your agent verifications, newest first. Filters:
        ``limit`` (1-100, default 25), ``cursor`` (send ``next_cursor`` back
        unchanged), ``classification``, ``mandateId``, ``action``,
        ``recommendation``, ``createdFrom``, ``createdTo`` (an aware datetime or
        an ISO 8601 string, both inclusive); snake-case names work too. A record
        holds ids, the classification, reason codes and the mandate, hold and
        recommendation outcomes; never signature headers or customer references.
        """
        query = verification_list_query(filters)
        response = _call(self._api, "listAgentVerifications", query=query)
        _raise_failure(response)
        return route_page(response)

    def get_verification(self, verification_id: str) -> Any:
        """One verification record by ``verificationId``. Not found raises
        :class:`~lunixi.errors.ApiError` 404 ``identity.agent_verification.not_found``."""
        params = {"verificationId": to_verification_id(verification_id)}
        return _data_or_raise(_call(self._api, "getAgentVerification", params=params))

    def get_policy(self) -> Any:
        """The agent policy chosen in the panel and its recent changes:
        ``{policy: {preset, version, changedBy, changedAt} | None, history}``.
        ``policy`` is ``None`` when none was chosen; :meth:`verify` then answers
        without a recommendation. Read only: the policy is changed in the panel."""
        return _data_or_raise(_call(self._api, "getAgentPolicy"))


class IdentityAgentMandatesClient:
    """Agent mandates — ``/api/v1/identity/agent-mandates``, ``client.identity().agent_mandates``.

    A mandate records what a user allowed an agent to do: for which customer
    (``subject.id``, stored only as a keyed hash), which agent, the amount
    limits (minor-unit strings) and the validity window. It is evidence; it does
    not start or stop a payment. Debiting happens through ``agents.verify`` with
    ``consume=True`` (or ``reserve=True``, then ``agents.commit_reservation``).
    Another merchant's mandate answers as not found
    (:class:`~lunixi.errors.ApiError`, ``status_code`` 404, code
    ``identity.agent_mandate.not_found``).
    """

    def __init__(self, api: ApiClient) -> None:
        self._api = api

    def create(self, request: Request = None, **fields: Any) -> Any:
        """``subject`` (``{"type": "account", "id": ...}``), ``agent`` (``issuerId``,
        ``actorId?``), ``limits`` (``perTransactionMax``, ``totalMax`` as
        minor-unit strings, ``currency``, ``maxCount?``), ``scope?``
        (``productContexts``, ``recipientRefs``), ``validFrom?``, ``validUntil``
        (an aware datetime or an ISO 8601 string), ``actions?`` (1-50
        ``{code, attributes?, limits?, requiresConfirmation?}``), ``tools?``,
        ``audience?``, ``velocity?`` (1-5 ``{windowSeconds, maxAmount?,
        maxCount?}``), ``confirmationAbove?`` (minor-unit string, ``"0"``
        allowed), ``confirmation?`` (the user's passkey assertion for a challenge of
        :meth:`create_confirmation_challenge` made with the same body). A mandate
        without ``actions``, ``tools``, ``audience``, ``velocity`` and
        ``confirmationAbove`` behaves as before; one limited to an agent actor
        (``agent.actorId``) refuses a call that does not present that actor
        (``agent_mismatch``).

        Returns the mandate; ``documentJws`` is present only when
        ``documentVerifiable`` is true. A confirmed mandate reads
        ``userConfirmation: {method: "passkey", confirmed: True, confirmedAt,
        credentialIdHash}``. A confirmation that is not accepted raises
        :class:`~lunixi.errors.ApiError` 400
        ``identity.agent_mandate.confirmation_invalid`` (``details.reason``) and no
        mandate is created.
        """
        body = create_mandate_body(_merged(request, fields, "agentMandates.create request"))
        return _data_or_raise(_call(self._api, "createAgentMandate", body=body))

    def create_confirmation_challenge(self, create_request: Request = None, **fields: Any) -> Any:
        """A single-use challenge (5 minutes) for the user's passkey prompt, bound to
        the create body you are about to send. Pass the exact body of :meth:`create`
        (a ``confirmation`` member is not sent).

        Returns ``{challengeId, challenge, purpose: "mandate_create", expiresAt}``;
        then call :meth:`create` with the same body plus ``confirmation``.
        """
        merged = _merged(
            create_request, fields, "agentMandates.createConfirmationChallenge request"
        )
        body = mandate_challenge_body(merged)
        return _data_or_raise(
            _call(self._api, "createAgentMandateConfirmationChallenge", body=body)
        )

    def get(self, mandate_id: str) -> Any:
        """One mandate. Not found (or another merchant's) raises :class:`~lunixi.errors.ApiError`
        with ``status_code`` 404 and code ``identity.agent_mandate.not_found``."""
        params = {"mandateId": to_mandate_id(mandate_id)}
        return _data_or_raise(_call(self._api, "getAgentMandate", params=params))

    def list(self, **filters: Any) -> Page:
        """One page, newest first. Filters: ``limit`` (1-100), ``cursor`` (send
        ``next_cursor`` back unchanged), ``status`` (``active``, ``revoked``,
        ``exhausted``, ``expired``)."""
        query = mandate_list_query(filters)
        response = _call(self._api, "listAgentMandates", query=query)
        _raise_failure(response)
        return route_page(response)

    def iterate(self, **filters: Any) -> Iterator[Any]:
        """Every mandate matching the filters, page by page."""
        return paginate(lambda current: self.list(**current), filters)

    def list_reservations(self, mandate_id: str, **filters: Any) -> Page:
        """The holds of a mandate, newest first; each row ``{id, status,
        releaseReason, action, toolName, amount, currency, confirmationRequired,
        userConfirmed, createdAt, expiresAt, committedAt, releasedAt}``. Filters:
        ``limit`` (1-100), ``cursor``, ``status`` (``reserved``, ``committed``,
        ``released``, ``expired``). A mandate that is not found raises
        :class:`~lunixi.errors.ApiError` 404 ``identity.agent_mandate.not_found``."""
        params = {"mandateId": to_mandate_id(mandate_id)}
        query = reservation_list_query(filters)
        response = _call(self._api, "listAgentMandateReservations", params=params, query=query)
        _raise_failure(response)
        return route_page(response)

    def revoke(self, mandate_id: str, reason: Optional[str] = None) -> Any:
        """Revokes a mandate; revoking a revoked mandate returns it unchanged.
        ``reason``: at most 256 characters."""
        params = {"mandateId": to_mandate_id(mandate_id)}
        body = revoke_body({"reason": reason})
        return _data_or_raise(_call(self._api, "revokeAgentMandate", params=params, body=body))


class IdentityAgentConfirmationKeysClient:
    """User confirmation keys — ``/api/v1/identity/agent-confirmation-keys``,
    ``client.identity().agent_confirmation_keys``.

    Your user creates a passkey on your domain (the registration runs on your page;
    Lunixi does not check attestation) and you register its public key here. A
    mandate or a hold that asks for the user's confirmation is then confirmed with a
    passkey assertion of that user. Customer ids and credential ids are stored only
    as keyed hashes; another merchant's key answers as not found.
    """

    def __init__(self, api: ApiClient) -> None:
        self._api = api

    def register(self, request: Request = None, **fields: Any) -> Any:
        """``subject`` (``{"type": "account", "id": ...}``), ``credentialId`` (the
        passkey's raw id, base64url), ``publicKey`` (its public JWK: ``ES256`` EC
        P-256 ``x``/``y``; ``RS256`` RSA ``n``/``e``, at least 2048 bits; ``EdDSA``
        OKP Ed25519 ``x``), ``algorithm``, ``rpId`` (the domain the passkey belongs
        to, one of your registered domains).

        Returns the key ``{id, status, subject: {type, hash}, credentialIdHash,
        algorithm, rpId, createdBy, createdAt, lastUsedAt, revokedAt}``. The same
        credential registered twice while active raises
        :class:`~lunixi.errors.ApiError` 409
        ``identity.agent_confirmation_key.already_registered``; an ``rpId`` that is
        not one of your domains 400 ``identity.agent_confirmation_key.rp_id_not_registered``.
        """
        body = confirmation_key_register_body(
            _merged(request, fields, "agentConfirmationKeys.register request")
        )
        return _data_or_raise(_call(self._api, "registerAgentConfirmationKey", body=body))

    def list(self, request: Request = None, **fields: Any) -> Page:
        """The keys of one customer, newest first. Fields: ``subject``
        (``{"type": "account", "id": ...}``), ``status`` (``active`` | ``revoked``),
        ``limit`` (1-100), ``cursor``. The customer id is sent in the body, never in
        the URL."""
        body = confirmation_key_query(
            _merged(request, fields, "agentConfirmationKeys.list request")
        )
        response = _call(self._api, "listAgentConfirmationKeys", body=body)
        _raise_failure(response)
        return route_page(response)

    def revoke(self, key_id: str) -> Any:
        """Revokes a key; a revoked key verifies nothing. Revoking a revoked key
        returns it unchanged. Not found raises :class:`~lunixi.errors.ApiError` 404
        ``identity.agent_confirmation_key.not_found``."""
        params = {"keyId": to_confirmation_key_id(key_id)}
        return _data_or_raise(_call(self._api, "revokeAgentConfirmationKey", params=params))


def _merged(request: Request, fields: Mapping[str, Any], label: str) -> Dict[str, Any]:
    if request is not None and not isinstance(request, Mapping):
        raise ConfigurationError(f"{label} must be an object.")
    return merge_request(request, fields)


def _raise_failure(response: Any) -> None:
    """A mandate, reservation, confirmation key or verification record that is not
    found answers HTTP 404 (``code`` ``identity.agent_mandate.not_found``,
    ``identity.agent_mandate.reservation_not_found``,
    ``identity.agent_confirmation_key.not_found``, ``identity.agent_verification.not_found``),
    which the transport raises as an :class:`~lunixi.errors.ApiError`. An
    envelope with ``success: false`` that still arrives with HTTP 200 is raised
    the same way (status from ``meta.statusCode``) instead of returning an empty
    value (Node ``rejectFailure``)."""
    if not isinstance(response, Mapping) or response.get("success") is not False:
        return
    meta = response.get("meta")
    status = meta.get("statusCode") if isinstance(meta, Mapping) else None
    message = response.get("message")
    code = response.get("code")
    request_id = response.get("requestId")
    raise ApiError(
        message if isinstance(message, str) and message != "" else "Identity request failed.",
        status_code=status if isinstance(status, int) and not isinstance(status, bool) else 0,
        code=code if isinstance(code, str) else None,
        response=dict(response),
        request_id=request_id if isinstance(request_id, str) else None,
    )


def _data_or_raise(response: Any) -> Any:
    _raise_failure(response)
    return data_of(response)


def _analyze_body(request: Request, fields: Mapping[str, Any]) -> Dict[str, Any]:
    merged = merge_request(
        plain_mapping(request, "analyze request") if request is not None else None, fields
    )
    body = compact(wire_fields(merged, "analyze request"))
    for field in _NESTED:
        if body.get(field) is not None:
            plain_mapping(body[field], field)
    if ("subjectType" in body) != ("subjectId" in body):
        raise ConfigurationError("subjectType and subjectId go together.")
    return body
