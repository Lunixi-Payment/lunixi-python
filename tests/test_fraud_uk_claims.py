"""UK APP reimbursement claims: ``fraud().uk_claims.open`` and its local checks."""

from __future__ import annotations

import json

import pytest

from lunixi.errors import ConfigurationError
from lunixi.fraud import (
    UK_CLAIM_DEADLINE_KINDS,
    UK_CLAIM_FIELDS,
    UK_CLAIM_PAYER_TYPES,
    UK_CLAIM_PAYMENT_FIELDS,
    UK_CLAIM_REPORTED_BY,
    UK_CLAIM_ROLES,
    UK_CLAIM_SCAM_TYPES,
    UK_CLAIM_SCHEMES,
    FraudEvents,
)

from .support.recording_transport import envelope, json_response

CLAIM_PATH = "/api/v1/fraud/uk-claims"
ACTOR = "analyst.7"


def uk_claim() -> dict:
    return {
        "role": "sending",
        "reportedAt": "2026-11-24T09:15:00Z",
        "externalClaimRef": "RCMS-2026-000123",
        "payerType": "individual",
        "scamType": "impersonation_bank_police",
        "payments": [
            {
                "executedAt": "2026-11-23T16:02:00Z",
                "amountMinor": "250000",
                "scheme": "faster_payments",
                "receivingPspCode": "040004",
            }
        ],
    }


def claim_requests(transport) -> list:
    return [request for request in transport.requests if request.path.endswith("/uk-claims")]


class TestOpen:
    def test_posts_the_claim_with_x_actor_id_and_unwraps_the_envelope(self, client_factory):
        transport, client = client_factory(
            json_response(
                envelope(
                    {
                        "id": "claim_1",
                        "caseId": "case_1",
                        "regime": "UK_APP_FPS",
                        "claimState": "open",
                        "channel": "api",
                        "deadlineAlerts": [],
                    }
                ),
                201,
            )
        )
        claim = client.fraud().uk_claims.open(uk_claim(), actor_id=ACTOR)

        assert claim["id"] == "claim_1"
        assert claim["channel"] == "api"
        request = transport.last
        assert request.method == "POST"
        assert request.path == CLAIM_PATH
        assert request.header("X-Actor-Id") == ACTOR
        assert json.loads(request.body)["payments"][0]["amountMinor"] == "250000"

    def test_the_actor_id_is_trimmed(self, client_factory):
        transport, client = client_factory(json_response(envelope({"id": "claim_1"}), 201))
        client.fraud().uk_claims.open(uk_claim(), actor_id="  analyst.7 ")
        assert transport.last.header("X-Actor-Id") == ACTOR

    @pytest.mark.parametrize("actor_id", [None, "", "a:b", "a b", "x" * 65, 7])
    def test_requires_a_valid_actor_id_before_any_request(self, client_factory, actor_id):
        transport, client = client_factory(json_response(envelope({}), 201))
        with pytest.raises(ConfigurationError, match="X-Actor-Id"):
            client.fraud().uk_claims.open(uk_claim(), actor_id=actor_id)
        assert claim_requests(transport) == []

    def test_actor_id_is_keyword_only_and_required(self, client_factory):
        _, client = client_factory()
        with pytest.raises(TypeError):
            client.fraud().uk_claims.open(uk_claim())  # type: ignore[call-arg]

    def test_x_actor_id_is_not_sent_on_other_fraud_calls(self, client_factory):
        transport, client = client_factory(json_response(envelope([], pageInfo={})))
        client.fraud().decisions.list()
        request = next(r for r in transport.requests if "/decision-logs" in r.path)
        assert request.header("X-Actor-Id") is None


class TestLocalValidation:
    def _rejects(self, client_factory, claim, match):
        transport, client = client_factory(json_response(envelope({}), 201))
        with pytest.raises(ConfigurationError, match=match):
            client.fraud().uk_claims.open(claim, actor_id=ACTOR)
        assert claim_requests(transport) == []

    @pytest.mark.parametrize("field", ["merchantId", "tenantId", "amount"])
    def test_unknown_claim_fields_are_rejected(self, client_factory, field):
        self._rejects(client_factory, dict(uk_claim(), **{field: "other"}), field)

    def test_unknown_payment_fields_are_rejected(self, client_factory):
        claim = uk_claim()
        claim["payments"][0]["currency"] = "GBP"
        self._rejects(client_factory, claim, r"payments\[0\].*currency")

    def test_numeric_payment_amount_is_rejected(self, client_factory):
        claim = uk_claim()
        claim["payments"][0]["amountMinor"] = 250000
        self._rejects(client_factory, claim, "minor-unit")

    @pytest.mark.parametrize("amount", ["0", "01", "2500.00", "-1", "250000\n"])
    def test_non_canonical_payment_amount_is_rejected(self, client_factory, amount):
        claim = uk_claim()
        claim["payments"][0]["amountMinor"] = amount
        self._rejects(client_factory, claim, "minor-unit")

    @pytest.mark.parametrize(
        "field", ["payerTurnoverOrBalanceEurMinor", "payerAnnualIncomeGbpMinor"]
    )
    def test_numeric_payer_amounts_are_rejected(self, client_factory, field):
        self._rejects(client_factory, dict(uk_claim(), **{field: 100}), "minor-unit")

    def test_zero_payer_amounts_are_accepted(self, client_factory):
        transport, client = client_factory(json_response(envelope({"id": "claim_1"}), 201))
        claim = dict(
            uk_claim(),
            payerTurnoverOrBalanceEurMinor="0",
            payerAnnualIncomeGbpMinor="0",
            payerStaffCount=0,
            currency="GBP",
        )
        client.fraud().uk_claims.open(claim, actor_id=ACTOR)
        assert len(claim_requests(transport)) == 1

    @pytest.mark.parametrize("count", [True, -1, 1.5, "10"])
    def test_payer_staff_count_must_be_a_non_negative_integer(self, client_factory, count):
        self._rejects(client_factory, dict(uk_claim(), payerStaffCount=count), "payerStaffCount")

    def test_non_gbp_is_rejected(self, client_factory):
        self._rejects(client_factory, dict(uk_claim(), currency="EUR"), "GBP")

    @pytest.mark.parametrize("payments", [[], None, "x"])
    def test_payments_must_hold_at_least_one_payment(self, client_factory, payments):
        self._rejects(client_factory, dict(uk_claim(), payments=payments), "1 to 200")

    def test_payments_are_capped_at_two_hundred(self, client_factory):
        payment = uk_claim()["payments"][0]
        self._rejects(client_factory, dict(uk_claim(), payments=[payment] * 201), "1 to 200")

    def test_two_hundred_payments_are_accepted(self, client_factory):
        transport, client = client_factory(json_response(envelope({"id": "claim_1"}), 201))
        payment = uk_claim()["payments"][0]
        client.fraud().uk_claims.open(dict(uk_claim(), payments=[payment] * 200), actor_id=ACTOR)
        assert len(json.loads(transport.last.body)["payments"]) == 200

    @pytest.mark.parametrize("field", ["executedAt", "amountMinor"])
    def test_payment_requires_executed_at_and_amount(self, client_factory, field):
        claim = uk_claim()
        del claim["payments"][0][field]
        self._rejects(client_factory, claim, field)

    def test_role_is_required(self, client_factory):
        claim = uk_claim()
        del claim["role"]
        self._rejects(client_factory, claim, "role")

    def test_role_must_be_a_known_value(self, client_factory):
        self._rejects(client_factory, dict(uk_claim(), role="payer"), "role")

    @pytest.mark.parametrize("reported_at", [None, "", "yesterday"])
    def test_reported_at_is_required(self, client_factory, reported_at):
        claim = uk_claim()
        if reported_at is None:
            del claim["reportedAt"]
        else:
            claim["reportedAt"] = reported_at
        self._rejects(client_factory, claim, "reportedAt")

    @pytest.mark.parametrize(
        "field,value",
        [("payerType", "company"), ("scamType", "phishing"), ("reportedBy", "bank")],
    )
    def test_claim_values_outside_their_list_are_rejected(self, client_factory, field, value):
        self._rejects(client_factory, dict(uk_claim(), **{field: value}), field)

    def test_payment_scheme_outside_its_list_is_rejected(self, client_factory):
        claim = uk_claim()
        claim["payments"][0]["scheme"] = "wire"
        self._rejects(client_factory, claim, "scheme")

    def test_linked_claim_ids_are_capped_at_twenty(self, client_factory):
        ids = [f"claim_{index}" for index in range(21)]
        self._rejects(client_factory, dict(uk_claim(), linkedClaimIds=ids), "linkedClaimIds")

    def test_a_claim_must_be_a_mapping(self, client_factory):
        self._rejects(client_factory, [uk_claim()], "mapping")


class TestValues:
    def test_value_lists_match_the_published_contract(self):
        assert UK_CLAIM_FIELDS == (
            "role",
            "reportedAt",
            "externalClaimRef",
            "linkedClaimIds",
            "subMerchantRef",
            "victimRef",
            "payerType",
            "payerStaffCount",
            "payerTurnoverOrBalanceEurMinor",
            "payerAnnualIncomeGbpMinor",
            "reportedBy",
            "scamType",
            "currency",
            "counterpartyPspCode",
            "payments",
        )
        assert UK_CLAIM_PAYMENT_FIELDS == (
            "paymentRef",
            "fraudDecisionLogId",
            "traceId",
            "scheme",
            "executedAt",
            "amountMinor",
            "receivingPspCode",
            "payeeIban",
            "payeeSortCode",
            "payeeAccountNumber",
            "warningRecord",
            "delayRecord",
        )
        assert UK_CLAIM_ROLES == ("sending", "receiving")
        assert UK_CLAIM_PAYER_TYPES == (
            "individual",
            "micro_enterprise",
            "charity",
            "business_other",
        )
        assert UK_CLAIM_REPORTED_BY == ("victim", "agent")
        assert UK_CLAIM_SCAM_TYPES == (
            "impersonation_bank_police",
            "impersonation_other",
            "investment",
            "romance",
            "purchase",
            "advance_fee",
            "invoice_mandate",
            "ceo_fraud",
            "other",
        )
        assert UK_CLAIM_SCHEMES == (
            "faster_payments",
            "chaps",
            "bacs",
            "sepa",
            "swift",
            "on_us",
            "card",
            "other",
        )
        assert UK_CLAIM_DEADLINE_KINDS == ("receiving_notify", "reimburse", "hard_close")

    def test_the_deadline_event_constant(self):
        assert FraudEvents.UK_CLAIM_DEADLINE == "fraud.uk_claim.deadline"
