"""``content_digest(body)``: the digest of a request body in ``Content-Digest``
syntax (RFC 9530), one member: ``sha-256=:<base64 of SHA-256 over the body bytes>:``.

Send it as ``agentProof.httpSignature.bodyDigest`` to ``agents.verify``, next to the
request's own ``Content-Digest`` header (``contentDigest``): when the agent's
signature covers the body, the server compares the two and answers ``bodyBound``.
Same result as the Node SDK ``contentDigest()``.

Hash the body exactly as you received it, before any parsing. A ``str`` is hashed as
its UTF-8 bytes (a string that is not valid Unicode is refused); ``bytes``,
``bytearray`` and ``memoryview`` as they are. Anything else raises
:class:`~lunixi.errors.ConfigurationError`. ``algorithm`` is ``sha-256`` (default) or
``sha-512``.
"""

from __future__ import annotations

import base64
import hashlib
from typing import Any

from ..errors import ConfigurationError
from .values import IDENTITY_AGENT_CONTENT_DIGEST_ALGORITHMS

__all__ = ["content_digest"]

_HASHES = {"sha-256": "sha256", "sha-512": "sha512"}


def _body_bytes(body: Any) -> bytes:
    if isinstance(body, str):
        try:
            return body.encode("utf-8")
        except UnicodeEncodeError:
            raise ConfigurationError(
                "contentDigest cannot encode a string that is not valid Unicode."
            ) from None
    if isinstance(body, (bytes, bytearray, memoryview)):
        return bytes(body)
    raise ConfigurationError(
        "contentDigest takes the request body as a string or bytes (bytes, bytearray, memoryview)."
    )


def content_digest(body: Any, algorithm: str = "sha-256") -> str:
    """``"sha-256=:" + base64(SHA-256(body)) + ":"`` (or ``sha-512``)."""
    if algorithm not in IDENTITY_AGENT_CONTENT_DIGEST_ALGORITHMS:
        raise ConfigurationError(
            "contentDigest algorithm must be one of "
            + ", ".join(IDENTITY_AGENT_CONTENT_DIGEST_ALGORITHMS)
            + "."
        )
    digest = hashlib.new(_HASHES[algorithm], _body_bytes(body)).digest()
    return f"{algorithm}=:{base64.b64encode(digest).decode('ascii')}:"
