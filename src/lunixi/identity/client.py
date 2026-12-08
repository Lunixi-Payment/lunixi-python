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
user allowed an agent to do. Both accept an API key only.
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
    create_mandate_body,
    mandate_list_query,
    revoke_body,
    to_mandate_id,
    verify_body,
)
from .values import IDENTITY_ROUTES

__all__ = ["IdentityClient", "IdentityAgentsClient", "IdentityAgentMandatesClient"]

Request = Optional[Mapping[str, Any]]

_NESTED = ("customer", "device", "session", "source", "account", "metadata")


def _call(api: ApiClient, name: str, **options: Any) -> Any:
    return send_route(api, IDENTITY_ROUTES, name, **options)


class IdentityClient:
    """Device and account-linking signals of a browser trace.

    Attributes:
        agents: :class:`IdentityAgentsClient` — agent verification without a browser.
        agent_mandates: :class:`IdentityAgentMandatesClient` — agent mandates.
    """

    def __init__(self, api: ApiClient) -> None:
        self._api = api
        self.agents = IdentityAgentsClient(api)
        self.agent_mandates = IdentityAgentMandatesClient(api)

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
        signatureAgent, method, authority, path, query?}}``, or none),
        ``surface`` (``api`` | ``mcp``), ``idempotencyKey``, ``mandateId``,
        ``amount``, ``currency``, ``subjectRef``, ``context`` (``toolName``,
        ``productContext``, ``recipientRef``), ``consume``; snake-case keyword
        names work too (``idempotency_key=``). Only an HTTP message signature is
        accepted as proof; ``agentProof.botTrust`` is refused before sending.
        The idempotency key travels in the body: the same key for a retry of the
        same request returns the first answer (``replayed: True``) and the
        mandate is not debited twice; the same key with another request is 409
        ``identity.agent_verify.idempotency_conflict``.

        Returns ``{verificationId, snapshotId, surface, agent, mandateConsumption,
        proof, computedAt, expiresAt, replayed}``. ``proof.token`` (the signed
        evidence) is present only when ``proof.verifiable`` is true.
        """
        body = verify_body(_merged(request, fields, "agents.verify request"))
        return _data_or_raise(_call(self._api, "verifyAgent", body=body))


class IdentityAgentMandatesClient:
    """Agent mandates — ``/api/v1/identity/agent-mandates``, ``client.identity().agent_mandates``.

    A mandate records what a user allowed an agent to do: for which customer
    (``subject.id``, stored only as a keyed hash), which agent, the amount
    limits (minor-unit strings) and the validity window. It is evidence; it does
    not start or stop a payment. Debiting happens through ``agents.verify`` with
    ``consume=True``. Another merchant's mandate answers as not found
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
        (an aware datetime or an ISO 8601 string).

        Returns the mandate; ``documentJws`` is present only when
        ``documentVerifiable`` is true.
        """
        body = create_mandate_body(_merged(request, fields, "agentMandates.create request"))
        return _data_or_raise(_call(self._api, "createAgentMandate", body=body))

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

    def revoke(self, mandate_id: str, reason: Optional[str] = None) -> Any:
        """Revokes a mandate; revoking a revoked mandate returns it unchanged.
        ``reason``: at most 256 characters."""
        params = {"mandateId": to_mandate_id(mandate_id)}
        body = revoke_body({"reason": reason})
        return _data_or_raise(_call(self._api, "revokeAgentMandate", params=params, body=body))


def _merged(request: Request, fields: Mapping[str, Any], label: str) -> Dict[str, Any]:
    if request is not None and not isinstance(request, Mapping):
        raise ConfigurationError(f"{label} must be an object.")
    return merge_request(request, fields)


def _raise_failure(response: Any) -> None:
    """The agent routes can answer HTTP 200 with ``success: false`` (a mandate that
    is not found: ``code`` ``identity.agent_mandate.not_found``, ``meta.statusCode``
    404). That is raised as an :class:`~lunixi.errors.ApiError` instead of
    returning an empty value (Node ``rejectFailure``)."""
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
