"""Request checks of the agent routes (``agents.verify``, ``agent_mandates.*``).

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
import re
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, cast

from .._routes import camel, iso_time
from ..errors import ConfigurationError
from ..validation import amount_minor
from .values import (
    IDENTITY_AGENT_MANDATE_CREATE_FIELDS,
    IDENTITY_AGENT_MANDATE_STATUSES,
    IDENTITY_AGENT_PRODUCT_CONTEXTS,
    IDENTITY_AGENT_SURFACES,
    IDENTITY_AGENT_VERIFY_FIELDS,
)

__all__ = [
    "verify_body",
    "create_mandate_body",
    "mandate_list_query",
    "revoke_body",
    "to_mandate_id",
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

_SIGNATURE_FIELDS = (
    "signature",
    "signatureInput",
    "signatureAgent",
    "method",
    "authority",
    "path",
    "query",
)
_CONTEXT_FIELDS = ("toolName", "productContext", "recipientRef")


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


def _minor(value: Any, field: str) -> str:
    """A positive canonical minor-unit string (``"12500"``); numbers are refused."""
    try:
        return amount_minor(value, positive=True)
    except ConfigurationError:
        raise ConfigurationError(f"{field} must be a canonical string in minor units.") from None


def to_mandate_id(value: Any) -> str:
    """A mandate id: the UUID the create call returned."""
    if not isinstance(value, str) or not _UUID.fullmatch(value.strip()):
        raise ConfigurationError("mandateId must be a UUID.")
    return value.strip()


def _http_signature(value: Any) -> Dict[str, str]:
    proof = _closed(value, "agentProof.httpSignature", _SIGNATURE_FIELDS)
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


def _verify_context(value: Any) -> Optional[Dict[str, str]]:
    if value is None:
        return None
    context = _closed(value, "context", _CONTEXT_FIELDS)
    out: Dict[str, str] = {}
    tool_name = _text(context.get("toolName"), "context.toolName", pattern=_TOOL_NAME)
    if tool_name is not None:
        out["toolName"] = tool_name
    if _given(context.get("productContext")):
        out["productContext"] = _one_of(
            context["productContext"], "context.productContext", IDENTITY_AGENT_PRODUCT_CONTEXTS
        )
    recipient_ref = _reference(context.get("recipientRef"), "context.recipientRef")
    if recipient_ref is not None:
        out["recipientRef"] = recipient_ref
    return out or None


def verify_body(request: Any) -> Dict[str, Any]:
    """Body of ``POST /api/v1/identity/agents/verify``.

    ``surface`` and ``idempotencyKey`` (8-128 of ``A-Z a-z 0-9 . _ : -``) are
    required. ``mandateId`` needs ``amount``; ``amount`` and ``currency`` go
    together.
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
    has_amount = _given(body.get("amount"))
    if "mandateId" in out and not has_amount:
        raise ConfigurationError("amount is required with mandateId.")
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
        if not isinstance(body["consume"], bool):
            raise ConfigurationError("consume must be a boolean.")
        out["consume"] = body["consume"]
    return out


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
    value: Any, field: str, maximum: int, check: Callable[[Any, str], Any]
) -> Optional[List[Any]]:
    if value is None:
        return None
    if not isinstance(value, (list, tuple)) or len(value) > maximum:
        raise ConfigurationError(f"{field} must be a list of at most {maximum} entries.")
    return [check(entry, f"{field}[{index}]") for index, entry in enumerate(value)]


def create_mandate_body(request: Any) -> Dict[str, Any]:
    """Body of ``POST /api/v1/identity/agent-mandates``.

    ``{subject: {type: "account", id}, agent: {issuerId, actorId?},
    limits: {perTransactionMax, totalMax, currency, maxCount?},
    scope?: {productContexts?, recipientRefs?}, validFrom?, validUntil}``.
    ``perTransactionMax`` cannot exceed ``totalMax`` (compared exactly).
    """
    body = _closed(request, "agentMandates.create request", IDENTITY_AGENT_MANDATE_CREATE_FIELDS)

    subject = _closed(body.get("subject"), "subject", ("type", "id"))
    if subject.get("type") != "account":
        raise ConfigurationError("subject.type must be account.")
    subject_id = _reference(subject.get("id"), "subject.id", required=True)

    agent = _closed(body.get("agent"), "agent", ("issuerId", "actorId"))
    out_agent: Dict[str, str] = {
        "issuerId": _required_text(agent.get("issuerId"), "agent.issuerId", pattern=_AGENT_ID)
    }
    actor_id = _text(agent.get("actorId"), "agent.actorId", pattern=_AGENT_ID)
    if actor_id is not None:
        out_agent["actorId"] = actor_id

    limits = _closed(
        body.get("limits"), "limits", ("perTransactionMax", "totalMax", "currency", "maxCount")
    )
    per_transaction_max = _minor(limits.get("perTransactionMax"), "limits.perTransactionMax")
    total_max = _minor(limits.get("totalMax"), "limits.totalMax")
    if int(per_transaction_max) > int(total_max):
        raise ConfigurationError("limits.perTransactionMax cannot exceed limits.totalMax.")
    out_limits: Dict[str, Any] = {
        "perTransactionMax": per_transaction_max,
        "totalMax": total_max,
        "currency": _currency(limits.get("currency"), "limits.currency"),
    }
    if "maxCount" in limits:
        count = limits["maxCount"]
        if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= _MAX_COUNT:
            raise ConfigurationError(f"limits.maxCount must be an integer from 1 to {_MAX_COUNT}.")
        out_limits["maxCount"] = count

    out: Dict[str, Any] = {
        "subject": {"type": "account", "id": subject_id},
        "agent": out_agent,
        "limits": out_limits,
    }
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
    return out


def mandate_list_query(filters: Any) -> Dict[str, Any]:
    """Filters of ``agent_mandates.list``: ``limit`` (1-100), ``cursor``, ``status``."""
    query = _closed(
        filters if filters is not None else {},
        "agentMandates.list filters",
        ("limit", "cursor", "status"),
    )
    out: Dict[str, Any] = {}
    if "limit" in query:
        limit = query["limit"]
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= _MAX_PAGE:
            raise ConfigurationError(f"limit must be an integer from 1 to {_MAX_PAGE}.")
        out["limit"] = limit
    cursor = _text(query.get("cursor"), "cursor", maximum=_MAX_CURSOR)
    if cursor is not None:
        out["cursor"] = cursor
    if _given(query.get("status")):
        out["status"] = _one_of(query["status"], "status", IDENTITY_AGENT_MANDATE_STATUSES)
    return out


def revoke_body(options: Any) -> Dict[str, str]:
    """Body of ``agent_mandates.revoke``: ``{reason?}`` (at most 256 characters)."""
    body = _closed(
        options if options is not None else {}, "agentMandates.revoke options", ("reason",)
    )
    reason = _text(body.get("reason"), "reason", maximum=_MAX_REASON)
    return {} if reason is None else {"reason": reason}
