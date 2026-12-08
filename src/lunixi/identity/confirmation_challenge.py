"""The derived challenge of a reservation confirmation
(``agents.create_reservation_confirmation_challenge``), checked on your side.
Same rules as the Node SDK ``verifyConfirmationChallenge``.

* ``contextDigest`` = lowercase hex of SHA-256 over the UTF-8 canonical JSON of
  ``context`` (keys sorted, no whitespace: the canonical JSON of
  :func:`~lunixi.identity.arguments_digest`; the context holds only strings,
  ``None`` and the integer ``v``)
* ``challenge`` = base64url (no padding) of SHA-256(serverNonce bytes (32) ||
  contextDigest bytes (32))

:func:`verify_confirmation_challenge` recomputes both from the answer's
``serverNonce`` and ``context`` and compares them with its ``contextDigest`` and
``challenge`` in constant time. ``True`` means the challenge your user signs with
the passkey is bound to exactly this context. It does not say the context is the
one you expected: compare ``context`` with your own call as well.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import re
from typing import Any, Mapping

from ..errors import ConfigurationError
from .digest import canonical_arguments_json
from .values import (
    IDENTITY_AGENT_CONFIRMATION_CONTEXT_TYPE,
    IDENTITY_AGENT_CONFIRMATION_CONTEXT_VERSION,
)

__all__ = [
    "confirmation_context_digest",
    "derive_confirmation_challenge",
    "verify_confirmation_challenge",
]

_SERVER_NONCE = re.compile(r"[A-Za-z0-9_-]{43}")
_CONTEXT_DIGEST = re.compile(r"[0-9a-f]{64}")
_CHALLENGE = re.compile(r"[A-Za-z0-9_-]{43}")
_NONCE_BYTES = 32


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _nonce_bytes(server_nonce: Any) -> "bytes | None":
    if not isinstance(server_nonce, str) or not _SERVER_NONCE.fullmatch(server_nonce):
        return None
    try:
        data = base64.urlsafe_b64decode(server_nonce + "=")
    except (binascii.Error, ValueError):
        return None
    if len(data) != _NONCE_BYTES or _b64url(data) != server_nonce:
        return None
    return data


def _verifiable(context: Any) -> bool:
    if not isinstance(context, Mapping) or any(not isinstance(key, str) for key in context):
        return False
    version = context.get("v")
    if context.get("typ") != IDENTITY_AGENT_CONFIRMATION_CONTEXT_TYPE or isinstance(version, bool):
        return False
    if version != IDENTITY_AGENT_CONFIRMATION_CONTEXT_VERSION or not isinstance(version, int):
        return False
    return all(
        key == "v" or value is None or isinstance(value, str) for key, value in context.items()
    )


def _digest(context: Mapping[str, Any]) -> str:
    return hashlib.sha256(canonical_arguments_json(dict(context)).encode("utf-8")).hexdigest()


def _challenge(nonce: bytes, context_digest: str) -> str:
    return _b64url(hashlib.sha256(nonce + bytes.fromhex(context_digest)).digest())


def confirmation_context_digest(context: Mapping[str, Any]) -> str:
    """``contextDigest`` of a confirmation context. Raises :class:`ConfigurationError`
    for a value that is not a mapping or that canonical JSON cannot encode."""
    if not isinstance(context, Mapping):
        raise ConfigurationError(
            "confirmation_context_digest takes the context object of the challenge answer."
        )
    return _digest(context)


def derive_confirmation_challenge(server_nonce: str, context_digest: str) -> str:
    """``challenge`` derived from a server nonce (base64url of 32 bytes) and a context
    digest (64 lowercase hex). Raises :class:`ConfigurationError` for a malformed input
    (the message never contains the value)."""
    nonce = _nonce_bytes(server_nonce)
    if nonce is None:
        raise ConfigurationError("serverNonce must be the base64url of 32 bytes.")
    if not isinstance(context_digest, str) or not _CONTEXT_DIGEST.fullmatch(context_digest):
        raise ConfigurationError("contextDigest must be 64 lowercase hex characters.")
    return _challenge(nonce, context_digest)


def verify_confirmation_challenge(answer: Mapping[str, Any]) -> bool:
    """True when ``challenge`` is derived from ``serverNonce`` and the digest of
    ``context``, and ``contextDigest`` (when present) is that digest. ``answer``: the
    answer of ``create_reservation_confirmation_challenge`` as returned. Malformed
    members, a context whose ``typ`` is not ``agent_confirmation_context`` or whose
    ``v`` is not 1, or an answer without ``serverNonce`` / ``context`` (a challenge that
    is not derived) answer False. Raises :class:`ConfigurationError` only when
    ``answer`` is not a mapping."""
    if not isinstance(answer, Mapping):
        raise ConfigurationError(
            "verify_confirmation_challenge takes the challenge answer "
            "{serverNonce, context, challenge, contextDigest?}."
        )
    nonce = _nonce_bytes(answer.get("serverNonce"))
    context = answer.get("context")
    if nonce is None or not isinstance(context, Mapping) or not _verifiable(context):
        return False
    challenge = answer.get("challenge")
    if not isinstance(challenge, str) or not _CHALLENGE.fullmatch(challenge):
        return False
    given = answer.get("contextDigest")
    if given is not None and (not isinstance(given, str) or not _CONTEXT_DIGEST.fullmatch(given)):
        return False
    try:
        digest = _digest(context)
    except ConfigurationError:
        return False
    digest_matches = given is None or hmac.compare_digest(digest, given)
    challenge_matches = hmac.compare_digest(_challenge(nonce, digest), challenge)
    return digest_matches and challenge_matches
