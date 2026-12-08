"""``warnings`` of a fraud decision (:attr:`~lunixi.fraud.results.FraudDecision.warnings`).

Each warning names a request field that was missing and the check family that
is weaker without it. Warnings are informational: they never change the
decision. New codes and families may be added; ignore unknown ones.
"""

from __future__ import annotations

from typing import Tuple

__all__ = ["FRAUD_DECISION_WARNING_CODES", "FRAUD_DECISION_WARNING_AFFECTS"]

FRAUD_DECISION_WARNING_CODES: Tuple[str, ...] = ("field_missing",)

FRAUD_DECISION_WARNING_AFFECTS: Tuple[str, ...] = (
    "customer_history",
    "amount_rules",
    "outcome_labels",
    "device_signals",
    "network_signals",
    "card_signals",
    "payee_history",
)
