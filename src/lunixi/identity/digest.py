"""``arguments_digest(value)``: ``"sha256:" + lowercase hex`` of SHA-256 over the
UTF-8 bytes of the canonical JSON of ``value``.

Send it as ``argumentsDigest`` to ``agents.verify`` (with ``reserve=True``) and
again to ``agents.commit_reservation``: the reservation is bound to the exact
tool arguments. Same result as the Node SDK ``argumentsDigest()``.

Canonical JSON is RFC 8785 restricted to integers: object members sorted by key
in UTF-16 code-unit order, no whitespace, strings escaped as in RFC 8785 (only
``"``, ``\\`` and control characters below U+0020; everything else as raw
UTF-8), ``true`` / ``false`` / ``null``, and integers with a magnitude of at
most 9007199254740991 written in plain decimal.

A number is encoded by its value, not its Python type: a ``float`` holding a
whole number within that range is that integer (``1.0`` -> ``1``, ``-0.0`` ->
``0``), as RFC 8785 produces and as the other Lunixi SDKs do.

A mapping is a JSON object (keys must be strings), a list or tuple a JSON
array. A fraction, a number beyond that range, NaN / infinity, a
:class:`~decimal.Decimal` (not a JSON type), a string with a lone surrogate and any other type
raise :class:`~lunixi.errors.ConfigurationError`: pass amounts and decimals as
strings (``"12.50"``, ``"12500"``). ``True`` / ``False`` are booleans, never
the integers 1 / 0.
"""

from __future__ import annotations

import hashlib
import math
from typing import Any, List, Mapping

from ..errors import ConfigurationError

__all__ = ["arguments_digest", "canonical_arguments_json"]

_MAX_SAFE = 9007199254740991
_ADVICE = "pass amounts and decimals as strings."
_SHORT_ESCAPES = {0x08: "\\b", 0x09: "\\t", 0x0A: "\\n", 0x0C: "\\f", 0x0D: "\\r"}
_MAX_DEPTH = 512


def _refuse(what: str) -> ConfigurationError:
    return ConfigurationError(f"argumentsDigest cannot encode {what}; {_ADVICE}")


def _string(value: str) -> str:
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise _refuse("a string that is not valid Unicode") from None
    out: List[str] = ['"']
    for char in value:
        point = ord(char)
        if char == '"':
            out.append('\\"')
        elif char == "\\":
            out.append("\\\\")
        elif point < 0x20:
            out.append(_SHORT_ESCAPES.get(point, f"\\u{point:04x}"))
        else:
            out.append(char)
    out.append('"')
    return "".join(out)


def _utf16_key(key: str) -> bytes:
    # Big-endian UTF-16 bytes compare like UTF-16 code units (RFC 8785 member
    # order), which differs from code-point order for characters above U+FFFF.
    return key.encode("utf-16-be")


def _encode(value: Any, depth: int) -> str:
    if depth > _MAX_DEPTH:
        raise _refuse("a structure nested this deep")
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        if abs(value) > _MAX_SAFE:
            raise _refuse("an integer beyond 9007199254740991")
        return str(int(value))
    if isinstance(value, float):
        if not math.isfinite(value):
            raise _refuse("NaN or an infinite number")
        if not value.is_integer():
            raise _refuse("a non-integer number")
        if abs(value) > _MAX_SAFE:
            raise _refuse("an integer beyond 9007199254740991")
        return str(int(value))
    if isinstance(value, str):
        return _string(value)
    if isinstance(value, Mapping):
        members = []
        for key in value:
            if not isinstance(key, str):
                raise _refuse("an object key that is not a string")
            _string(key)
            members.append(key)
        members.sort(key=_utf16_key)
        parts = [f"{_string(key)}:{_encode(value[key], depth + 1)}" for key in members]
        return "{" + ",".join(parts) + "}"
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(_encode(entry, depth + 1) for entry in value) + "]"
    raise _refuse(f"a value of type {type(value).__name__}")


def canonical_arguments_json(value: Any) -> str:
    """The canonical JSON text :func:`arguments_digest` hashes."""
    return _encode(value, 0)


def arguments_digest(value: Any) -> str:
    """``"sha256:<64 lowercase hex>"`` of the canonical JSON of ``value``."""
    canonical = canonical_arguments_json(value)
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()
