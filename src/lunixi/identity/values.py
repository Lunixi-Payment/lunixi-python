"""Identity (device and account-linking signals, agent verification and agent
mandates) — ``/api/v1/identity/*``.

:data:`IDENTITY_ROUTES` describes every route the client calls; it is the same
table as the Node SDK's ``IDENTITY_ROUTES`` and the shared catalog
(``contracts/products/identity.json``). The surface is bearer-only; the browser
fingerprint SDK uses the publishable key (``/identity/sdk/init``), which is not
here. The agent routes accept an API key only (a dashboard session gets 403).
"""

from __future__ import annotations

from typing import Any, List, Mapping

from .._routes import freeze_routes

__all__ = [
    "IDENTITY_ANALYZE_FIELDS",
    "IDENTITY_AGENT_VERIFY_FIELDS",
    "IDENTITY_AGENT_VERIFY_CONTEXT_FIELDS",
    "IDENTITY_AGENT_HTTP_SIGNATURE_FIELDS",
    "IDENTITY_AGENT_MANDATE_CREATE_FIELDS",
    "IDENTITY_AGENT_RESERVATION_COMMIT_FIELDS",
    "IDENTITY_AGENT_RESERVATION_CONFIRM_FIELDS",
    "IDENTITY_AGENT_RESERVATION_RELEASE_FIELDS",
    "IDENTITY_AGENT_CONFIRMATION_FIELDS",
    "IDENTITY_AGENT_CONFIRMATION_KEY_REGISTER_FIELDS",
    "IDENTITY_AGENT_CONFIRMATION_KEY_PUBLIC_KEY_FIELDS",
    "IDENTITY_AGENT_ACTION_CATALOG_VERSION",
    "IDENTITY_AGENT_ACTION_FAMILIES",
    "IDENTITY_AGENT_ACTIONS",
    "IDENTITY_AGENT_ACTION_NATURES",
    "IDENTITY_AGENT_ACTION_LIMIT_FORMS",
    "IDENTITY_AGENT_ACTION_RISKS",
    "IDENTITY_AGENT_SURFACES",
    "IDENTITY_AGENT_PRODUCT_CONTEXTS",
    "IDENTITY_AGENT_CLASSIFICATIONS",
    "IDENTITY_AGENT_MANDATE_EVIDENCE_STATUSES",
    "IDENTITY_AGENT_MANDATE_STATUSES",
    "IDENTITY_AGENT_MANDATE_REASON_CODES",
    "IDENTITY_AGENT_CONSUMPTION_SKIP_REASONS",
    "IDENTITY_AGENT_RESERVATION_OUTCOMES",
    "IDENTITY_AGENT_RESERVATION_STATUSES",
    "IDENTITY_AGENT_CONFIRMATION_ALGORITHMS",
    "IDENTITY_AGENT_CONFIRMATION_KEY_STATUSES",
    "IDENTITY_AGENT_CONFIRMATION_REASON_CODES",
    "IDENTITY_AGENT_RECOMMENDATION_DECISIONS",
    "IDENTITY_AGENT_RECOMMENDATION_REASON_CODES",
    "IDENTITY_AGENT_POLICY_PRESETS",
    "IDENTITY_AGENT_CONTENT_DIGEST_ALGORITHMS",
    "IDENTITY_AGENT_CONTENT_DIGEST_REASON_CODES",
    "IdentityAgentErrorCode",
    "IDENTITY_ROUTES",
    "is_identity_device_shared",
    "identity_link_reasons",
]

_LIVE = "/api/v1/identity/live-sessions"
_AGENTS = "/api/v1/identity/agents"
_MANDATES = "/api/v1/identity/agent-mandates"
_CONFIRMATION_KEYS = "/api/v1/identity/agent-confirmation-keys"

#: Body of ``analyze`` / ``analyze_sync``; the nested objects are forwarded as given.
IDENTITY_ANALYZE_FIELDS = (
    "subjectType",
    "subjectId",
    "productContext",
    "integrationMode",
    "customer",
    "device",
    "session",
    "source",
    "account",
    "metadata",
    "paymentId",
)

#: Body of ``agents.verify``. The idempotency key travels in the body
#: (``idempotencyKey``), not as an ``Idempotency-Key`` header.
IDENTITY_AGENT_VERIFY_FIELDS = (
    "agentProof",
    "surface",
    "idempotencyKey",
    "mandateId",
    "amount",
    "currency",
    "subjectRef",
    "context",
    "consume",
    "reserve",
    "reserveTtlSeconds",
    "action",
    "argumentsDigest",
)

#: ``context`` of ``agents.verify``.
IDENTITY_AGENT_VERIFY_CONTEXT_FIELDS = (
    "toolName",
    "productContext",
    "recipientRef",
    "accountRef",
    "lookbackDays",
    "instrumentRef",
    "institutionRef",
)

#: ``agentProof.httpSignature`` of ``agents.verify``: the agent's signature headers and
#: the request components they cover, forwarded exactly as they reached your server.
#: ``contentDigest`` is the request's ``Content-Digest`` header; ``bodyDigest`` is the
#: digest you computed over the body you received (:func:`~lunixi.identity.content_digest`).
IDENTITY_AGENT_HTTP_SIGNATURE_FIELDS = (
    "signature",
    "signatureInput",
    "signatureAgent",
    "method",
    "authority",
    "path",
    "query",
    "contentDigest",
    "bodyDigest",
)

#: Body of ``agent_mandates.create``. ``agent_mandates.create_confirmation_challenge``
#: takes the same body without ``confirmation``.
IDENTITY_AGENT_MANDATE_CREATE_FIELDS = (
    "subject",
    "agent",
    "limits",
    "scope",
    "validFrom",
    "validUntil",
    "actions",
    "tools",
    "audience",
    "velocity",
    "confirmationAbove",
    "confirmation",
)

#: Body of ``agents.commit_reservation`` (the reservation id is in the path).
IDENTITY_AGENT_RESERVATION_COMMIT_FIELDS = (
    "amount",
    "argumentsDigest",
    "idempotencyKey",
    "confirmation",
)

#: Body of ``agents.confirm_reservation`` (the reservation id is in the path): the user's
#: passkey assertion and the idempotency key.
IDENTITY_AGENT_RESERVATION_CONFIRM_FIELDS = ("confirmation", "idempotencyKey")

#: Body of ``agents.release_reservation`` (the reservation id is in the path).
IDENTITY_AGENT_RESERVATION_RELEASE_FIELDS = ("idempotencyKey",)

#: ``confirmation`` of ``agent_mandates.create`` and ``agents.commit_reservation``: the
#: passkey assertion your page obtained from the user (``navigator.credentials.get``).
#: Every member except ``type`` and ``challengeId`` is base64url.
IDENTITY_AGENT_CONFIRMATION_FIELDS = (
    "type",
    "challengeId",
    "credentialId",
    "clientDataJSON",
    "authenticatorData",
    "signature",
)

#: Body of ``agent_confirmation_keys.register``.
IDENTITY_AGENT_CONFIRMATION_KEY_REGISTER_FIELDS = (
    "subject",
    "credentialId",
    "publicKey",
    "algorithm",
    "rpId",
)

#: ``publicKey`` (JWK) of ``agent_confirmation_keys.register``: public members only.
IDENTITY_AGENT_CONFIRMATION_KEY_PUBLIC_KEY_FIELDS = (
    "kty",
    "crv",
    "x",
    "y",
    "n",
    "e",
    "alg",
    "use",
    "kid",
)

#: Version of the action catalog the constants below describe. A mandate keeps
#: the version it was created with (``actionCatalogVersion``); the evidence of
#: ``agents.verify`` carries the version it was evaluated with.
IDENTITY_AGENT_ACTION_CATALOG_VERSION = 1

#: Product families of the action catalog (the part of an action code before the dot).
IDENTITY_AGENT_ACTION_FAMILIES = (
    "account",
    "transfer",
    "payee",
    "card",
    "payment",
    "wallet",
    "loan",
    "investment",
    "insurance",
    "open_banking",
    "commercial",
    "profile",
    "support",
)

#: Action codes of catalog version 1, ``<family>.<type>``. The list is not
#: closed: ``custom:<name>`` (your own action type) and a well-formed code that
#: is not in the catalog are accepted too; the server then uses the attributes
#: you give in the mandate, or the most cautious ones.
IDENTITY_AGENT_ACTIONS = (
    "account.balance_read",
    "account.transactions_read",
    "account.statement_read",
    "account.details_read",
    "account.open",
    "account.close",
    "transfer.internal",
    "transfer.havale",
    "transfer.eft",
    "transfer.fast",
    "transfer.swift",
    "transfer.easy_address",
    "transfer.bulk",
    "payee.add",
    "payee.remove",
    "payee.standing_order_create",
    "payee.auto_payment_create",
    "payee.scheduled_transfer_create",
    "card.virtual_create",
    "card.status_change",
    "card.limit_change",
    "card.usage_settings_change",
    "card.installment",
    "card.cash_advance",
    "card.debt_payment",
    "payment.card",
    "payment.wallet",
    "payment.qr",
    "payment.bill",
    "payment.tax",
    "payment.institution",
    "payment.lottery",
    "payment.donation",
    "wallet.transfer",
    "wallet.withdraw_iban",
    "wallet.top_up",
    "wallet.points_spend",
    "loan.application",
    "loan.offer_read",
    "loan.drawdown",
    "loan.early_repayment",
    "loan.restructure",
    "loan.overdraft_limit_change",
    "investment.time_deposit_open",
    "investment.time_deposit_break",
    "investment.fund_trade",
    "investment.equity_trade",
    "investment.bond_trade",
    "investment.fx_trade",
    "investment.gold_trade",
    "investment.order_cancel",
    "insurance.quote_read",
    "insurance.policy_purchase",
    "insurance.policy_cancel",
    "insurance.pension_contribution_change",
    "open_banking.account_consent_grant",
    "open_banking.payment_consent_grant",
    "open_banking.consent_revoke",
    "commercial.cheque_book_request",
    "commercial.letter_of_guarantee",
    "commercial.collection",
    "commercial.supplier_payment",
    "commercial.payroll_payment",
    "profile.contact_change",
    "profile.credential_change",
    "profile.limit_setting_change",
    "profile.notification_change",
    "support.ticket_create",
    "support.dispute_create",
    "support.document_request",
)

#: ``attributes.nature`` of a mandate action that is not in the catalog.
IDENTITY_AGENT_ACTION_NATURES = ("money_movement", "commitment", "setting_change", "data_read")

#: ``attributes.limitForms`` of a mandate action that is not in the catalog.
IDENTITY_AGENT_ACTION_LIMIT_FORMS = ("amount", "count", "data_scope", "allow_list")

#: ``attributes.risk`` of a mandate action that is not in the catalog.
IDENTITY_AGENT_ACTION_RISKS = ("low", "medium", "high")

#: Where the agent's request reached you.
IDENTITY_AGENT_SURFACES = ("api", "mcp")

#: ``context.productContext`` of ``agents.verify`` and ``scope.productContexts`` of a mandate.
IDENTITY_AGENT_PRODUCT_CONTEXTS = (
    "live_session",
    "payment_form",
    "hosted_payment_form",
    "kyc",
    "direct_api",
    "manual_review",
    "simulation",
)

#: ``agent.classification``. ``none`` means no agent proof (not "a human");
#: ``verification_failed`` is an answer, not an error.
IDENTITY_AGENT_CLASSIFICATIONS = (
    "none",
    "suspected_agent",
    "declared_unverified",
    "verified_agent",
    "verification_failed",
)

#: ``agent.mandate.status`` in the evidence.
IDENTITY_AGENT_MANDATE_EVIDENCE_STATUSES = (
    "none",
    "valid",
    "exceeded",
    "expired",
    "revoked",
    "mismatch",
    "not_yet_valid",
)

#: Stored status of a mandate (``status`` filter of ``agent_mandates.list``).
IDENTITY_AGENT_MANDATE_STATUSES = ("active", "revoked", "exhausted", "expired")

#: ``agent.mandate.reason`` and ``mandateConsumption.outcome`` (besides ``allowed``).
IDENTITY_AGENT_MANDATE_REASON_CODES = (
    "subject_mismatch",
    "revoked",
    "expired",
    "not_yet_valid",
    "exhausted",
    "agent_mismatch",
    "context_not_allowed",
    "recipient_not_allowed",
    "currency_mismatch",
    "per_transaction_limit",
    "count_limit",
    "total_limit",
    "not_found",
    "action_not_allowed",
    "tool_not_allowed",
    "audience_mismatch",
    "amount_missing",
    "data_scope_not_allowed",
    "instrument_not_allowed",
    "institution_not_allowed",
    "action_per_transaction_limit",
    "action_count_limit",
    "action_total_limit",
    "velocity_amount_limit",
    "velocity_count_limit",
    "confirmation_required",
)

#: ``mandateConsumption.skippedReason``: why the mandate was not debited.
IDENTITY_AGENT_CONSUMPTION_SKIP_REASONS = (
    "consume_not_requested",
    "mandate_not_provided",
    "agent_not_verified",
    "subject_ref_missing",
    "replay_unprotected",
)

#: ``outcome`` of ``agents.commit_reservation`` / ``agents.release_reservation``.
#: ``confirmation_required`` (the hold asks for the user's confirmation and the commit had
#: none) and ``confirmation_invalid`` (not accepted; why in ``confirmationReason``) leave
#: the hold open until it expires. ``confirmed`` answers ``agents.confirm_reservation``: the
#: confirmation was verified and recorded on the hold, which stays open.
IDENTITY_AGENT_RESERVATION_OUTCOMES = (
    "committed",
    "released",
    "reservation_expired",
    "reservation_committed",
    "reservation_released",
    "amount_mismatch",
    "arguments_mismatch",
    "confirmation_required",
    "confirmation_invalid",
    "confirmed",
)

#: ``reservationStatus`` of a reservation (an open reservation past its expiry reads
#: ``expired``). The ``status`` filter of ``agent_mandates.list_reservations`` takes the
#: first four.
IDENTITY_AGENT_RESERVATION_STATUSES = ("reserved", "committed", "released", "expired", "rejected")

#: Signature algorithms of a confirmation key (WebAuthn COSE ES256, RS256, EdDSA).
IDENTITY_AGENT_CONFIRMATION_ALGORITHMS = ("ES256", "RS256", "EdDSA")

#: ``status`` of a confirmation key (and the ``status`` filter of
#: ``agent_confirmation_keys.list``).
IDENTITY_AGENT_CONFIRMATION_KEY_STATUSES = ("active", "revoked")

#: Why a confirmation was not accepted: ``confirmationReason`` of a commit with
#: ``outcome: confirmation_invalid``, and ``details.reason`` of the HTTP 400
#: ``identity.agent_mandate.confirmation_invalid`` of ``agent_mandates.create``.
IDENTITY_AGENT_CONFIRMATION_REASON_CODES = (
    "challenge_not_found",
    "challenge_used",
    "challenge_expired",
    "challenge_purpose_mismatch",
    "challenge_binding_mismatch",
    "key_not_found",
    "key_revoked",
    "client_data_malformed",
    "client_data_type_mismatch",
    "client_data_challenge_mismatch",
    "origin_not_allowed",
    "authenticator_data_malformed",
    "rp_id_hash_mismatch",
    "user_not_present",
    "user_not_verified",
    "signature_invalid",
    "sign_count_regressed",
)

#: ``recommendation.decision`` of ``agents.verify`` (only when you chose an agent policy
#: in the panel).
IDENTITY_AGENT_RECOMMENDATION_DECISIONS = ("allow", "deny", "require_confirmation")

#: ``recommendation.reasonCodes``. With ``mandate_refused`` the mandate's own reason
#: (:data:`IDENTITY_AGENT_MANDATE_REASON_CODES`) follows.
IDENTITY_AGENT_RECOMMENDATION_REASON_CODES = (
    "agent_proof_failed",
    "agent_proof_missing",
    "mandate_not_provided",
    "mandate_refused",
    "confirmation_required",
)

#: The agent policies you choose from in the panel (``agents.get_policy``).
IDENTITY_AGENT_POLICY_PRESETS = ("strict", "balanced", "observe")

#: Digest algorithms of ``Content-Digest`` / ``bodyDigest`` (``content_digest`` uses
#: ``sha-256``).
IDENTITY_AGENT_CONTENT_DIGEST_ALGORITHMS = ("sha-256", "sha-512")

#: ``agent.reasonCodes`` of a signature that covers the request body
#: (``content-digest``) when the body could not be bound to it.
IDENTITY_AGENT_CONTENT_DIGEST_REASON_CODES = (
    "signature_content_digest_missing",
    "signature_content_digest_malformed",
    "signature_content_digest_algorithm_unsupported",
    "signature_body_digest_missing",
    "signature_body_digest_malformed",
    "signature_content_digest_algorithm_mismatch",
    "signature_content_digest_mismatch",
)


class IdentityAgentErrorCode:
    """Error codes of the agent routes (:attr:`~lunixi.errors.ApiError.code`).

    ``MANDATE_NOT_FOUND``, ``RESERVATION_NOT_FOUND``, ``CONFIRMATION_KEY_NOT_FOUND`` and
    ``VERIFICATION_NOT_FOUND`` answer HTTP 404; the
    client raises them as an :class:`~lunixi.errors.ApiError` with
    ``status_code`` 404 and this code (an HTTP 200 envelope with
    ``success: false`` and ``meta.statusCode: 404`` is raised the same way).
    """

    VERIFY_INVALID_INPUT = "identity.agent_verify.invalid_input"
    VERIFY_PROOF_TYPE_UNSUPPORTED = "identity.agent_verify.proof_type_unsupported"
    VERIFY_IDEMPOTENCY_CONFLICT = "identity.agent_verify.idempotency_conflict"
    VERIFY_IN_PROGRESS = "identity.agent_verify.in_progress"
    VERIFY_VERIFICATION_UNAVAILABLE = "identity.agent_verify.verification_unavailable"
    VERIFY_SIGNING_UNAVAILABLE = "identity.agent_verify.signing_unavailable"
    VERIFY_IDEMPOTENCY_UNAVAILABLE = "identity.agent_verify.idempotency_unavailable"
    VERIFY_CONSUMPTION_UNCERTAIN = "identity.agent_verify.consumption_uncertain"
    VERIFY_MERCHANT_DOMAINS_UNAVAILABLE = "identity.agent_verify.merchant_domains_unavailable"
    VERIFY_RESERVATION_UNCERTAIN = "identity.agent_verify.reservation_uncertain"
    VERIFY_POLICY_UNAVAILABLE = "identity.agent_verify.policy_unavailable"
    MANDATE_INVALID_INPUT = "identity.agent_mandate.invalid_input"
    MANDATE_NOT_FOUND = "identity.agent_mandate.not_found"
    MANDATE_IDEMPOTENCY_CONFLICT = "identity.agent_mandate.idempotency_conflict"
    MANDATE_CONFIRMATION_INVALID = "identity.agent_mandate.confirmation_invalid"
    MANDATE_INVALID_CURSOR = "identity.agent_mandate.invalid_cursor"
    MANDATE_INVALID_STATUS_FILTER = "identity.agent_mandate.invalid_status_filter"
    RESERVATION_NOT_FOUND = "identity.agent_mandate.reservation_not_found"
    RESERVATION_NOT_OPEN = "identity.agent_mandate.reservation_not_open"
    CONFIRMATION_KEY_INVALID_INPUT = "identity.agent_confirmation_key.invalid_input"
    CONFIRMATION_KEY_ALREADY_REGISTERED = "identity.agent_confirmation_key.already_registered"
    CONFIRMATION_KEY_RP_ID_NOT_REGISTERED = "identity.agent_confirmation_key.rp_id_not_registered"
    CONFIRMATION_KEY_NOT_FOUND = "identity.agent_confirmation_key.not_found"
    CONFIRMATION_KEY_INVALID_CURSOR = "identity.agent_confirmation_key.invalid_cursor"
    CONFIRMATION_KEY_INVALID_STATUS_FILTER = "identity.agent_confirmation_key.invalid_status_filter"
    VERIFICATION_INVALID_FILTER = "identity.agent_verification.invalid_filter"
    VERIFICATION_INVALID_CURSOR = "identity.agent_verification.invalid_cursor"
    VERIFICATION_NOT_FOUND = "identity.agent_verification.not_found"


def _route(method: str, path: str, **extra: Any) -> Mapping[str, Any]:
    return {"method": method, "path": path, "stepUp": False, "idempotencyKey": "none", **extra}


#: Every route the identity client calls (Node ``IDENTITY_ROUTES``).
IDENTITY_ROUTES = freeze_routes(
    {
        "analyzeSync": _route(
            "POST", f"{_LIVE}/analyze-sync", optional=list(IDENTITY_ANALYZE_FIELDS)
        ),
        "analyze": _route("POST", f"{_LIVE}/analyze", optional=list(IDENTITY_ANALYZE_FIELDS)),
        "accountLinks": _route("GET", f"{_LIVE}/:traceId/account-links"),
        "getSession": _route("GET", f"{_LIVE}/:traceId"),
        "relatedSessions": _route("GET", f"{_LIVE}/:traceId/related-sessions", query=["limit"]),
        "timeline": _route("GET", f"{_LIVE}/:traceId/timeline"),
        "topSources": _route("GET", f"{_LIVE}/top-sources", query=["days", "limit"]),
        "listSessions": _route(
            "GET", _LIVE, query=["fingerprintId", "deviceId", "paymentId", "limit"]
        ),
        "verifyAgent": _route(
            "POST",
            f"{_AGENTS}/verify",
            required=["agentProof", "surface", "idempotencyKey"],
            optional=[
                "mandateId",
                "amount",
                "currency",
                "subjectRef",
                "context",
                "consume",
                "reserve",
                "reserveTtlSeconds",
                "action",
                "argumentsDigest",
            ],
        ),
        "commitAgentReservation": _route(
            "POST",
            f"{_AGENTS}/reservations/:reservationId/commit",
            required=["idempotencyKey"],
            optional=["amount", "argumentsDigest", "confirmation"],
        ),
        "confirmAgentReservation": _route(
            "POST",
            f"{_AGENTS}/reservations/:reservationId/confirm",
            required=["confirmation", "idempotencyKey"],
        ),
        "releaseAgentReservation": _route(
            "POST",
            f"{_AGENTS}/reservations/:reservationId/release",
            required=["idempotencyKey"],
        ),
        "createAgentReservationConfirmationChallenge": _route(
            "POST", f"{_AGENTS}/reservations/:reservationId/confirmation-challenge"
        ),
        "listAgentVerifications": _route(
            "GET",
            f"{_AGENTS}/verifications",
            query=[
                "limit",
                "cursor",
                "classification",
                "mandateId",
                "action",
                "recommendation",
                "createdFrom",
                "createdTo",
            ],
        ),
        "getAgentVerification": _route("GET", f"{_AGENTS}/verifications/:verificationId"),
        "getAgentPolicy": _route("GET", f"{_AGENTS}/policy"),
        "createAgentMandate": _route(
            "POST",
            _MANDATES,
            required=["subject", "agent", "limits", "validUntil"],
            optional=[
                "scope",
                "validFrom",
                "actions",
                "tools",
                "audience",
                "velocity",
                "confirmationAbove",
                "confirmation",
            ],
        ),
        "createAgentMandateConfirmationChallenge": _route(
            "POST",
            f"{_MANDATES}/confirmation-challenges",
            required=["subject", "agent", "limits", "validUntil"],
            optional=[
                "scope",
                "validFrom",
                "actions",
                "tools",
                "audience",
                "velocity",
                "confirmationAbove",
            ],
        ),
        "getAgentMandate": _route("GET", f"{_MANDATES}/:mandateId"),
        "listAgentMandates": _route("GET", _MANDATES, query=["limit", "cursor", "status"]),
        "listAgentMandateReservations": _route(
            "GET", f"{_MANDATES}/:mandateId/reservations", query=["limit", "cursor", "status"]
        ),
        "revokeAgentMandate": _route("POST", f"{_MANDATES}/:mandateId/revoke", optional=["reason"]),
        "registerAgentConfirmationKey": _route(
            "POST",
            _CONFIRMATION_KEYS,
            required=["subject", "credentialId", "publicKey", "algorithm", "rpId"],
        ),
        "listAgentConfirmationKeys": _route(
            "POST",
            f"{_CONFIRMATION_KEYS}/query",
            required=["subject"],
            optional=["status", "limit", "cursor"],
        ),
        "revokeAgentConfirmationKey": _route("POST", f"{_CONFIRMATION_KEYS}/:keyId/revoke"),
    }
)


def is_identity_device_shared(account_links: Any, threshold: int = 2) -> bool:
    """True when the device of an ``account_links()`` answer is shared by at least
    ``threshold`` accounts, counting the current one (``linkedAccounts`` excludes it).

    With the default 2, a second account on the device trips it.
    """
    linked = account_links.get("linkedAccounts") if isinstance(account_links, Mapping) else None
    count = len(linked) if isinstance(linked, list) else 0
    return count + 1 >= max(2, threshold)


def identity_link_reasons(account_links: Any) -> List[str]:
    """The distinct ``linkReasons`` of an ``account_links()`` answer's sessions, in order
    (``same_device_cluster``, ``same_fingerprint`` …)."""
    sessions = account_links.get("sessions") if isinstance(account_links, Mapping) else None
    reasons: List[str] = []
    for session in sessions if isinstance(sessions, list) else []:
        values = session.get("linkReasons") if isinstance(session, Mapping) else None
        for reason in values if isinstance(values, list) else []:
            if str(reason) not in reasons:
                reasons.append(str(reason))
    return reasons
