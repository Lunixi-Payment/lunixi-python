"""``arguments_digest``: the shared vectors and the Python type traps.

Vectors: ``contracts/vectors/identity-arguments-digest.json`` at the repository
root (two levels above this package). Every SDK must reproduce each
``vectors[].digest`` and refuse each ``rejected[].json``. The checkout of this
package on its own carries no ``contracts/`` folder; the vector tests are
skipped there.
"""

from __future__ import annotations

import decimal
import json
import pathlib

import pytest

from lunixi.errors import ConfigurationError
from lunixi.identity import arguments_digest, canonical_arguments_json

VECTORS = (
    pathlib.Path(__file__).resolve().parents[2]
    / "contracts"
    / "vectors"
    / "identity-arguments-digest.json"
)
SUITE = (
    json.loads(VECTORS.read_text(encoding="utf-8"))
    if VECTORS.is_file()
    else {"vectors": [], "rejected": []}
)
needs_vectors = pytest.mark.skipif(
    not VECTORS.is_file(), reason="contracts/ is not in this checkout"
)


@needs_vectors
def test_the_vector_file_was_read():
    assert len(SUITE["vectors"]) >= 10
    assert len(SUITE["rejected"]) >= 3


@needs_vectors
@pytest.mark.parametrize("vector", SUITE["vectors"], ids=[v["name"] for v in SUITE["vectors"]])
def test_vector(vector):
    assert canonical_arguments_json(vector["value"]) == vector["canonical"]
    assert arguments_digest(vector["value"]) == vector["digest"]


@needs_vectors
@pytest.mark.parametrize("rejected", SUITE["rejected"], ids=[r["name"] for r in SUITE["rejected"]])
def test_rejected(rejected):
    with pytest.raises(ConfigurationError, match="pass amounts and decimals as strings"):
        arguments_digest(json.loads(rejected["json"]))


@needs_vectors
@pytest.mark.parametrize(
    "equivalent", SUITE.get("equivalent", []), ids=[e["name"] for e in SUITE.get("equivalent", [])]
)
def test_equivalent(equivalent):
    value = json.loads(equivalent["json"])
    assert canonical_arguments_json(value) == equivalent["canonical"]
    assert arguments_digest(value) == equivalent["digest"]


def test_whole_valued_floats_are_integers():
    assert canonical_arguments_json({"n": 1.0, "m": -0.0, "k": 1e3}) == '{"k":1000,"m":0,"n":1}'
    assert arguments_digest({"n": 1}) == arguments_digest({"n": 1.0})
    assert canonical_arguments_json(9007199254740991.0) == "9007199254740991"


def test_booleans_are_not_integers_and_tuples_are_arrays():
    assert canonical_arguments_json({"a": True, "b": False, "c": 1}) == '{"a":true,"b":false,"c":1}'
    assert canonical_arguments_json(("x", 2)) == '["x",2]'
    assert arguments_digest({"b": 1, "a": "x"}) == arguments_digest({"a": "x", "b": 1})


def test_keys_sort_by_utf16_code_units_not_code_points():
    # U+FB33 sorts after U+1F600 in UTF-16 (0xFB33 > 0xD83D) but before it by code point.
    assert canonical_arguments_json({"דּ": 1, "\U0001f600": 2}) == '{"\U0001f600":2,"דּ":1}'


@pytest.mark.parametrize(
    "value",
    [
        {"amount": 12.5},
        {"amount": 0.5},
        {"n": 9007199254740992.0},
        {"n": 9007199254740992},
        {"n": -9007199254740992},
        {"n": float("nan")},
        {"n": float("inf")},
        {"n": decimal.Decimal("12.50")},
        {1: "numeric key"},
        {"s": "\ud800"},
        {"b": b"bytes"},
        {"s": {"a", "b"}},
    ],
)
def test_refuses_fractions_large_numbers_and_other_types_naming_no_value(value):
    with pytest.raises(ConfigurationError, match="pass amounts and decimals as strings") as caught:
        arguments_digest(value)
    assert "12.5" not in str(caught.value)
    assert "9007199254740992" not in str(caught.value)
