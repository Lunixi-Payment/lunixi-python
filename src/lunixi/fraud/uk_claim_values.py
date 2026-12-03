"""UK APP reimbursement claim — wire values of ``POST /api/v1/fraud/uk-claims``.

The gateway rejects an unknown body key with a 400. These lists let the SDK
fail locally with the offending key name instead. They are identical to the
lists every other Lunixi SDK publishes.
"""

from __future__ import annotations

from typing import Tuple

__all__ = [
    "UK_CLAIM_FIELDS",
    "UK_CLAIM_PAYMENT_FIELDS",
    "UK_CLAIM_ROLES",
    "UK_CLAIM_PAYER_TYPES",
    "UK_CLAIM_REPORTED_BY",
    "UK_CLAIM_SCAM_TYPES",
    "UK_CLAIM_SCHEMES",
    "UK_CLAIM_DEADLINE_KINDS",
]

#: Every key a claim body may carry.
UK_CLAIM_FIELDS: Tuple[str, ...] = (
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

#: Every key one entry of ``payments`` may carry.
UK_CLAIM_PAYMENT_FIELDS: Tuple[str, ...] = (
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

#: Whether you are the sending or the receiving firm of the claim.
UK_CLAIM_ROLES: Tuple[str, ...] = ("sending", "receiving")

UK_CLAIM_PAYER_TYPES: Tuple[str, ...] = (
    "individual",
    "micro_enterprise",
    "charity",
    "business_other",
)

UK_CLAIM_REPORTED_BY: Tuple[str, ...] = ("victim", "agent")

UK_CLAIM_SCAM_TYPES: Tuple[str, ...] = (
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

UK_CLAIM_SCHEMES: Tuple[str, ...] = (
    "faster_payments",
    "chaps",
    "bacs",
    "sepa",
    "swift",
    "on_us",
    "card",
    "other",
)

#: Deadline kinds carried by the ``fraud.uk_claim.deadline`` webhook event.
UK_CLAIM_DEADLINE_KINDS: Tuple[str, ...] = ("receiving_notify", "reimburse", "hard_close")
