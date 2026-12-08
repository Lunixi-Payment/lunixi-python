"""Request checks of the agent routes (``agents.verify``, ``agents.*_session``,
``agent_mandates.*``).

The rules mirror the gateway and identity validation of
``POST /api/v1/identity/agents/verify`` and ``/api/v1/identity/agent-mandates``
so that a request the gateway would refuse fails before it leaves the
process. Errors name the field, never its value: signature headers, customer
and recipient references stay out of messages.

Amounts are canonical minor-unit strings (``"12500"``); they are never turned
into numbers. Keys may be given as the wire name (``idempotencyKey``) or in
snake case (``idempotency_key``). Same rules as the Node SDK
``identity/agent-request.js``. Not a public API.
"""

from __future__ import annotations

import datetime as _dt
import ipaddress
import re
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, cast

from .._routes import camel, iso_time
from ..errors import ConfigurationError
from ..validation import amount_minor
from .values import (
    IDENTITY_AGENT_ACTION_LIMIT_FORMS,
    IDENTITY_AGENT_ACTION_NATURES,
    IDENTITY_AGENT_ACTION_RISKS,
    IDENTITY_AGENT_ACTIONS,
    IDENTITY_AGENT_CLASSIFICATIONS,
    IDENTITY_AGENT_CONFIRMATION_ALGORITHMS,
    IDENTITY_AGENT_CONFIRMATION_FIELDS,
    IDENTITY_AGENT_CONFIRMATION_KEY_PUBLIC_KEY_FIELDS,
    IDENTITY_AGENT_CONFIRMATION_KEY_REGISTER_FIELDS,
    IDENTITY_AGENT_CONFIRMATION_KEY_STATUSES,
    IDENTITY_AGENT_DELEGATION_CREATE_FIELDS,
    IDENTITY_AGENT_DELEGATION_MAX_DEPTH,
    IDENTITY_AGENT_DELEGATION_MIN_DEPTH,
    IDENTITY_AGENT_EMERGENCY_STOP_FIELDS,
    IDENTITY_AGENT_ENDPOINT_DOMAIN_FIELDS,
    IDENTITY_AGENT_HTTP_SIGNATURE_FIELDS,
    IDENTITY_AGENT_MANDATE_ACTION_FIELDS,
    IDENTITY_AGENT_MANDATE_CREATE_FIELDS,
    IDENTITY_AGENT_MANDATE_DELEGATION_FIELDS,
    IDENTITY_AGENT_MANDATE_INTEGRITY_FIELDS,
    IDENTITY_AGENT_MANDATE_LIMITS_FIELDS,
    IDENTITY_AGENT_MANDATE_SEARCH_FIELDS,
    IDENTITY_AGENT_MANDATE_STATUSES,
    IDENTITY_AGENT_PRODUCT_CONTEXTS,
    IDENTITY_AGENT_RECIPIENT_DISPLAY_MAX_DIGITS,
    IDENTITY_AGENT_RECIPIENT_DISPLAY_MAX_LENGTH,
    IDENTITY_AGENT_RECOMMENDATION_DECISIONS,
    IDENTITY_AGENT_RESERVATION_CHALLENGE_FIELDS,
    IDENTITY_AGENT_RESERVATION_COMMIT_FIELDS,
    IDENTITY_AGENT_RESERVATION_CONFIRM_FIELDS,
    IDENTITY_AGENT_RESERVATION_RELEASE_FIELDS,
    IDENTITY_AGENT_RESERVATION_STATUSES,
    IDENTITY_AGENT_REVOKE_ALL_FIELDS,
    IDENTITY_AGENT_SESSION_END_FIELDS,
    IDENTITY_AGENT_SESSION_INTROSPECT_FIELDS,
    IDENTITY_AGENT_SESSION_OPEN_CONTEXT_FIELDS,
    IDENTITY_AGENT_SESSION_OPEN_FIELDS,
    IDENTITY_AGENT_SESSION_REFRESH_FIELDS,
    IDENTITY_AGENT_SESSION_REQUESTED_END_REASONS,
    IDENTITY_AGENT_SESSION_STATUSES,
    IDENTITY_AGENT_SURFACES,
    IDENTITY_AGENT_VERIFY_CONTEXT_FIELDS,
    IDENTITY_AGENT_VERIFY_FIELDS,
    IDENTITY_AGENT_VERIFY_INCLUDE_VALUES,
)

__all__ = [
    "verify_body",
    "commit_reservation_body",
    "confirm_reservation_body",
    "release_reservation_body",
    "to_reservation_id",
    "create_mandate_body",
    "mandate_challenge_body",
    "mandate_list_query",
    "reservation_list_query",
    "revoke_body",
    "to_mandate_id",
    "confirmation",
    "confirmation_key_register_body",
    "confirmation_key_query",
    "to_confirmation_key_id",
    "verification_list_query",
    "to_verification_id",
    "to_session_token",
    "to_session_id",
    "open_session_body",
    "introspect_session_body",
    "refresh_session_body",
    "end_session_body",
    "session_list_query",
    "verify_include",
    "delegation_body",
    "revoke_all_body",
    "mandate_search_body",
    "emergency_stop_body",
    "to_issuer_id",
    "issuer_history_query",
    "to_endpoint_domain",
    "endpoint_domain_body",
    "to_endpoint_domain_id",
    "to_directory_id",
]

_IDEMPOTENCY_KEY = re.compile(r"[A-Za-z0-9._:-]{8,128}")
_TOOL_NAME = re.compile(r"[A-Za-z0-9._:/-]{1,128}")
_AGENT_ID = re.compile(r"[A-Za-z0-9._:/@-]{1,128}")
_METHOD = re.compile(r"[A-Za-z]{1,16}")
_CURRENCY = re.compile(r"[A-Z]{3}")
# No leading or trailing whitespace, 1-256 characters (identity REF pattern).
_REFERENCE = re.compile(r"[^\s](?:[^\n\r  ]{0,254}[^\s])?")
_UUID = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", re.IGNORECASE
)
_MAX_SIGNATURE_HEADER = 8192
_MAX_AUTHORITY = 255
_MAX_PATH = 2048
_MAX_CURSOR = 512
_MAX_REASON = 256
_MAX_REFERENCE = 256
_MAX_RECIPIENTS = 50
_MAX_COUNT = 1000000
_MAX_PAGE = 100
_MIN_RESERVE_TTL = 10
_MAX_RESERVE_TTL = 900
_MAX_LOOKBACK_DAYS = 3660
_MAX_ACTIONS = 50
_MAX_TOOLS = 50
_MAX_LIST_REFS = 50
_MAX_AUDIENCE = 260
_MAX_VELOCITY_RULES = 5
_MIN_VELOCITY_WINDOW = 60
_MAX_VELOCITY_WINDOW = 2678400
# ``<family>.<type>`` or ``custom:<name>``; a well-formed code outside the catalog is accepted.
_ACTION_CODE = re.compile(
    r"(?:[a-z][a-z0-9_]{0,31}\.[a-z][a-z0-9_]{0,63}|custom:[a-z0-9][a-z0-9._-]{0,63})"
)
_ARGUMENTS_DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
# One ``Content-Digest`` member computed by you: ``sha-256=:<base64>:`` or ``sha-512=:<base64>:``.
_BODY_DIGEST = re.compile(r"(?:sha-256|sha-512)=:[A-Za-z0-9+/]+={0,2}:")
_BASE64URL = re.compile(r"[A-Za-z0-9_-]+")
_VERIFICATION_ID = re.compile(r"agv_[0-9a-f]{32}")
# The signing key id (``keyid``) of an agent call: 1-128 visible ASCII characters.
_AGENT_KEY_ID = re.compile(r"[\x21-\x7e]{1,128}")
# Characters a masked recipient display cannot hold (C0 / C1 controls, line and paragraph
# separators).
_DISPLAY_CONTROL = re.compile("[\u0000-\u001f\u007f-\u009f\u2028\u2029]")
# The characters JavaScript's ``String.prototype.trim`` removes (the server trims with it).
_JS_TRIM = (
    "\t\n\u000b\u000c\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006"
    "\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
)
# An agent session token: ``ags_`` + base64url of 32 bytes. A secret: never echoed in an error.
_SESSION_TOKEN = re.compile(r"ags_[A-Za-z0-9_-]{43}")
_MIN_SESSION_TTL = 60
_MAX_SESSION_TTL = 86400
_MIN_SESSION_IDLE = 60
_MAX_SESSION_IDLE = 3600
# A publisher directory entry id (lower case, digits, ``.`` ``_`` ``-``; at most 64).
_DIRECTORY_ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
# One label of an agent endpoint domain (the server's rule).
_DOMAIN_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_MAX_DOMAIN_INPUT = 260
_MAX_DOMAIN_HOST = 253
_NO_MONEY_LIMITS = (
    "limits.perTransactionMax, limits.totalMax and limits.currency are required unless "
    "actions lists only catalog actions that carry no amount (a no-money mandate)."
)
_MAX_BODY_DIGEST = 160
_ALLOW_LIST_FIELDS = ("recipientRefs", "instrumentRefs", "institutionRefs")
# Passkey assertion and key sizes (base64url characters), as the gateway checks them.
_MAX_CREDENTIAL_ID = 1364
_MAX_CLIENT_DATA = 4096
_MAX_AUTHENTICATOR_DATA = 2048
_MAX_ASSERTION_SIGNATURE = 1024
_MAX_JWK_MEMBER = 700
_MAX_JWK_ALG = 16
_MAX_JWK_KID = 128
_MAX_RP_ID = 253
_JWK_KEY_TYPES = ("EC", "RSA", "OKP")
_JWK_CURVES = ("P-256", "Ed25519")
# The members each algorithm needs (the server checks the key itself).
_JWK_SHAPES: Dict[str, Dict[str, Any]] = {
    "ES256": {"kty": "EC", "crv": "P-256", "members": ("x", "y")},
    "RS256": {"kty": "RSA", "crv": None, "members": ("n", "e")},
    "EdDSA": {"kty": "OKP", "crv": "Ed25519", "members": ("x",)},
}
# A mandate is granted to the publisher's agent; the server refuses ``agent.actorId`` on creation.
_AGENT_ACTOR_NOT_SUPPORTED = (
    "agent.actorId is not supported: a mandate is granted to the publisher's agent "
    "(agent.issuerId)."
)
# The ``status`` filter of a mandate's reservations (``rejected`` holds are not listed).
_RESERVATION_FILTER_STATUSES = tuple(
    status for status in IDENTITY_AGENT_RESERVATION_STATUSES if status != "rejected"
)
_VERIFICATION_FILTERS = (
    "limit",
    "cursor",
    "classification",
    "mandateId",
    "action",
    "recommendation",
    "sessionId",
    "createdFrom",
    "createdTo",
)
# ``client_data_json`` in snake case is ``clientDataJSON`` on the wire.
_CONFIRMATION_ALIASES = {"clientDataJson": "clientDataJSON"}


def _given(value: Any) -> bool:
    return value is not None and value != ""


def _closed(value: Any, field: str, allowed: Sequence[str]) -> Dict[str, Any]:
    """A mapping with only the listed keys (``None`` members dropped)."""
    if not isinstance(value, Mapping):
        raise ConfigurationError(f"{field} must be an object.")
    out: Dict[str, Any] = {}
    for key, entry in value.items():
        if not isinstance(key, str):
            raise ConfigurationError(f"{field} keys must be strings.")
        wire = camel(key) if "_" in key else key
        if wire not in allowed:
            raise ConfigurationError(f"{field} does not accept {wire}.")
        if wire in out:
            raise ConfigurationError(f"{field} field {wire} is given twice.")
        if entry is not None:
            out[wire] = entry
    return out


def _text(
    value: Any,
    field: str,
    *,
    pattern: Optional["re.Pattern[str]"] = None,
    maximum: Optional[int] = None,
    required: bool = False,
) -> Optional[str]:
    if not _given(value):
        if required:
            raise ConfigurationError(f"{field} is required.")
        return None
    if not isinstance(value, str):
        raise ConfigurationError(f"{field} must be a string.")
    if maximum is not None and len(value) > maximum:
        raise ConfigurationError(f"{field} is longer than {maximum} characters.")
    if pattern is not None and not pattern.fullmatch(value):
        raise ConfigurationError(f"{field} has an invalid format.")
    return value


def _required_text(value: Any, field: str, **rules: Any) -> str:
    return cast(str, _text(value, field, required=True, **rules))


def _reference(value: Any, field: str, required: bool = False) -> Optional[str]:
    return _text(value, field, pattern=_REFERENCE, maximum=_MAX_REFERENCE, required=required)


def _one_of(value: Any, field: str, allowed: Sequence[str]) -> str:
    if not isinstance(value, str) or value not in allowed:
        raise ConfigurationError(f"{field} must be one of {', '.join(allowed)}.")
    return value


def _currency(value: Any, field: str) -> str:
    return _required_text(value, field, pattern=_CURRENCY)


def _minor(value: Any, field: str, positive: bool = True) -> str:
    """A positive (or, with ``positive=False``, non-negative) canonical
    minor-unit string (``"12500"``); numbers are refused."""
    try:
        return amount_minor(value, positive=positive)
    except ConfigurationError:
        raise ConfigurationError(f"{field} must be a canonical string in minor units.") from None


def _integer(value: Any, field: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise ConfigurationError(f"{field} must be an integer from {minimum} to {maximum}.")
    return value


def _boolean(value: Any, field: str) -> bool:
    if not isinstance(value, bool):
        raise ConfigurationError(f"{field} must be a boolean.")
    return value


def to_mandate_id(value: Any) -> str:
    """A mandate id: the UUID the create call returned."""
    return _uuid(value, "mandateId")


def to_reservation_id(value: Any) -> str:
    """A reservation id: the ``mandateReservation.reservationId`` of ``agents.verify``."""
    return _uuid(value, "reservationId")


def _uuid(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _UUID.fullmatch(value.strip()):
        raise ConfigurationError(f"{field} must be a UUID.")
    return value.strip()


def _http_signature(value: Any) -> Dict[str, str]:
    proof = _closed(value, "agentProof.httpSignature", IDENTITY_AGENT_HTTP_SIGNATURE_FIELDS)
    out: Dict[str, str] = {}
    for header in ("signature", "signatureInput", "signatureAgent"):
        entry = _text(
            proof.get(header), f"agentProof.httpSignature.{header}", maximum=_MAX_SIGNATURE_HEADER
        )
        if entry is not None:
            out[header] = entry
    out["method"] = _required_text(
        proof.get("method"), "agentProof.httpSignature.method", pattern=_METHOD
    ).upper()
    out["authority"] = _required_text(
        proof.get("authority"), "agentProof.httpSignature.authority", maximum=_MAX_AUTHORITY
    )
    path = _required_text(proof.get("path"), "agentProof.httpSignature.path", maximum=_MAX_PATH)
    if not path.startswith("/"):
        raise ConfigurationError('agentProof.httpSignature.path must start with "/".')
    out["path"] = path
    query = _text(proof.get("query"), "agentProof.httpSignature.query", maximum=_MAX_PATH)
    if query is not None:
        out["query"] = query[1:] if query.startswith("?") else query
    content_digest = _text(
        proof.get("contentDigest"),
        "agentProof.httpSignature.contentDigest",
        maximum=_MAX_SIGNATURE_HEADER,
    )
    if content_digest is not None:
        out["contentDigest"] = content_digest
    body_digest = _text(
        proof.get("bodyDigest"),
        "agentProof.httpSignature.bodyDigest",
        pattern=_BODY_DIGEST,
        maximum=_MAX_BODY_DIGEST,
    )
    if body_digest is not None:
        out["bodyDigest"] = body_digest
    return out


def _agent_proof(value: Any) -> Dict[str, Any]:
    """``agentProof``: only an HTTP message signature forwarded exactly as it
    reached your server. None (or an empty mapping) means "no proof" and is
    sent as ``{}``: the answer then carries classification ``none``."""
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise ConfigurationError("agentProof must be an object.")
    bot_trust = value.get("botTrust", value.get("bot_trust"))
    if bot_trust is not None:
        raise ConfigurationError(
            "agentProof.botTrust is not accepted by agents.verify: only an HTTP message signature "
            "(agentProof.httpSignature) is (the gateway answers 400 "
            "identity.agent_verify.proof_type_unsupported)."
        )
    proof = _closed(value, "agentProof", ("httpSignature", "botTrust"))
    if "httpSignature" not in proof:
        return {}
    return {"httpSignature": _http_signature(proof["httpSignature"])}


def _verify_context(value: Any) -> Optional[Dict[str, Any]]:
    if value is None:
        return None
    context = _closed(value, "context", IDENTITY_AGENT_VERIFY_CONTEXT_FIELDS)
    out: Dict[str, Any] = {}
    tool_name = _text(context.get("toolName"), "context.toolName", pattern=_TOOL_NAME)
    if tool_name is not None:
        out["toolName"] = tool_name
    if _given(context.get("productContext")):
        out["productContext"] = _one_of(
            context["productContext"], "context.productContext", IDENTITY_AGENT_PRODUCT_CONTEXTS
        )
    for name in ("recipientRef", "accountRef"):
        reference = _reference(context.get(name), f"context.{name}")
        if reference is not None:
            out[name] = reference
    if "lookbackDays" in context:
        out["lookbackDays"] = _integer(
            context["lookbackDays"], "context.lookbackDays", 0, _MAX_LOOKBACK_DAYS
        )
    for name in ("instrumentRef", "institutionRef"):
        reference = _reference(context.get(name), f"context.{name}")
        if reference is not None:
            out[name] = reference
    return out or None


def verify_body(request: Any) -> Dict[str, Any]:
    """Body of ``POST /api/v1/identity/agents/verify``.

    ``surface`` and ``idempotencyKey`` (8-128 of ``A-Z a-z 0-9 . _ : -``) are
    required. ``mandateId`` needs ``amount`` unless ``action`` is given (an
    action that moves no money); ``amount`` and ``currency`` go together.
    ``reserve`` and ``consume`` cannot both be true; ``reserveTtlSeconds``
    (10-900) only with ``reserve=True``.
    """
    body = _closed(request, "agents.verify request", IDENTITY_AGENT_VERIFY_FIELDS)
    out: Dict[str, Any] = {
        "agentProof": _agent_proof(body.get("agentProof")),
        "surface": _one_of(body.get("surface"), "surface", IDENTITY_AGENT_SURFACES),
        "idempotencyKey": _required_text(
            body.get("idempotencyKey"), "idempotencyKey", pattern=_IDEMPOTENCY_KEY
        ),
    }
    if _given(body.get("mandateId")):
        out["mandateId"] = to_mandate_id(body["mandateId"])
    action = _text(body.get("action"), "action", pattern=_ACTION_CODE)
    has_amount = _given(body.get("amount"))
    if "mandateId" in out and action is None and not has_amount:
        raise ConfigurationError("amount is required with mandateId unless action is given.")
    if has_amount != _given(body.get("currency")):
        raise ConfigurationError("amount and currency go together.")
    if has_amount:
        out["amount"] = _minor(body["amount"], "amount")
        out["currency"] = _currency(body["currency"], "currency")
    subject_ref = _reference(body.get("subjectRef"), "subjectRef")
    if subject_ref is not None:
        out["subjectRef"] = subject_ref
    context = _verify_context(body.get("context"))
    if context:
        out["context"] = context
    if "consume" in body:
        out["consume"] = _boolean(body["consume"], "consume")
    if "reserve" in body:
        out["reserve"] = _boolean(body["reserve"], "reserve")
    if out.get("reserve") is True and out.get("consume") is True:
        raise ConfigurationError("reserve and consume cannot both be true.")
    if "reserveTtlSeconds" in body:
        if out.get("reserve") is not True:
            raise ConfigurationError("reserveTtlSeconds is only accepted with reserve: true.")
        out["reserveTtlSeconds"] = _integer(
            body["reserveTtlSeconds"], "reserveTtlSeconds", _MIN_RESERVE_TTL, _MAX_RESERVE_TTL
        )
    if action is not None:
        out["action"] = action
    digest = _text(body.get("argumentsDigest"), "argumentsDigest", pattern=_ARGUMENTS_DIGEST)
    if digest is not None:
        out["argumentsDigest"] = digest
    if _given(body.get("sessionToken")):
        out["sessionToken"] = to_session_token(body["sessionToken"])
    include = verify_include(body.get("include"))
    if include:
        out["include"] = include
    return out


def verify_include(value: Any) -> Optional[List[str]]:
    """``include`` of ``agents.verify``: a list of distinct ``trust`` / ``agentHistory``.
    An empty list is not sent."""
    seen: List[str] = []

    def check(entry: Any, field: str) -> str:
        include = _one_of(entry, field, IDENTITY_AGENT_VERIFY_INCLUDE_VALUES)
        if include in seen:
            raise ConfigurationError(f"{field} is listed twice.")
        seen.append(include)
        return include

    listed = _list(value, "include", len(IDENTITY_AGENT_VERIFY_INCLUDE_VALUES), check)
    return listed or None


def to_session_token(value: Any, field: str = "sessionToken") -> str:
    """An agent session token (``ags_`` + 43 base64url characters), as the agent
    presented it. The error names the field only: the token is a secret."""
    if not isinstance(value, str) or not _SESSION_TOKEN.fullmatch(value):
        raise ConfigurationError(f"{field} has an invalid format.")
    return value


def to_session_id(value: Any) -> str:
    """An agent session id: the ``session.id`` of ``agents.open_session``."""
    return _uuid(value, "sessionId")


def open_session_body(request: Any) -> Dict[str, Any]:
    """Body of ``POST /api/v1/identity/agents/sessions``: ``{agentProof, surface,
    mandateId, subjectRef, idempotencyKey, ttlSeconds?, idleTimeoutSeconds?,
    context?: {toolName?}}``. ``ttlSeconds`` 60-86400 (server default 900),
    ``idleTimeoutSeconds`` 60-3600."""
    body = _closed(request, "agents.openSession request", IDENTITY_AGENT_SESSION_OPEN_FIELDS)
    if "agentProof" not in body:
        raise ConfigurationError("agentProof is required.")
    out: Dict[str, Any] = {
        "agentProof": _agent_proof(body["agentProof"]),
        "surface": _one_of(body.get("surface"), "surface", IDENTITY_AGENT_SURFACES),
        "mandateId": to_mandate_id(body.get("mandateId")),
        "subjectRef": cast(str, _reference(body.get("subjectRef"), "subjectRef", required=True)),
        "idempotencyKey": _required_text(
            body.get("idempotencyKey"), "idempotencyKey", pattern=_IDEMPOTENCY_KEY
        ),
    }
    if "ttlSeconds" in body:
        out["ttlSeconds"] = _integer(
            body["ttlSeconds"], "ttlSeconds", _MIN_SESSION_TTL, _MAX_SESSION_TTL
        )
    if "idleTimeoutSeconds" in body:
        out["idleTimeoutSeconds"] = _integer(
            body["idleTimeoutSeconds"], "idleTimeoutSeconds", _MIN_SESSION_IDLE, _MAX_SESSION_IDLE
        )
    if "context" in body:
        context = _closed(body["context"], "context", IDENTITY_AGENT_SESSION_OPEN_CONTEXT_FIELDS)
        tool_name = _text(context.get("toolName"), "context.toolName", pattern=_TOOL_NAME)
        if tool_name is not None:
            out["context"] = {"toolName": tool_name}
    return out


def introspect_session_body(request: Any) -> Dict[str, Any]:
    """Body of ``POST /api/v1/identity/agents/sessions/introspect``:
    ``{sessionToken, agentProof?}``."""
    body = _closed(
        request, "agents.introspectSession request", IDENTITY_AGENT_SESSION_INTROSPECT_FIELDS
    )
    if not _given(body.get("sessionToken")):
        raise ConfigurationError("sessionToken is required.")
    out: Dict[str, Any] = {"sessionToken": to_session_token(body["sessionToken"])}
    if "agentProof" in body:
        out["agentProof"] = _agent_proof(body["agentProof"])
    return out


def refresh_session_body(options: Any) -> Dict[str, Any]:
    """Body of ``POST /api/v1/identity/agents/sessions/{sessionId}/refresh``:
    ``{idempotencyKey, ttlSeconds?}`` (60-86400)."""
    body = _closed(options, "agents.refreshSession options", IDENTITY_AGENT_SESSION_REFRESH_FIELDS)
    out: Dict[str, Any] = {
        "idempotencyKey": _required_text(
            body.get("idempotencyKey"), "idempotencyKey", pattern=_IDEMPOTENCY_KEY
        )
    }
    if "ttlSeconds" in body:
        out["ttlSeconds"] = _integer(
            body["ttlSeconds"], "ttlSeconds", _MIN_SESSION_TTL, _MAX_SESSION_TTL
        )
    return out


def end_session_body(options: Any) -> Dict[str, str]:
    """Body of ``POST /api/v1/identity/agents/sessions/{sessionId}/end``:
    ``{endReason?}`` (``logout`` by default, or ``ended_by_merchant``)."""
    body = _closed(
        options if options is not None else {},
        "agents.endSession options",
        IDENTITY_AGENT_SESSION_END_FIELDS,
    )
    if not _given(body.get("endReason")):
        return {}
    return {
        "endReason": _one_of(
            body["endReason"], "endReason", IDENTITY_AGENT_SESSION_REQUESTED_END_REASONS
        )
    }


def session_list_query(filters: Any) -> Dict[str, Any]:
    """Filters of ``agent_mandates.list_sessions``: ``limit`` (1-100), ``cursor``,
    ``status`` (``active``, ``ended``, ``expired``)."""
    query = _closed(
        filters if filters is not None else {},
        "agentMandates.listSessions filters",
        ("limit", "cursor", "status"),
    )
    out: Dict[str, Any] = {}
    if "limit" in query:
        out["limit"] = _page_limit(query["limit"])
    cursor = _text(query.get("cursor"), "cursor", maximum=_MAX_CURSOR)
    if cursor is not None:
        out["cursor"] = cursor
    if _given(query.get("status")):
        out["status"] = _one_of(query["status"], "status", IDENTITY_AGENT_SESSION_STATUSES)
    return out


def _base64url(value: Any, field: str, maximum: int, required: bool = True) -> Optional[str]:
    return _text(value, field, pattern=_BASE64URL, maximum=maximum, required=required)


def confirmation(value: Any, field: str = "confirmation") -> Dict[str, str]:
    """``confirmation``: the passkey assertion your page obtained from the user,
    ``{type: "webauthn", challengeId, credentialId, clientDataJSON,
    authenticatorData, signature}``. The SDK checks the shape and the sizes only;
    the server verifies the assertion."""
    if isinstance(value, Mapping):
        value = {
            _CONFIRMATION_ALIASES.get(
                camel(key) if isinstance(key, str) and "_" in key else key, key
            ): entry
            for key, entry in value.items()
        }
    assertion = _closed(value, field, IDENTITY_AGENT_CONFIRMATION_FIELDS)
    if assertion.get("type") != "webauthn":
        raise ConfigurationError(f"{field}.type must be webauthn.")
    return {
        "type": "webauthn",
        "challengeId": _uuid(assertion.get("challengeId"), f"{field}.challengeId"),
        "credentialId": cast(
            str,
            _base64url(assertion.get("credentialId"), f"{field}.credentialId", _MAX_CREDENTIAL_ID),
        ),
        "clientDataJSON": cast(
            str,
            _base64url(
                assertion.get("clientDataJSON"), f"{field}.clientDataJSON", _MAX_CLIENT_DATA
            ),
        ),
        "authenticatorData": cast(
            str,
            _base64url(
                assertion.get("authenticatorData"),
                f"{field}.authenticatorData",
                _MAX_AUTHENTICATOR_DATA,
            ),
        ),
        "signature": cast(
            str,
            _base64url(assertion.get("signature"), f"{field}.signature", _MAX_ASSERTION_SIGNATURE),
        ),
    }


def commit_reservation_body(options: Any) -> Dict[str, Any]:
    """Body of ``POST /api/v1/identity/agents/reservations/{reservationId}/commit``:
    ``{amount?, argumentsDigest?, idempotencyKey, confirmation?, currency?, action?,
    recipientRef?, agentKeyId?}``. ``amount`` and ``argumentsDigest`` must be the ones
    the reservation was made with; ``confirmation`` is the passkey assertion of a
    challenge made for this reservation. ``currency``, ``action``, ``recipientRef``
    (hashed by the server, not stored) and ``agentKeyId`` are checked only when sent:
    each must match the hold."""
    body = _closed(
        options, "agents.commitReservation options", IDENTITY_AGENT_RESERVATION_COMMIT_FIELDS
    )
    out: Dict[str, Any] = {}
    if _given(body.get("amount")):
        out["amount"] = _minor(body["amount"], "amount")
    digest = _text(body.get("argumentsDigest"), "argumentsDigest", pattern=_ARGUMENTS_DIGEST)
    if digest is not None:
        out["argumentsDigest"] = digest
    out["idempotencyKey"] = _required_text(
        body.get("idempotencyKey"), "idempotencyKey", pattern=_IDEMPOTENCY_KEY
    )
    if "confirmation" in body:
        out["confirmation"] = confirmation(body["confirmation"])
    binding = {
        "currency": _text(body.get("currency"), "currency", pattern=_CURRENCY),
        "action": _text(body.get("action"), "action", pattern=_ACTION_CODE),
        "recipientRef": _reference(body.get("recipientRef"), "recipientRef"),
        "agentKeyId": _text(body.get("agentKeyId"), "agentKeyId", pattern=_AGENT_KEY_ID),
    }
    for key, value in binding.items():
        if value is not None:
            out[key] = value
    return out


def _utf16_length(value: str) -> int:
    return len(value.encode("utf-16-le", "surrogatepass")) // 2


def to_recipient_display(value: Any) -> str:
    """``recipientDisplay``: the recipient as you show it to the user, masked by you
    (``TR** **** **** **** **** **26``, ``A*** Y****``). A string of 1-128 characters
    (UTF-16 units, after trimming), no control characters and at most 6 digits: an
    unmasked account, card or phone number is refused. The error never contains the
    value. Sent as given."""
    if not isinstance(value, str):
        raise ConfigurationError("recipientDisplay must be a string.")
    display = value.strip(_JS_TRIM)
    if not display or _utf16_length(value) > IDENTITY_AGENT_RECIPIENT_DISPLAY_MAX_LENGTH:
        raise ConfigurationError(
            "recipientDisplay must be 1 to "
            f"{IDENTITY_AGENT_RECIPIENT_DISPLAY_MAX_LENGTH} characters."
        )
    if _DISPLAY_CONTROL.search(display):
        raise ConfigurationError("recipientDisplay has an invalid format.")
    if sum(1 for char in display if char.isdecimal()) > IDENTITY_AGENT_RECIPIENT_DISPLAY_MAX_DIGITS:
        raise ConfigurationError(
            "recipientDisplay must be masked: at most "
            f"{IDENTITY_AGENT_RECIPIENT_DISPLAY_MAX_DIGITS} digits."
        )
    return value


def reservation_challenge_body(options: Any) -> Optional[Dict[str, str]]:
    """Body of ``POST /api/v1/identity/agents/reservations/{reservationId}/confirmation-challenge``:
    ``{recipientDisplay?}``. ``None`` (or no ``recipientDisplay``) sends no body."""
    if options is None:
        return None
    body = _closed(
        options,
        "agents.createReservationConfirmationChallenge options",
        IDENTITY_AGENT_RESERVATION_CHALLENGE_FIELDS,
    )
    if "recipientDisplay" not in body:
        return None
    return {"recipientDisplay": to_recipient_display(body["recipientDisplay"])}


def confirm_reservation_body(options: Any) -> Dict[str, Any]:
    """Body of ``POST /api/v1/identity/agents/reservations/{reservationId}/confirm``:
    ``{confirmation, idempotencyKey}``. ``confirmation`` is required here."""
    body = _closed(
        options, "agents.confirmReservation options", IDENTITY_AGENT_RESERVATION_CONFIRM_FIELDS
    )
    if "confirmation" not in body:
        raise ConfigurationError("confirmation is required.")
    return {
        "confirmation": confirmation(body["confirmation"]),
        "idempotencyKey": _required_text(
            body.get("idempotencyKey"), "idempotencyKey", pattern=_IDEMPOTENCY_KEY
        ),
    }


def release_reservation_body(options: Any) -> Dict[str, str]:
    """Body of ``POST /api/v1/identity/agents/reservations/{reservationId}/release``:
    ``{idempotencyKey}``."""
    body = _closed(
        options, "agents.releaseReservation options", IDENTITY_AGENT_RESERVATION_RELEASE_FIELDS
    )
    return {
        "idempotencyKey": _required_text(
            body.get("idempotencyKey"), "idempotencyKey", pattern=_IDEMPOTENCY_KEY
        )
    }


def _instant(value: Any, field: str, required: bool) -> Optional[str]:
    if isinstance(value, _dt.datetime):
        return iso_time(value, field)
    instant = _text(value, field, maximum=40, required=required)
    if instant is None:
        return None
    stamp = instant[:-1] + "+00:00" if instant.endswith(("Z", "z")) else instant
    try:
        _dt.datetime.fromisoformat(stamp)
    except ValueError:
        raise ConfigurationError(f"{field} must be an ISO 8601 timestamp.") from None
    return instant


def _list(
    value: Any,
    field: str,
    maximum: int,
    check: Callable[[Any, str], Any],
    minimum: int = 0,
) -> Optional[List[Any]]:
    if value is None:
        return None
    if not isinstance(value, (list, tuple)) or not minimum <= len(value) <= maximum:
        if minimum > 0:
            raise ConfigurationError(f"{field} must be a list of {minimum} to {maximum} entries.")
        raise ConfigurationError(f"{field} must be a list of at most {maximum} entries.")
    return [check(entry, f"{field}[{index}]") for index, entry in enumerate(value)]


def _reference_list(value: Any, field: str) -> Optional[List[str]]:
    """A list of 1-50 references."""
    return _list(
        value,
        field,
        _MAX_LIST_REFS,
        lambda entry, name: _reference(entry, name, required=True),
        minimum=1,
    )


def _action_attributes(value: Any, field: str) -> Dict[str, Any]:
    """``attributes`` of an action outside the catalog: ``{nature?, limitForms?, risk?, reversible?}``."""
    attributes = _closed(value, field, ("nature", "limitForms", "risk", "reversible"))
    out: Dict[str, Any] = {}
    if "nature" in attributes:
        out["nature"] = _one_of(
            attributes["nature"], f"{field}.nature", IDENTITY_AGENT_ACTION_NATURES
        )
    forms = _list(
        attributes.get("limitForms"),
        f"{field}.limitForms",
        len(IDENTITY_AGENT_ACTION_LIMIT_FORMS),
        lambda entry, name: _one_of(entry, name, IDENTITY_AGENT_ACTION_LIMIT_FORMS),
        minimum=1,
    )
    if forms is not None:
        out["limitForms"] = forms
    if "risk" in attributes:
        out["risk"] = _one_of(attributes["risk"], f"{field}.risk", IDENTITY_AGENT_ACTION_RISKS)
    if "reversible" in attributes:
        out["reversible"] = _boolean(attributes["reversible"], f"{field}.reversible")
    return out


def _action_limits(value: Any, field: str) -> Dict[str, Any]:
    """``limits`` of one action: ``{perTransactionMax?, totalMax?, maxCount?,
    dataScope?: {accountRefs?, lookbackDays?}, allowList?: {recipientRefs?,
    instrumentRefs?, institutionRefs?}}``. Amounts in the mandate currency."""
    limits = _closed(
        value, field, ("perTransactionMax", "totalMax", "maxCount", "dataScope", "allowList")
    )
    out: Dict[str, Any] = {}
    if "perTransactionMax" in limits:
        out["perTransactionMax"] = _minor(limits["perTransactionMax"], f"{field}.perTransactionMax")
    if "totalMax" in limits:
        out["totalMax"] = _minor(limits["totalMax"], f"{field}.totalMax")
    if "perTransactionMax" in out and "totalMax" in out:
        if int(out["perTransactionMax"]) > int(out["totalMax"]):
            raise ConfigurationError(f"{field}.perTransactionMax cannot exceed {field}.totalMax.")
    if "maxCount" in limits:
        out["maxCount"] = _integer(limits["maxCount"], f"{field}.maxCount", 1, _MAX_COUNT)
    if "dataScope" in limits:
        scope = _closed(limits["dataScope"], f"{field}.dataScope", ("accountRefs", "lookbackDays"))
        out_scope: Dict[str, Any] = {}
        accounts = _reference_list(scope.get("accountRefs"), f"{field}.dataScope.accountRefs")
        if accounts is not None:
            out_scope["accountRefs"] = accounts
        if "lookbackDays" in scope:
            out_scope["lookbackDays"] = _integer(
                scope["lookbackDays"], f"{field}.dataScope.lookbackDays", 1, _MAX_LOOKBACK_DAYS
            )
        if not out_scope:
            raise ConfigurationError(f"{field}.dataScope needs accountRefs or lookbackDays.")
        out["dataScope"] = out_scope
    if "allowList" in limits:
        allow = _closed(limits["allowList"], f"{field}.allowList", _ALLOW_LIST_FIELDS)
        out_allow: Dict[str, Any] = {}
        for name in _ALLOW_LIST_FIELDS:
            refs = _reference_list(allow.get(name), f"{field}.allowList.{name}")
            if refs is not None:
                out_allow[name] = refs
        if not out_allow:
            raise ConfigurationError(
                f"{field}.allowList needs recipientRefs, instrumentRefs or institutionRefs."
            )
        out["allowList"] = out_allow
    return out


def _actions(value: Any) -> List[Dict[str, Any]]:
    """``actions``: 1-50 ``{code, attributes?, limits?, requiresConfirmation?,
    requireBodyBound?}``, each code once."""
    seen: set = set()

    def check(entry: Any, field: str) -> Dict[str, Any]:
        action = _closed(entry, field, IDENTITY_AGENT_MANDATE_ACTION_FIELDS)
        code = _required_text(action.get("code"), f"{field}.code", pattern=_ACTION_CODE)
        if code in seen:
            raise ConfigurationError(f"{field}.code is listed twice.")
        seen.add(code)
        rule: Dict[str, Any] = {"code": code}
        if "attributes" in action:
            rule["attributes"] = _action_attributes(action["attributes"], f"{field}.attributes")
        if "limits" in action:
            rule["limits"] = _action_limits(action["limits"], f"{field}.limits")
        if "requiresConfirmation" in action:
            rule["requiresConfirmation"] = _boolean(
                action["requiresConfirmation"], f"{field}.requiresConfirmation"
            )
        if "requireBodyBound" in action:
            rule["requireBodyBound"] = _boolean(
                action["requireBodyBound"], f"{field}.requireBodyBound"
            )
        return rule

    return cast(List[Dict[str, Any]], _list(value, "actions", _MAX_ACTIONS, check, minimum=1))


def _velocity(value: Any) -> List[Dict[str, Any]]:
    """``velocity``: 1-5 ``{windowSeconds, maxAmount?, maxCount?}``, each window once,
    at least one limit."""
    windows: set = set()

    def check(entry: Any, field: str) -> Dict[str, Any]:
        rule = _closed(entry, field, ("windowSeconds", "maxAmount", "maxCount"))
        window = _integer(
            rule.get("windowSeconds"),
            f"{field}.windowSeconds",
            _MIN_VELOCITY_WINDOW,
            _MAX_VELOCITY_WINDOW,
        )
        if window in windows:
            raise ConfigurationError(f"{field}.windowSeconds is listed twice.")
        windows.add(window)
        out: Dict[str, Any] = {"windowSeconds": window}
        if "maxAmount" in rule:
            out["maxAmount"] = _minor(rule["maxAmount"], f"{field}.maxAmount")
        if "maxCount" in rule:
            out["maxCount"] = _integer(rule["maxCount"], f"{field}.maxCount", 1, _MAX_COUNT)
        if len(out) == 1:
            raise ConfigurationError(f"{field} needs maxAmount or maxCount.")
        return out

    return cast(
        List[Dict[str, Any]],
        _list(value, "velocity", _MAX_VELOCITY_RULES, check, minimum=1),
    )


def create_mandate_body(request: Any) -> Dict[str, Any]:
    """Body of ``POST /api/v1/identity/agent-mandates``.

    ``{subject: {type: "account", id}, agent: {issuerId},
    limits: {perTransactionMax, totalMax, currency, maxCount?},
    scope?: {productContexts?, recipientRefs?}, validFrom?, validUntil,
    actions?, tools?, audience?, velocity?, confirmationAbove?, confirmation?}``.
    ``perTransactionMax`` cannot exceed ``totalMax`` (compared exactly). A
    mandate without ``actions``, ``tools``, ``audience``, ``velocity`` and
    ``confirmationAbove`` behaves as before. ``confirmation`` is the passkey
    assertion of a challenge made with the same body.
    """
    body = _closed(request, "agentMandates.create request", IDENTITY_AGENT_MANDATE_CREATE_FIELDS)

    subject = _closed(body.get("subject"), "subject", ("type", "id"))
    if subject.get("type") != "account":
        raise ConfigurationError("subject.type must be account.")
    subject_id = _reference(subject.get("id"), "subject.id", required=True)

    raw_agent = body.get("agent")
    if isinstance(raw_agent, Mapping) and any(
        isinstance(key, str) and camel(key) == "actorId" for key in raw_agent
    ):
        raise ConfigurationError(_AGENT_ACTOR_NOT_SUPPORTED)
    agent = _closed(raw_agent, "agent", ("issuerId",))
    out_agent: Dict[str, str] = {
        "issuerId": _required_text(agent.get("issuerId"), "agent.issuerId", pattern=_AGENT_ID)
    }

    out_limits = _mandate_limits(body)

    out: Dict[str, Any] = {
        "subject": {"type": "account", "id": subject_id},
        "agent": out_agent,
    }
    if out_limits is not None:
        out["limits"] = out_limits
    if "scope" in body:
        scope = _closed(body["scope"], "scope", ("productContexts", "recipientRefs"))
        out_scope: Dict[str, Any] = {}
        contexts = _list(
            scope.get("productContexts"),
            "scope.productContexts",
            len(IDENTITY_AGENT_PRODUCT_CONTEXTS),
            lambda entry, field: _one_of(entry, field, IDENTITY_AGENT_PRODUCT_CONTEXTS),
        )
        if contexts is not None:
            out_scope["productContexts"] = contexts
        recipients = _list(
            scope.get("recipientRefs"),
            "scope.recipientRefs",
            _MAX_RECIPIENTS,
            lambda entry, field: _reference(entry, field, required=True),
        )
        if recipients is not None:
            out_scope["recipientRefs"] = recipients
        out["scope"] = out_scope
    valid_from = _instant(body.get("validFrom"), "validFrom", False)
    if valid_from is not None:
        out["validFrom"] = valid_from
    out["validUntil"] = _instant(body.get("validUntil"), "validUntil", True)
    if "actions" in body:
        out["actions"] = _actions(body["actions"])
    tools = _list(
        body.get("tools"),
        "tools",
        _MAX_TOOLS,
        lambda entry, field: _required_text(entry, field, pattern=_TOOL_NAME),
        minimum=1,
    )
    if tools is not None:
        out["tools"] = tools
    audience = _text(body.get("audience"), "audience", maximum=_MAX_AUDIENCE)
    if audience is not None:
        out["audience"] = audience
    if "velocity" in body:
        out["velocity"] = _velocity(body["velocity"])
    if "confirmationAbove" in body:
        out["confirmationAbove"] = _minor(
            body["confirmationAbove"], "confirmationAbove", positive=False
        )
    if "integrity" in body:
        integrity = _closed(body["integrity"], "integrity", IDENTITY_AGENT_MANDATE_INTEGRITY_FIELDS)
        out["integrity"] = {
            "requireBodyBound": _boolean(
                integrity.get("requireBodyBound"), "integrity.requireBodyBound"
            )
        }
    if "delegation" in body:
        out["delegation"] = _delegation_settings(body["delegation"])
    if "perTransactionMax" not in out.get("limits", {}):
        _check_no_money_rules(out)
    if "confirmation" in body:
        out["confirmation"] = confirmation(body["confirmation"])
    return out


def _mandate_limits(body: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
    """``limits`` of a mandate. ``perTransactionMax``, ``totalMax`` and ``currency`` go
    together; all three (or ``limits`` itself) may be left out only when ``actions``
    lists catalog actions alone (a no-money mandate; the server checks that none carries
    an amount). ``None`` when nothing is to be sent."""
    limits = (
        _closed(body["limits"], "limits", IDENTITY_AGENT_MANDATE_LIMITS_FIELDS)
        if "limits" in body
        else {}
    )
    out: Dict[str, Any] = {}
    if any(field in limits for field in ("perTransactionMax", "totalMax", "currency")):
        out["perTransactionMax"] = _minor(
            limits.get("perTransactionMax"), "limits.perTransactionMax"
        )
        out["totalMax"] = _minor(limits.get("totalMax"), "limits.totalMax")
        if int(out["perTransactionMax"]) > int(out["totalMax"]):
            raise ConfigurationError("limits.perTransactionMax cannot exceed limits.totalMax.")
        out["currency"] = _currency(limits.get("currency"), "limits.currency")
    elif not _only_catalog_actions(body.get("actions")):
        raise ConfigurationError(_NO_MONEY_LIMITS)
    if "maxCount" in limits:
        count = limits["maxCount"]
        if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= _MAX_COUNT:
            raise ConfigurationError(f"limits.maxCount must be an integer from 1 to {_MAX_COUNT}.")
        out["maxCount"] = count
    return out or None


def _only_catalog_actions(actions: Any) -> bool:
    """True for a non-empty ``actions`` list whose every code is in the action catalog."""
    if not isinstance(actions, (list, tuple)) or not actions:
        return False
    return all(
        isinstance(action, Mapping) and action.get("code") in IDENTITY_AGENT_ACTIONS
        for action in actions
    )


def _check_no_money_rules(out: Mapping[str, Any]) -> None:
    """A no-money mandate cannot carry ``confirmationAbove`` or ``velocity[].maxAmount``."""
    if "confirmationAbove" in out:
        raise ConfigurationError(
            "confirmationAbove needs the money limits (limits.perTransactionMax, totalMax, currency)."
        )
    for index, rule in enumerate(out.get("velocity") or []):
        if "maxAmount" in rule:
            raise ConfigurationError(
                f"velocity[{index}].maxAmount needs the money limits "
                "(limits.perTransactionMax, totalMax, currency)."
            )


def _delegation_settings(value: Any) -> Dict[str, Any]:
    """``delegation``: ``{allowed, maxDepth?}``. ``allowed: True`` needs ``maxDepth``
    (1-3); ``allowed: False`` takes none."""
    delegation = _closed(value, "delegation", IDENTITY_AGENT_MANDATE_DELEGATION_FIELDS)
    allowed = _boolean(delegation.get("allowed"), "delegation.allowed")
    if not allowed:
        if "maxDepth" in delegation:
            raise ConfigurationError("delegation.maxDepth is only accepted with allowed: true.")
        return {"allowed": False}
    if "maxDepth" not in delegation:
        raise ConfigurationError("delegation.maxDepth is required with allowed: true.")
    return {
        "allowed": True,
        "maxDepth": _integer(
            delegation["maxDepth"],
            "delegation.maxDepth",
            IDENTITY_AGENT_DELEGATION_MIN_DEPTH,
            IDENTITY_AGENT_DELEGATION_MAX_DEPTH,
        ),
    }


def delegation_body(request: Any) -> Dict[str, Any]:
    """Body of ``POST /api/v1/identity/agent-mandates/{mandateId}/delegations``: the
    create body of the delegated mandate, checked as :func:`create_mandate_body` does
    (``confirmation`` is not accepted), plus ``agentProof`` (the delegating agent's
    HTTP message signature, required) and ``idempotencyKey`` (required)."""
    body = _closed(
        request, "agentMandates.createDelegation request", IDENTITY_AGENT_DELEGATION_CREATE_FIELDS
    )
    if "agentProof" not in body:
        raise ConfigurationError("agentProof is required.")
    agent_proof = _agent_proof(body["agentProof"])
    if "httpSignature" not in agent_proof:
        raise ConfigurationError(
            "agentProof.httpSignature is required: the delegating agent signs the request."
        )
    idempotency_key = _required_text(
        body.get("idempotencyKey"), "idempotencyKey", pattern=_IDEMPOTENCY_KEY
    )
    create = {
        key: entry for key, entry in body.items() if key not in ("agentProof", "idempotencyKey")
    }
    out = create_mandate_body(create)
    out["agentProof"] = agent_proof
    out["idempotencyKey"] = idempotency_key
    return out


def mandate_challenge_body(request: Any) -> Dict[str, Any]:
    """Body of ``POST /api/v1/identity/agent-mandates/confirmation-challenges``: the
    create body you are about to send, checked as :func:`create_mandate_body` does.
    A ``confirmation`` member is not sent: the challenge is bound to the body
    without it."""
    if isinstance(request, Mapping):
        request = {key: entry for key, entry in request.items() if key != "confirmation"}
    return create_mandate_body(request)


def mandate_list_query(filters: Any) -> Dict[str, Any]:
    """Filters of ``agent_mandates.list``: ``limit`` (1-100), ``cursor``, ``status``,
    ``parentMandateId`` (the direct delegated mandates of one mandate)."""
    query = _closed(
        filters if filters is not None else {},
        "agentMandates.list filters",
        ("limit", "cursor", "status", "parentMandateId"),
    )
    out: Dict[str, Any] = {}
    if "limit" in query:
        out["limit"] = _page_limit(query["limit"])
    cursor = _text(query.get("cursor"), "cursor", maximum=_MAX_CURSOR)
    if cursor is not None:
        out["cursor"] = cursor
    if _given(query.get("status")):
        out["status"] = _one_of(query["status"], "status", IDENTITY_AGENT_MANDATE_STATUSES)
    if _given(query.get("parentMandateId")):
        out["parentMandateId"] = _uuid(query["parentMandateId"], "parentMandateId")
    return out


def _page_limit(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= _MAX_PAGE:
        raise ConfigurationError(f"limit must be an integer from 1 to {_MAX_PAGE}.")
    return value


def reservation_list_query(filters: Any) -> Dict[str, Any]:
    """Filters of ``agent_mandates.list_reservations``: ``limit`` (1-100), ``cursor``,
    ``status`` (``reserved``, ``committed``, ``released``, ``expired``)."""
    query = _closed(
        filters if filters is not None else {},
        "agentMandates.listReservations filters",
        ("limit", "cursor", "status"),
    )
    out: Dict[str, Any] = {}
    if "limit" in query:
        out["limit"] = _page_limit(query["limit"])
    cursor = _text(query.get("cursor"), "cursor", maximum=_MAX_CURSOR)
    if cursor is not None:
        out["cursor"] = cursor
    if _given(query.get("status")):
        out["status"] = _one_of(query["status"], "status", _RESERVATION_FILTER_STATUSES)
    return out


def _parse_instant(value: str) -> _dt.datetime:
    stamp = value[:-1] + "+00:00" if value.endswith(("Z", "z")) else value
    moment = _dt.datetime.fromisoformat(stamp)
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=_dt.timezone.utc)


def verification_list_query(filters: Any) -> Dict[str, Any]:
    """Filters of ``agents.list_verifications``: ``limit`` (1-100), ``cursor``,
    ``classification``, ``mandateId``, ``action``, ``recommendation``, ``sessionId``,
    ``createdFrom``, ``createdTo`` (an aware datetime or an ISO 8601 string;
    ``createdFrom`` not after ``createdTo``)."""
    query = _closed(
        filters if filters is not None else {},
        "agents.listVerifications filters",
        _VERIFICATION_FILTERS,
    )
    out: Dict[str, Any] = {}
    if "limit" in query:
        out["limit"] = _page_limit(query["limit"])
    cursor = _text(query.get("cursor"), "cursor", maximum=_MAX_CURSOR)
    if cursor is not None:
        out["cursor"] = cursor
    if _given(query.get("classification")):
        out["classification"] = _one_of(
            query["classification"], "classification", IDENTITY_AGENT_CLASSIFICATIONS
        )
    if _given(query.get("mandateId")):
        out["mandateId"] = to_mandate_id(query["mandateId"])
    action = _text(query.get("action"), "action", pattern=_ACTION_CODE)
    if action is not None:
        out["action"] = action
    if _given(query.get("recommendation")):
        out["recommendation"] = _one_of(
            query["recommendation"], "recommendation", IDENTITY_AGENT_RECOMMENDATION_DECISIONS
        )
    if _given(query.get("sessionId")):
        out["sessionId"] = to_session_id(query["sessionId"])
    for name in ("createdFrom", "createdTo"):
        instant = _instant(query.get(name), name, False)
        if instant is not None:
            out[name] = instant
    if "createdFrom" in out and "createdTo" in out:
        if _parse_instant(out["createdFrom"]) > _parse_instant(out["createdTo"]):
            raise ConfigurationError("createdFrom cannot be after createdTo.")
    return out


def to_verification_id(value: Any) -> str:
    """A verification id: the ``verificationId`` of ``agents.verify`` (``agv_`` + 32
    lowercase hex)."""
    if not isinstance(value, str) or not _VERIFICATION_ID.fullmatch(value.strip()):
        raise ConfigurationError("verificationId has an invalid format.")
    return value.strip()


def to_confirmation_key_id(value: Any) -> str:
    """A confirmation key id: the ``id`` ``agent_confirmation_keys.register`` returned."""
    return _uuid(value, "keyId")


def _subject(value: Any) -> Dict[str, str]:
    subject = _closed(value, "subject", ("type", "id"))
    if subject.get("type") != "account":
        raise ConfigurationError("subject.type must be account.")
    return {"type": "account", "id": cast(str, _reference(subject.get("id"), "subject.id", True))}


def _public_key(value: Any, algorithm: str) -> Dict[str, str]:
    """``publicKey`` of a confirmation key: a public JWK. A private member (``d`` …)
    is refused; ``kty`` and ``crv`` must match the algorithm (ES256: EC P-256 with
    ``x``, ``y``; RS256: RSA with ``n``, ``e``; EdDSA: OKP Ed25519 with ``x``)."""
    jwk = _closed(value, "publicKey", IDENTITY_AGENT_CONFIRMATION_KEY_PUBLIC_KEY_FIELDS)
    out: Dict[str, str] = {"kty": _one_of(jwk.get("kty"), "publicKey.kty", _JWK_KEY_TYPES)}
    if "crv" in jwk:
        out["crv"] = _one_of(jwk["crv"], "publicKey.crv", _JWK_CURVES)
    for member in ("x", "y", "n", "e"):
        entry = _base64url(jwk.get(member), f"publicKey.{member}", _MAX_JWK_MEMBER, required=False)
        if entry is not None:
            out[member] = entry
    alg = _text(jwk.get("alg"), "publicKey.alg", maximum=_MAX_JWK_ALG)
    if alg is not None:
        out["alg"] = alg
    if "use" in jwk:
        out["use"] = _one_of(jwk["use"], "publicKey.use", ("sig",))
    kid = _text(jwk.get("kid"), "publicKey.kid", maximum=_MAX_JWK_KID)
    if kid is not None:
        out["kid"] = kid
    shape = _JWK_SHAPES[algorithm]
    if out["kty"] != shape["kty"] or (shape["crv"] is not None and out.get("crv") != shape["crv"]):
        raise ConfigurationError(f"publicKey does not match algorithm {algorithm}.")
    for member in shape["members"]:
        if member not in out:
            raise ConfigurationError(f"publicKey.{member} is required for {algorithm}.")
    return out


def confirmation_key_register_body(request: Any) -> Dict[str, Any]:
    """Body of ``POST /api/v1/identity/agent-confirmation-keys``:
    ``{subject: {type: "account", id}, credentialId, publicKey, algorithm, rpId}``.
    ``credentialId`` is the passkey's raw id (base64url); ``rpId`` is the domain the
    passkey belongs to, one of your registered domains."""
    body = _closed(
        request,
        "agentConfirmationKeys.register request",
        IDENTITY_AGENT_CONFIRMATION_KEY_REGISTER_FIELDS,
    )
    subject = _subject(body.get("subject"))
    credential_id = cast(
        str, _base64url(body.get("credentialId"), "credentialId", _MAX_CREDENTIAL_ID)
    )
    algorithm = _one_of(body.get("algorithm"), "algorithm", IDENTITY_AGENT_CONFIRMATION_ALGORITHMS)
    public_key = _public_key(body.get("publicKey"), algorithm)
    rp_id = _required_text(body.get("rpId"), "rpId", maximum=_MAX_RP_ID)
    return {
        "subject": subject,
        "credentialId": credential_id,
        "publicKey": public_key,
        "algorithm": algorithm,
        "rpId": rp_id,
    }


def confirmation_key_query(request: Any) -> Dict[str, Any]:
    """Body of ``POST /api/v1/identity/agent-confirmation-keys/query``: ``{subject,
    status?, limit?, cursor?}``. The customer id travels in the body, never in the URL."""
    body = _closed(
        request, "agentConfirmationKeys.list request", ("subject", "status", "limit", "cursor")
    )
    out: Dict[str, Any] = {"subject": _subject(body.get("subject"))}
    if _given(body.get("status")):
        out["status"] = _one_of(body["status"], "status", IDENTITY_AGENT_CONFIRMATION_KEY_STATUSES)
    if "limit" in body:
        out["limit"] = _page_limit(body["limit"])
    cursor = _text(body.get("cursor"), "cursor", maximum=_MAX_CURSOR)
    if cursor is not None:
        out["cursor"] = cursor
    return out


def revoke_body(options: Any) -> Dict[str, str]:
    """Body of ``agent_mandates.revoke``: ``{reason?}`` (at most 256 characters)."""
    body = _closed(
        options if options is not None else {}, "agentMandates.revoke options", ("reason",)
    )
    reason = _text(body.get("reason"), "reason", maximum=_MAX_REASON)
    return {} if reason is None else {"reason": reason}


def revoke_all_body(request: Any) -> Dict[str, str]:
    """Body of ``POST /api/v1/identity/agent-mandates/revoke-all``: exactly one of
    ``subjectRef`` (your customer id; hashed by the server, never stored) or
    ``issuerId``, plus ``reason?`` (at most 256 characters). The error never contains
    the customer id."""
    body = _closed(request, "agentMandates.revokeAll request", IDENTITY_AGENT_REVOKE_ALL_FIELDS)
    subject_ref = _reference(body.get("subjectRef"), "subjectRef")
    issuer_id = _text(body.get("issuerId"), "issuerId", pattern=_AGENT_ID)
    if (subject_ref is None) == (issuer_id is None):
        raise ConfigurationError("Exactly one of subjectRef or issuerId is required.")
    out: Dict[str, str] = (
        {"subjectRef": subject_ref}
        if subject_ref is not None
        else {"issuerId": cast(str, issuer_id)}
    )
    reason = _text(body.get("reason"), "reason", maximum=_MAX_REASON)
    if reason is not None:
        out["reason"] = reason
    return out


def mandate_search_body(request: Any) -> Dict[str, Any]:
    """Body of ``POST /api/v1/identity/agent-mandates/search``: ``subjectRef``
    (required, your customer id), ``status?``, ``issuerId?``, ``limit?`` (1-100),
    ``cursor?``. The customer id travels in the body, never in the URL; the error never
    contains it."""
    body = _closed(request, "agentMandates.search request", IDENTITY_AGENT_MANDATE_SEARCH_FIELDS)
    out: Dict[str, Any] = {
        "subjectRef": cast(str, _reference(body.get("subjectRef"), "subjectRef", required=True))
    }
    if _given(body.get("status")):
        out["status"] = _one_of(body["status"], "status", IDENTITY_AGENT_MANDATE_STATUSES)
    issuer_id = _text(body.get("issuerId"), "issuerId", pattern=_AGENT_ID)
    if issuer_id is not None:
        out["issuerId"] = issuer_id
    if "limit" in body:
        out["limit"] = _page_limit(body["limit"])
    cursor = _text(body.get("cursor"), "cursor", maximum=_MAX_CURSOR)
    if cursor is not None:
        out["cursor"] = cursor
    return out


def emergency_stop_body(request: Any) -> Dict[str, Any]:
    """Body of ``PUT /api/v1/identity/agents/policy/emergency-stop``: ``{suspended,
    reason?}``; ``reason`` (at most 256 characters) is required when turning the stop on."""
    body = _closed(request, "agents.setEmergencyStop request", IDENTITY_AGENT_EMERGENCY_STOP_FIELDS)
    out: Dict[str, Any] = {"suspended": _boolean(body.get("suspended"), "suspended")}
    reason = _text(body.get("reason"), "reason", maximum=_MAX_REASON, required=out["suspended"])
    if reason is not None and reason.strip() != "":
        out["reason"] = reason
    elif out["suspended"]:
        raise ConfigurationError("reason is required.")
    return out


def to_issuer_id(value: Any) -> str:
    """An agent publisher id: 1-128 of ``A-Z a-z 0-9 . _ : / @ -``."""
    return _required_text(
        value.strip() if isinstance(value, str) else value, "issuerId", pattern=_AGENT_ID
    )


def issuer_history_query(options: Any) -> Dict[str, str]:
    """Query of ``agents.get_issuer_history``: ``{keyId?}`` (same format as ``issuerId``)."""
    query = _closed(
        options if options is not None else {}, "agents.getIssuerHistory options", ("keyId",)
    )
    key_id = _text(query.get("keyId"), "keyId", pattern=_AGENT_ID)
    return {} if key_id is None else {"keyId": key_id}


def to_endpoint_domain(raw: Any) -> str:
    """An agent endpoint domain, checked as the server does (``parseAgentEndpointDomain``):
    a host name with an optional port; no scheme, path, query, user info, whitespace,
    wildcard or IP address; at least two labels of 1-63 ``a-z 0-9 -`` (not starting or
    ending with ``-``), at most 253 characters, the last label not all digits; port
    1-65535 without a leading zero. Returns the value as given."""
    if not isinstance(raw, str) or raw.strip() == "":
        raise ConfigurationError("domain is required.")
    if len(raw) > _MAX_DOMAIN_INPUT:
        raise ConfigurationError(f"domain is longer than {_MAX_DOMAIN_INPUT} characters.")
    value = raw.strip().lower()
    if "://" in value:
        raise ConfigurationError("domain must not have a scheme (https://).")
    if re.search(r"\s", value):
        raise ConfigurationError("domain must not contain whitespace.")
    if "*" in value:
        raise ConfigurationError("domain must not be a wildcard.")
    if "@" in value:
        raise ConfigurationError("domain must not contain user info.")
    if re.search(r"[/?#]", value):
        raise ConfigurationError("domain must not have a path, query or fragment.")
    if value.startswith("["):
        raise ConfigurationError("domain must be a host name, not an IP address.")
    colon = value.rfind(":")
    if colon != -1:
        port = value[colon + 1 :]
        value = value[:colon]
        if (
            not re.fullmatch(r"[0-9]{1,5}", port)
            or not 1 <= int(port) <= 65535
            or port.startswith("0")
        ):
            raise ConfigurationError("domain has an invalid port.")
        if ":" in value:
            raise ConfigurationError("domain must be a host name, not an IP address.")
    if value.endswith("."):
        value = value[:-1]
    try:
        ipaddress.ip_address(value)
    except ValueError:
        pass
    else:
        raise ConfigurationError("domain must be a host name, not an IP address.")
    labels = value.split(".")
    if (
        value == ""
        or len(value) > _MAX_DOMAIN_HOST
        or len(labels) < 2
        or any(not _DOMAIN_LABEL.fullmatch(label) for label in labels)
        or re.fullmatch(r"[0-9]+", labels[-1])
    ):
        raise ConfigurationError("domain has an invalid host name.")
    return raw


def endpoint_domain_body(request: Any) -> Dict[str, str]:
    """Body of ``POST /api/v1/identity/agents/endpoint-domains``: ``{domain}``."""
    body = _closed(
        request, "agents.addEndpointDomain request", IDENTITY_AGENT_ENDPOINT_DOMAIN_FIELDS
    )
    return {"domain": to_endpoint_domain(body.get("domain"))}


def to_endpoint_domain_id(value: Any) -> str:
    """An endpoint domain id: the ``id`` of a listed or added domain."""
    return _uuid(value, "domainId")


def to_directory_id(value: Any) -> str:
    """A publisher directory entry id: 1-64 of ``a-z 0-9 . _ -``."""
    return _required_text(
        value.strip() if isinstance(value, str) else value, "directoryId", pattern=_DIRECTORY_ID
    )
