"""Named lists: ``fraud().named_lists`` and its local checks."""

from __future__ import annotations

import json

import pytest

from lunixi.errors import ConfigurationError
from lunixi.fraud import (
    NAMED_LIST_ITEM_REASONS,
    NAMED_LIST_ITEM_VERDICTS,
    NAMED_LIST_LIMITS,
    NAMED_LIST_PERSONAL_DATA_KINDS,
    NAMED_LIST_REFERENCE_PREFIX,
    NAMED_LIST_VALUE_KINDS,
)

from .support.recording_transport import envelope, json_response

BASE = "/api/v1/fraud/named-lists"
LIST_ID = "6c1f0e2a-8b4d-4f3e-9a7c-1d2e3f4a5b6c"
ACTOR = "ops.jane"


def list_view(**extra) -> dict:
    view = {
        "id": LIST_ID,
        "slug": "vip_customers",
        "reference": "@list:vip_customers",
        "label": "VIP customers",
        "valueKind": "customer_id",
        "scope": "merchant",
        "readOnly": False,
        "status": "ACTIVE",
        "version": 1,
        "itemCount": 0,
    }
    view.update(extra)
    return view


def list_requests(transport) -> list:
    return [request for request in transport.requests if "/named-lists" in request.path]


class TestReads:
    def test_list_reads_the_lists_array_and_sends_include_archived_only_when_true(
        self, client_factory
    ):
        transport, client = client_factory(
            json_response(envelope({"lists": [list_view()]})),
            json_response({"lists": []}),
        )
        lists = client.fraud().named_lists.list()
        assert lists[0]["reference"] == "@list:vip_customers"
        assert transport.last.path == BASE
        assert transport.last.header("X-Actor-Id") is None
        assert client.fraud().named_lists.list(include_archived=True) == []
        assert transport.last.path == f"{BASE}?includeArchived=true"

    def test_list_items_sends_the_page_query_without_actor(self, client_factory):
        page = {"list": list_view(), "items": [], "total": 0, "limit": 100, "offset": 200}
        transport, client = client_factory(json_response(envelope(page)))
        result = client.fraud().named_lists.list_items(
            LIST_ID, limit=100, offset=200, search="a@b.co"
        )
        assert result["offset"] == 200
        request = transport.last
        assert request.method == "GET"
        assert request.path == f"{BASE}/{LIST_ID}/items?limit=100&offset=200&search=a%40b.co"
        assert request.header("X-Actor-Id") is None


class TestWrites:
    def test_writes_use_the_documented_method_path_and_actor(self, client_factory):
        add_result = {
            "dryRun": False,
            "listVersion": 2,
            "itemCount": 2,
            "added": 2,
            "duplicates": 0,
            "invalid": 1,
            "rows": [
                {"index": 0, "verdict": "new", "value": "C-10045"},
                {"index": 1, "verdict": "invalid", "reason": "invalid_value"},
            ],
        }
        transport, client = client_factory(
            json_response(envelope(list_view()), 201),
            json_response(envelope(list_view(label="VIP"))),
            json_response(envelope(list_view(status="ARCHIVED"))),
            json_response(envelope(add_result), 201),
            json_response(
                envelope(
                    {"removed": 1, "notFound": 0, "invalid": 0, "listVersion": 3, "itemCount": 1}
                )
            ),
        )
        lists = client.fraud().named_lists
        created = lists.create(
            {"slug": "vip_customers", "label": "VIP customers", "valueKind": "customer_id"},
            actor_id=ACTOR,
        )
        assert created["id"] == LIST_ID
        lists.update(LIST_ID, {"label": "VIP"}, actor_id=ACTOR)
        assert lists.archive(LIST_ID, actor_id=ACTOR)["status"] == "ARCHIVED"
        added = lists.add_items(
            LIST_ID,
            [{"value": "C-10045", "note": "Corporate account"}, {"value": "??"}],
            actor_id=ACTOR,
        )
        assert added["rows"][1]["reason"] == "invalid_value"
        assert lists.remove_items(LIST_ID, values=["C-10046"], actor_id=ACTOR)["removed"] == 1

        sent = list_requests(transport)
        assert [(r.method, r.path) for r in sent] == [
            ("POST", BASE),
            ("PATCH", f"{BASE}/{LIST_ID}"),
            ("DELETE", f"{BASE}/{LIST_ID}"),
            ("POST", f"{BASE}/{LIST_ID}/items"),
            ("POST", f"{BASE}/{LIST_ID}/items/remove"),
        ]
        assert all(r.header("X-Actor-Id") == ACTOR for r in sent)
        assert json.loads(sent[0].body) == {
            "slug": "vip_customers",
            "label": "VIP customers",
            "valueKind": "customer_id",
        }
        assert json.loads(sent[1].body) == {"label": "VIP"}
        assert not sent[2].body
        assert "dryRun" not in json.loads(sent[3].body)
        assert json.loads(sent[4].body) == {"values": ["C-10046"]}

    def test_add_items_sends_dry_run(self, client_factory):
        transport, client = client_factory(
            json_response(envelope({"dryRun": True, "rows": []}), 201)
        )
        client.fraud().named_lists.add_items(
            LIST_ID, [{"value": "TR"}], actor_id=ACTOR, dry_run=True
        )
        assert json.loads(transport.last.body)["dryRun"] is True

    @pytest.mark.parametrize("actor_id", [None, "", "a:b", "x" * 65])
    def test_writes_require_a_valid_actor_id_before_any_request(self, client_factory, actor_id):
        transport, client = client_factory()
        lists = client.fraud().named_lists
        with pytest.raises(ConfigurationError, match="X-Actor-Id"):
            lists.create({"slug": "ab", "label": "A", "valueKind": "text"}, actor_id=actor_id)
        with pytest.raises(ConfigurationError, match="X-Actor-Id"):
            lists.archive(LIST_ID, actor_id=actor_id)
        with pytest.raises(ConfigurationError, match="X-Actor-Id"):
            lists.add_items(LIST_ID, [{"value": "x"}], actor_id=actor_id)
        assert list_requests(transport) == []


NAMED_LIST = {"slug": "vip_customers", "label": "VIP", "valueKind": "customer_id"}


@pytest.mark.parametrize(
    "call, match",
    [
        (lambda lists: lists.create(dict(NAMED_LIST, slug="VIP"), actor_id=ACTOR), "slug"),
        (lambda lists: lists.create(dict(NAMED_LIST, slug="1ab"), actor_id=ACTOR), "slug"),
        (
            lambda lists: lists.create(dict(NAMED_LIST, valueKind="iban"), actor_id=ACTOR),
            "valueKind",
        ),
        (lambda lists: lists.create(dict(NAMED_LIST, label="x" * 121), actor_id=ACTOR), "label"),
        (
            lambda lists: lists.create(dict(NAMED_LIST, merchantId="m"), actor_id=ACTOR),
            "merchantId",
        ),
        (lambda lists: lists.update(LIST_ID, {}, actor_id=ACTOR), "label"),
        (lambda lists: lists.update(LIST_ID, {"valueKind": "ip"}, actor_id=ACTOR), "valueKind"),
        (lambda lists: lists.update("not-a-uuid", {"label": "A"}, actor_id=ACTOR), "UUID"),
        (lambda lists: lists.add_items(LIST_ID, [], actor_id=ACTOR), "1 to 5000"),
        (
            lambda lists: lists.add_items(
                LIST_ID, [{"value": str(i)} for i in range(5001)], actor_id=ACTOR
            ),
            "1 to 5000",
        ),
        (
            lambda lists: lists.add_items(
                LIST_ID, [{"value": "x", "note": "n" * 201}], actor_id=ACTOR
            ),
            "note",
        ),
        (
            lambda lists: lists.add_items(
                LIST_ID, [{"value": "x", "expiresAt": "soon"}], actor_id=ACTOR
            ),
            "expiresAt",
        ),
        (
            lambda lists: lists.add_items(
                LIST_ID, [{"value": "x", "merchantId": "m"}], actor_id=ACTOR
            ),
            "merchantId",
        ),
        (lambda lists: lists.remove_items(LIST_ID, actor_id=ACTOR), "1 to 5000"),
        (lambda lists: lists.remove_items(LIST_ID, item_ids=["x"], actor_id=ACTOR), "UUID"),
        (lambda lists: lists.list_items(LIST_ID, limit=501), "limit"),
        (lambda lists: lists.list_items(LIST_ID, offset=-1), "offset"),
    ],
)
def test_the_contract_is_validated_locally(client_factory, call, match):
    transport, client = client_factory()
    with pytest.raises(ConfigurationError, match=match):
        call(client.fraud().named_lists)
    assert list_requests(transport) == []


def test_values_match_the_gateway_contract():
    assert len(NAMED_LIST_VALUE_KINDS) == 13
    assert NAMED_LIST_PERSONAL_DATA_KINDS == ("email", "phone", "tc_number", "card_fingerprint")
    assert NAMED_LIST_ITEM_VERDICTS == ("new", "duplicate_in_request", "already_listed", "invalid")
    assert NAMED_LIST_ITEM_REASONS == ("invalid_value", "note_too_long", "invalid_expires_at")
    assert NAMED_LIST_LIMITS["listsPerMerchant"] == 200
    assert NAMED_LIST_LIMITS["itemsPerList"] == 100000
    assert NAMED_LIST_LIMITS["itemsPerCall"] == 5000
    assert NAMED_LIST_REFERENCE_PREFIX == "@list:"
