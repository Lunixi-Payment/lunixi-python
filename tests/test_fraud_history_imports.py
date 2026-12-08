"""History import: ``fraud().history_imports``, its local checks and decision warnings."""

from __future__ import annotations

import json

import pytest

from lunixi.errors import ConfigurationError
from lunixi.fraud import (
    FRAUD_DECISION_WARNING_AFFECTS,
    FRAUD_DECISION_WARNING_CODES,
    HISTORY_IMPORT_KINDS,
    HISTORY_IMPORT_LABEL_OUTCOMES,
    HISTORY_IMPORT_LIMITS,
    HISTORY_IMPORT_LIST_TYPES,
    HISTORY_IMPORT_STATUSES,
    HISTORY_IMPORT_TIMESTAMP_PATTERN,
    Channel,
    FraudDecisionWarning,
)

from .support.recording_transport import envelope, json_response

BASE = "/api/v1/fraud/history-imports"
JOB_ID = "0b9e3c1d-2a4f-4e6b-8c7d-5f1a2b3c4d5e"
ACTOR = "ops.jane"


def job_view(**extra) -> dict:
    view = {
        "id": JOB_ID,
        "status": "OPEN",
        "kinds": ["events", "customer_profiles"],
        "label": "2025 backfill",
        "rangeFrom": "2025-11-01T00:00:00Z",
        "cutoverAt": "2026-12-01T00:00:00+03:00",
        "counters": {},
        "lastBatchSeq": 0,
    }
    view.update(extra)
    return view


def batch_result(batch_seq: int, received: int, rejections=()) -> dict:
    return envelope(
        {
            "jobId": JOB_ID,
            "kind": "events",
            "batchSeq": batch_seq,
            "received": received,
            "inserted": received - len(rejections),
            "deduplicated": 0,
            "rejected": len(rejections),
            "rejections": list(rejections),
            "lastBatchSeq": batch_seq,
            "replayed": False,
        }
    )


def import_requests(transport) -> list:
    return [request for request in transport.requests if "/history-imports" in request.path]


class TestJobs:
    def test_create_get_and_actions_use_the_documented_paths_and_actor(self, client_factory):
        transport, client = client_factory(
            json_response(envelope(job_view()), 201),
            json_response(envelope(job_view())),
            *[json_response(envelope(job_view(status="SEALED"))) for _ in range(4)],
        )
        imports = client.fraud().history_imports
        job = imports.create(
            {"rangeFrom": "2025-11-01T00:00:00Z", "kinds": ["events", "customer_profiles"]},
            actor_id=ACTOR,
            idempotency_key="hist-import-2025-backfill",
        )
        assert job["id"] == JOB_ID
        imports.get(JOB_ID)
        imports.seal(JOB_ID, actor_id=ACTOR)
        imports.cancel(JOB_ID, actor_id=ACTOR)
        imports.rollback(JOB_ID, actor_id=ACTOR)
        imports.retry_rebuild(JOB_ID, actor_id=ACTOR)

        sent = import_requests(transport)
        assert [(r.method, r.path) for r in sent] == [
            ("POST", BASE),
            ("GET", f"{BASE}/{JOB_ID}"),
            ("POST", f"{BASE}/{JOB_ID}/seal"),
            ("POST", f"{BASE}/{JOB_ID}/cancel"),
            ("POST", f"{BASE}/{JOB_ID}/rollback"),
            ("POST", f"{BASE}/{JOB_ID}/retry-rebuild"),
        ]
        assert sent[0].header("Idempotency-Key") == "hist-import-2025-backfill"
        assert json.loads(sent[0].body)["kinds"] == ["events", "customer_profiles"]
        assert sent[1].header("X-Actor-Id") is None
        assert all(r.header("X-Actor-Id") == ACTOR for r in sent[:1] + sent[2:])
        assert all(not r.body for r in sent[2:])

    def test_list_and_rejections_read_the_page_envelope(self, client_factory):
        transport, client = client_factory(
            json_response(
                envelope(
                    [job_view()],
                    pageInfo={"hasMore": True, "nextCursor": "c_2", "totalCount": 3},
                )
            ),
            json_response(
                envelope(
                    [{"id": "r1", "kind": "labels", "batchSeq": 1, "code": "event_not_found"}],
                    pageInfo={"hasMore": False, "nextCursor": None},
                )
            ),
        )
        imports = client.fraud().history_imports
        page = imports.list(limit=20, status="OPEN")
        assert page.items[0]["id"] == JOB_ID
        assert (page.has_more, page.next_cursor, page.total_count) == (True, "c_2", 3)
        assert transport.last.path == f"{BASE}?limit=20&status=OPEN"

        rejections = imports.list_rejections(JOB_ID, limit=500, cursor="120")
        assert rejections.items[0]["code"] == "event_not_found"
        assert (rejections.has_more, rejections.next_cursor) == (False, None)
        assert transport.last.path == f"{BASE}/{JOB_ID}/rejections?limit=500&cursor=120"


class TestBatches:
    @pytest.mark.parametrize(
        "method, segment, key, row",
        [
            ("record_events", "events", "events", {"eventId": "e1", "eventType": "payment"}),
            (
                "record_labels",
                "labels",
                "labels",
                {"eventId": "e1", "label": "fraud", "labeledAt": "2026-01-02T10:00:00Z"},
            ),
            (
                "record_list_entries",
                "list-entries",
                "entries",
                {"listType": "block", "dataType": "email", "value": "x@example.com"},
            ),
            (
                "record_customer_profiles",
                "customer-profiles",
                "profiles",
                {
                    "customerId": "C-1",
                    "declaredMonthlyIncome": {"amount": "2500000", "currency": "TRY"},
                    "declaredAt": "2026-01-01T00:00:00+03:00",
                },
            ),
        ],
    )
    def test_batches_send_batch_seq_and_the_kind_body_key(
        self, client_factory, method, segment, key, row
    ):
        transport, client = client_factory(json_response(batch_result(4, 1)))
        result = getattr(client.fraud().history_imports, method)(JOB_ID, 4, [row], actor_id=ACTOR)
        assert result["received"] == 1
        request = transport.last
        assert (request.method, request.path) == ("POST", f"{BASE}/{JOB_ID}/{segment}")
        assert request.header("X-Actor-Id") == ACTOR
        assert json.loads(request.body) == {"batchSeq": 4, key: [row]}

    def test_upload_splits_rows_into_numbered_batches(self, client_factory):
        rejection = {"index": 7, "ref": "e508", "code": "out_of_range"}
        transport, client = client_factory(
            json_response(batch_result(3, 500)),
            json_response(batch_result(4, 500, [rejection])),
            json_response(batch_result(5, 201)),
        )
        rows = [{"eventId": f"e{i}"} for i in range(1201)]
        summary = client.fraud().history_imports.upload(
            JOB_ID, "events", rows, actor_id=ACTOR, start_batch_seq=3
        )
        sent = import_requests(transport)
        assert [json.loads(r.body)["batchSeq"] for r in sent] == [3, 4, 5]
        assert [len(json.loads(r.body)["events"]) for r in sent] == [500, 500, 201]
        assert summary == {
            "batches": 3,
            "lastBatchSeq": 5,
            "received": 1201,
            "inserted": 1200,
            "deduplicated": 0,
            "rejected": 1,
            "rejections": [dict(rejection, batchSeq=4)],
        }

    @pytest.mark.parametrize("actor_id", [None, "", "a:b", "x" * 65])
    def test_writes_require_a_valid_actor_id_before_any_request(self, client_factory, actor_id):
        transport, client = client_factory()
        imports = client.fraud().history_imports
        with pytest.raises(ConfigurationError, match="X-Actor-Id"):
            imports.create({"rangeFrom": "2025-11-01T00:00:00Z"}, actor_id=actor_id)
        with pytest.raises(ConfigurationError, match="X-Actor-Id"):
            imports.record_events(JOB_ID, 1, [{"eventId": "e1"}], actor_id=actor_id)
        with pytest.raises(ConfigurationError, match="X-Actor-Id"):
            imports.seal(JOB_ID, actor_id=actor_id)
        assert import_requests(transport) == []


JOB = {"rangeFrom": "2025-11-01T00:00:00Z"}
PROFILE = {"customerId": "C-1", "declaredAt": "2026-01-01T00:00:00Z"}


def _profile(**money):
    return [dict(PROFILE, **money)]


@pytest.mark.parametrize(
    "call, match",
    [
        (lambda imports: imports.create({}, actor_id=ACTOR), "rangeFrom"),
        (
            lambda imports: imports.create({"rangeFrom": "2025-11-01T00:00:00"}, actor_id=ACTOR),
            "offset",
        ),
        (
            lambda imports: imports.create(dict(JOB, cutoverAt="2026-12-01"), actor_id=ACTOR),
            "cutoverAt",
        ),
        (lambda imports: imports.create(dict(JOB, kinds=[]), actor_id=ACTOR), "kinds"),
        (lambda imports: imports.create(dict(JOB, kinds=["payments"]), actor_id=ACTOR), "kinds"),
        (lambda imports: imports.create(dict(JOB, label="x" * 121), actor_id=ACTOR), "label"),
        (lambda imports: imports.create(dict(JOB, merchantId="m"), actor_id=ACTOR), "merchantId"),
        (lambda imports: imports.get("not-a-uuid"), "UUID"),
        (lambda imports: imports.list(limit=101), "limit"),
        (lambda imports: imports.list(status="open"), "status"),
        (lambda imports: imports.list_rejections(JOB_ID, limit=501), "limit"),
        (lambda imports: imports.list_rejections(JOB_ID, cursor="abc"), "cursor"),
        (
            lambda imports: imports.record_events(JOB_ID, 0, [{"eventId": "e1"}], actor_id=ACTOR),
            "batch_seq",
        ),
        (
            lambda imports: imports.record_events(
                JOB_ID, 2147483648, [{"eventId": "e1"}], actor_id=ACTOR
            ),
            "batch_seq",
        ),
        (lambda imports: imports.record_events(JOB_ID, 1, [], actor_id=ACTOR), "1-500"),
        (lambda imports: imports.record_events(JOB_ID, 1, ["e1"], actor_id=ACTOR), "mapping"),
        (
            lambda imports: imports.record_events(
                JOB_ID, 1, [{"eventId": "e"}] * 501, actor_id=ACTOR
            ),
            "1-500",
        ),
        (
            lambda imports: imports.record_labels(
                JOB_ID, 1, [{"eventId": "e1", "amount": "1"}], actor_id=ACTOR
            ),
            "amount",
        ),
        (
            lambda imports: imports.record_list_entries(
                JOB_ID, 1, [{"value": "x", "merchantId": "m"}], actor_id=ACTOR
            ),
            "merchantId",
        ),
        (
            lambda imports: imports.record_customer_profiles(
                JOB_ID,
                1,
                _profile(declaredMonthlyIncome={"amount": 2500000, "currency": "TRY"}),
                actor_id=ACTOR,
            ),
            "declaredMonthlyIncome",
        ),
        (
            lambda imports: imports.record_customer_profiles(
                JOB_ID,
                1,
                _profile(expectedMonthlyVolume={"amount": "01", "currency": "TRY"}),
                actor_id=ACTOR,
            ),
            "expectedMonthlyVolume",
        ),
        (
            lambda imports: imports.record_customer_profiles(
                JOB_ID,
                1,
                _profile(expectedMonthlyVolume={"amount": "100", "currency": ""}),
                actor_id=ACTOR,
            ),
            "expectedMonthlyVolume",
        ),
        (
            lambda imports: imports.upload(JOB_ID, "payments", [{"eventId": "e1"}], actor_id=ACTOR),
            "kind",
        ),
        (lambda imports: imports.upload(JOB_ID, "events", [], actor_id=ACTOR), "rows"),
        (
            lambda imports: imports.upload(
                JOB_ID, "events", [{"eventId": "e1"}], actor_id=ACTOR, start_batch_seq=0
            ),
            "batch_seq",
        ),
    ],
)
def test_the_contract_is_validated_locally(client_factory, call, match):
    transport, client = client_factory()
    with pytest.raises(ConfigurationError, match=match):
        call(client.fraud().history_imports)
    assert import_requests(transport) == []


def test_evaluate_exposes_decision_warnings(client_factory):
    warning = {"code": "field_missing", "field": "device.ipAddress", "affects": "network_signals"}
    _, client = client_factory(
        json_response(envelope({"decision": "allow", "warnings": [warning, "not-an-object"]})),
        json_response(envelope({"decision": "allow"})),
    )
    decision = client.fraud().evaluate(channel=Channel.STANDALONE_API)
    assert len(decision.warnings) == 1
    first = decision.warnings[0]
    assert isinstance(first, FraudDecisionWarning)
    assert (first.code, first.field, first.affects) == (
        "field_missing",
        "device.ipAddress",
        "network_signals",
    )
    assert client.fraud().evaluate(channel=Channel.STANDALONE_API).warnings == []


def test_values_match_the_gateway_contract():
    assert HISTORY_IMPORT_KINDS == ("events", "labels", "list_entries", "customer_profiles")
    assert HISTORY_IMPORT_STATUSES == (
        "OPEN",
        "SEALED",
        "REBUILDING",
        "DONE",
        "FAILED",
        "CANCELLED",
        "ROLLED_BACK",
    )
    assert HISTORY_IMPORT_LABEL_OUTCOMES == ("fraud", "legit", "loss_non_fraud")
    assert HISTORY_IMPORT_LIST_TYPES == ("block", "trusted")
    assert HISTORY_IMPORT_LIMITS["eventsPerBatch"] == 500
    assert HISTORY_IMPORT_LIMITS["customerProfilesPerBatch"] == 1000
    assert HISTORY_IMPORT_LIMITS["batchSeqMax"] == 2147483647
    assert HISTORY_IMPORT_TIMESTAMP_PATTERN.fullmatch("2026-01-01T00:00:00.123+0300")
    assert not HISTORY_IMPORT_TIMESTAMP_PATTERN.fullmatch("2026-01-01T00:00:00")
    assert FRAUD_DECISION_WARNING_CODES == ("field_missing",)
    assert len(FRAUD_DECISION_WARNING_AFFECTS) == 7
