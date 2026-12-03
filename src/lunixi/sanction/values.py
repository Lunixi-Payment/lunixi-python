"""Sanctions screening — the merchant API surface, ``/api/v1/sanction/*``.

:data:`SANCTION_ROUTES` is the single description of every route the client
calls: the HTTP method, the path template, the body fields the gateway
forwards to the sanction service and the query parameters it reads. It is the
same table as the Node SDK's ``SANCTION_ROUTES`` and the shared catalog
(``contracts/products/sanction.json``). The gateway does not validate the body
itself: a field the service does not know is dropped there SILENTLY, so the
client refuses it before sending.

Only routes an API key can reach are listed; they need the
``sanction:view_results`` permission. The screening report PDF (panel session
only), deny-list writes, analyst decisions and list-source syncs are not
merchant API-key routes.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Any, Mapping

from .._routes import freeze_routes

__all__ = [
    "SanctionRiskDomain",
    "SanctionScreenMode",
    "SanctionWalletScreenMode",
    "SanctionSubjectType",
    "SanctionCoverageStatus",
    "SanctionHitType",
    "SanctionEvents",
    "SanctionBatchStatus",
    "SanctionBatchDecision",
    "SanctionBatchRowStatus",
    "SanctionBatchTier",
    "SanctionBatchReportFormat",
    "SanctionBatchMappingField",
    "SanctionBatchReasonCode",
    "SanctionBatchFailureCode",
    "SanctionBatchInvalidReason",
    "SanctionBatchPricingSource",
    "SANCTION_ROUTES",
    "SANCTION_NESTED_FIELDS",
    "SANCTION_VALUE_SETS",
    "is_clear_screening",
]


class SanctionRiskDomain:
    """Risk domains a screening can be narrowed to (``riskDomains``). Omitted: every domain."""

    SANCTIONS = "sanctions"
    PEP = "pep"
    RCA = "rca"
    WANTED = "wanted"
    REGULATORY = "regulatory"
    DEBARMENT = "debarment"
    OWNERSHIP = "ownership"
    VESSEL = "vessel"
    SECURITIES = "securities"
    ALL = (SANCTIONS, PEP, RCA, WANTED, REGULATORY, DEBARMENT, OWNERSHIP, VESSEL, SECURITIES)


class SanctionScreenMode:
    """Name-screening presets. Sent with ``riskDomains``, their intersection is screened."""

    SANCTIONS_ONLY = "sanctions_only"
    SANCTIONS_PEP = "sanctions_pep"
    FULL_RISK = "full_risk"
    ALL = (SANCTIONS_ONLY, SANCTIONS_PEP, FULL_RISK)


class SanctionWalletScreenMode:
    """Wallet-screening depth; the wider modes add exposure and crypto-intelligence hits."""

    WALLET_SANCTIONS = "wallet_sanctions"
    WALLET_RISK = "wallet_risk"
    WALLET_FULL_AML = "wallet_full_aml"
    ALL = (WALLET_SANCTIONS, WALLET_RISK, WALLET_FULL_AML)


class SanctionSubjectType:
    PERSON = "person"
    ORGANIZATION = "organization"
    ALL = (PERSON, ORGANIZATION)


class SanctionCoverageStatus:
    """How much of the requested scope a screening covered.

    ``COMPLETE``: every requested risk domain was screened. ``PARTIAL``: some
    requested domain has no list (``uncoveredRiskDomains``,
    ``uncoveredSources``); no match is clear only for what was screened.
    ``DEGRADED``: the candidate search was limited; run the screening again.
    """

    COMPLETE = "COMPLETE"
    PARTIAL = "PARTIAL"
    DEGRADED = "DEGRADED"
    ALL = (COMPLETE, PARTIAL, DEGRADED)


class SanctionHitType:
    EXACT = "exact"
    PROBABLE = "probable"
    POSSIBLE = "possible"
    ALL = (EXACT, PROBABLE, POSSIBLE)


class SanctionCoverageReason:
    """Why a screening's coverage is not ``COMPLETE`` (``coverageReasons``).

    ``JURISDICTION_LISTS_UNAVAILABLE`` is informational: the country risk lists
    could not be read, so the country was not assessed; the name result and
    ``coverageStatus`` are unchanged.
    """

    NO_APPLICABLE_DOMAIN = "NO_APPLICABLE_DOMAIN"
    DOMAIN_NOT_PUBLISHED = "DOMAIN_NOT_PUBLISHED"
    DATASET_NOT_PUBLISHED = "DATASET_NOT_PUBLISHED"
    JURISDICTION_LISTS_UNAVAILABLE = "JURISDICTION_LISTS_UNAVAILABLE"
    ALL = (
        NO_APPLICABLE_DOMAIN,
        DOMAIN_NOT_PUBLISHED,
        DATASET_NOT_PUBLISHED,
        JURISDICTION_LISTS_UNAVAILABLE,
    )


class SanctionJurisdictionListCode:
    """Country risk lists of name screening (``jurisdictionRisk``).

    The subject's countries (``country``, ``nationality``, ``residenceCountry``,
    ``registrationCountry``) are compared with each list one by one.
    ``FATF_CALL_FOR_ACTION`` (effect ``REVIEW``) turns an allow into a review;
    ``FATF_INCREASED_MONITORING`` and ``EU_HIGH_RISK_THIRD_COUNTRIES`` (EU
    Delegated Regulation 2016/1675) are information only (``INFO``). A country
    never blocks on its own.
    """

    FATF_CALL_FOR_ACTION = "FATF_CALL_FOR_ACTION"
    FATF_INCREASED_MONITORING = "FATF_INCREASED_MONITORING"
    EU_HIGH_RISK_THIRD_COUNTRIES = "EU_HIGH_RISK_THIRD_COUNTRIES"
    ALL = (FATF_CALL_FOR_ACTION, FATF_INCREASED_MONITORING, EU_HIGH_RISK_THIRD_COUNTRIES)


class SanctionJurisdictionRiskEffect:
    """Effect of a country risk match; ``jurisdictionRisk.effect`` is the strongest, ``NONE`` without a match."""

    REVIEW = "REVIEW"
    INFO = "INFO"
    NONE = "NONE"
    ALL = (REVIEW, INFO, NONE)


class SanctionJurisdictionRiskStatus:
    """``ASSESSED``: a country was compared; ``NO_COUNTRY``: none was given; ``UNAVAILABLE``: lists not read."""

    ASSESSED = "ASSESSED"
    NO_COUNTRY = "NO_COUNTRY"
    UNAVAILABLE = "UNAVAILABLE"
    ALL = (ASSESSED, NO_COUNTRY, UNAVAILABLE)


class SanctionWebsiteMatchType:
    """Why a website hit matched: the listed host itself (``EXACT_HOST``, score 100)
    or a subdomain of it (``PARENT_DOMAIN``, score 80)."""

    EXACT_HOST = "EXACT_HOST"
    PARENT_DOMAIN = "PARENT_DOMAIN"
    ALL = (EXACT_HOST, PARENT_DOMAIN)


class SanctionEvents:
    """Sanction webhook event types, verified with :class:`~lunixi.webhook.verifier.WebhookVerifier`."""

    MATCH_DETECTED = "screening.match.detected"
    FALSE_POSITIVE_CLEARED = "screening.false_positive.cleared"
    MONITORING_ALERT_CREATED = "ongoing_monitoring.alert.created"
    MONITORING_CLEAR = "ongoing_monitoring.clear"
    #: A bulk screening job finished (``batchId``, ``status``, ``counts``, ``scopeHash``,
    #: ``resultsSha256``, ``startedAt``, ``finishedAt``, ``expiresAt``).
    BATCH_SCREENING_COMPLETED = "sanction.batch_screening.completed"
    #: A bulk screening job failed: the completed payload plus ``failureCode``.
    BATCH_SCREENING_FAILED = "sanction.batch_screening.failed"
    #: A bulk screening job was erased (``batchId``, ``erasedAt``, ``certificateSha256``).
    BATCH_SCREENING_ERASED = "sanction.batch_screening.erased"
    #: A monitored subject's country was added to the FATF call-for-action list
    #: (``monitoredEntityId``, ``externalCustomerId``, ``subjectName``, ``fields``, ``country``,
    #: ``listCode``, ``listName``, ``listDate``, ``listVersionId``, ``screeningRequestId``,
    #: ``detectedAt``, ``caseId``, ``severity``).
    MONITORING_JURISDICTION_RISK_FOUND = "sanction.monitoring.jurisdiction_risk_found"
    ALL = (
        MATCH_DETECTED,
        FALSE_POSITIVE_CLEARED,
        MONITORING_ALERT_CREATED,
        MONITORING_CLEAR,
        BATCH_SCREENING_COMPLETED,
        BATCH_SCREENING_FAILED,
        BATCH_SCREENING_ERASED,
        MONITORING_JURISDICTION_RISK_FOUND,
    )


class SanctionBatchStatus:
    """Bulk screening job states: ``DRAFT`` → … → ``COMPLETED``, or ``FAILED`` (``failureCode``), ``CANCELLED``, ``ERASED``."""

    DRAFT = "DRAFT"
    UPLOADED = "UPLOADED"
    VALIDATING = "VALIDATING"
    VALIDATED = "VALIDATED"
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    REPORTING = "REPORTING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    ERASED = "ERASED"
    ALL = (
        DRAFT,
        UPLOADED,
        VALIDATING,
        VALIDATED,
        QUEUED,
        RUNNING,
        REPORTING,
        COMPLETED,
        FAILED,
        CANCELLED,
        ERASED,
    )


class SanctionBatchDecision:
    """Decision of a bulk screening row or hit."""

    BLOCK = "block"
    REVIEW = "review"
    ALLOW = "allow"
    ALL = (BLOCK, REVIEW, ALLOW)


class SanctionBatchRowStatus:
    """Row status in the bulk screening results (``status`` filter)."""

    SCREENED = "SCREENED"
    INVALID = "INVALID"
    ERROR = "ERROR"
    ALL = (SCREENED, INVALID, ERROR)


class SanctionBatchTier:
    """Result tier: a hit on one of the job's headline groups, or on any other list in scope."""

    HEADLINE = "HEADLINE"
    OTHER = "OTHER"
    ALL = (HEADLINE, OTHER)


class SanctionBatchReportFormat:
    """Report formats; ``PDF`` takes the language from ``lang``, then ``Accept-Language``, then Turkish."""

    PDF = "pdf"
    PDF_TR = "pdf_tr"
    PDF_EN = "pdf_en"
    XLSX = "xlsx"
    CSV = "csv"
    ALL = (PDF, PDF_TR, PDF_EN, XLSX, CSV)


class SanctionBatchMappingField:
    """Fields a file column can be mapped to; also ``identifier:<type>`` (at most four)."""

    NAME = "name"
    SUBJECT_TYPE = "subjectType"
    DATE_OF_BIRTH = "dateOfBirth"
    COUNTRY = "country"
    TCKN = "tckn"
    VKN = "vkn"
    PASSPORT = "passport"
    CUSTOMER_REFERENCE = "customerReference"
    #: Country risk only (ISO code or country name, resolved to the ISO code).
    NATIONALITY = "nationality"
    RESIDENCE_COUNTRY = "residenceCountry"
    REGISTRATION_COUNTRY = "registrationCountry"
    ALL = (
        NAME,
        SUBJECT_TYPE,
        DATE_OF_BIRTH,
        COUNTRY,
        TCKN,
        VKN,
        PASSPORT,
        CUSTOMER_REFERENCE,
        NATIONALITY,
        RESIDENCE_COUNTRY,
        REGISTRATION_COUNTRY,
    )


class SanctionBatchReasonCode:
    """Why a decision was reached for a bulk screening row or hit."""

    BLOCK_IDENTIFIER_MATCH = "BLOCK_IDENTIFIER_MATCH"
    BLOCK_EXACT_NAME_DOB = "BLOCK_EXACT_NAME_DOB"
    REVIEW_EXACT_NAME_UNCONFIRMED = "REVIEW_EXACT_NAME_UNCONFIRMED"
    REVIEW_SIMILARITY = "REVIEW_SIMILARITY"
    #: The subject's country is on the FATF call-for-action list.
    REVIEW_HIGH_RISK_JURISDICTION = "REVIEW_HIGH_RISK_JURISDICTION"
    ALLOW_BELOW_THRESHOLD = "ALLOW_BELOW_THRESHOLD"
    ALL = (
        BLOCK_IDENTIFIER_MATCH,
        BLOCK_EXACT_NAME_DOB,
        REVIEW_EXACT_NAME_UNCONFIRMED,
        REVIEW_SIMILARITY,
        REVIEW_HIGH_RISK_JURISDICTION,
        ALLOW_BELOW_THRESHOLD,
    )


class SanctionBatchFailureCode:
    """Why a bulk screening job ended ``FAILED`` (``failureCode``)."""

    INPUT_UNREADABLE = "INPUT_UNREADABLE"
    INPUT_LIMIT_EXCEEDED = "INPUT_LIMIT_EXCEEDED"
    NO_VALID_ROWS = "NO_VALID_ROWS"
    LIST_STALE = "LIST_STALE"
    PIN_LOST = "PIN_LOST"
    COVERAGE_PARTIAL = "COVERAGE_PARTIAL"
    COVERAGE_DEGRADED_RATE = "COVERAGE_DEGRADED_RATE"
    ERROR_RATE_EXCEEDED = "ERROR_RATE_EXCEEDED"
    INVARIANT_BROKEN = "INVARIANT_BROKEN"
    REPORT_LEAK_BLOCKED = "REPORT_LEAK_BLOCKED"
    INTERNAL = "INTERNAL"
    ALL = (
        INPUT_UNREADABLE,
        INPUT_LIMIT_EXCEEDED,
        NO_VALID_ROWS,
        LIST_STALE,
        PIN_LOST,
        COVERAGE_PARTIAL,
        COVERAGE_DEGRADED_RATE,
        ERROR_RATE_EXCEEDED,
        INVARIANT_BROKEN,
        REPORT_LEAK_BLOCKED,
        INTERNAL,
    )


class SanctionBatchInvalidReason:
    """Why a bulk screening row was not screened (``invalidReason``)."""

    NAME_EMPTY = "NAME_EMPTY"
    NAME_TOO_LONG = "NAME_TOO_LONG"
    SUBJECT_TYPE_INVALID = "SUBJECT_TYPE_INVALID"
    DOB_INVALID = "DOB_INVALID"
    COUNTRY_INVALID = "COUNTRY_INVALID"
    TCKN_INVALID = "TCKN_INVALID"
    VKN_INVALID = "VKN_INVALID"
    IDENTIFIER_TOO_SHORT = "IDENTIFIER_TOO_SHORT"
    IDENTIFIER_TYPE_INVALID = "IDENTIFIER_TYPE_INVALID"
    TOO_MANY_IDENTIFIERS = "TOO_MANY_IDENTIFIERS"
    CUSTOMER_REFERENCE_TOO_LONG = "CUSTOMER_REFERENCE_TOO_LONG"
    ROW_UNREADABLE = "ROW_UNREADABLE"
    ALL = (
        NAME_EMPTY,
        NAME_TOO_LONG,
        SUBJECT_TYPE_INVALID,
        DOB_INVALID,
        COUNTRY_INVALID,
        TCKN_INVALID,
        VKN_INVALID,
        IDENTIFIER_TOO_SHORT,
        IDENTIFIER_TYPE_INVALID,
        TOO_MANY_IDENTIFIERS,
        CUSTOMER_REFERENCE_TOO_LONG,
        ROW_UNREADABLE,
    )


class SanctionBatchPricingSource:
    """How a bulk screening estimate was priced."""

    PLAN_UNIT_FEE = "PLAN_UNIT_FEE"
    UNPRICED = "UNPRICED"
    UNLIMITED = "UNLIMITED"
    NO_ACCESS = "NO_ACCESS"
    ALL = (PLAN_UNIT_FEE, UNPRICED, UNLIMITED, NO_ACCESS)


_PAGE_QUERY = ["limit", "cursor"]

#: Every route the sanction client calls (Node ``SANCTION_ROUTES``). ``screening``:
#: the answer must be ``status: "success"`` to be read; ``anyOf``: at least one
#: of these body fields must be present (a list: non-empty).
SANCTION_ROUTES = freeze_routes(
    {
        # Screening
        "screenName": {
            "method": "POST",
            "path": "/api/v1/sanction/screening/name",
            "screening": True,
            "required": ["name"],
            "optional": [
                "subjectType",
                "country",
                "dateOfBirth",
                "identifiers",
                "riskDomains",
                "mode",
                "threshold",
                "customerReference",
                "nationality",
                "residenceCountry",
                "registrationCountry",
            ],
        },
        "screenWallet": {
            "method": "POST",
            "path": "/api/v1/sanction/screening/wallet",
            "screening": True,
            "required": ["walletAddress"],
            "optional": ["chain", "mode", "customerReference"],
        },
        "screenWebsite": {
            "method": "POST",
            "path": "/api/v1/sanction/screening/website",
            "screening": True,
            "required": ["website"],
            "optional": ["customerReference"],
        },
        "screenAccount": {
            "method": "POST",
            "path": "/api/v1/sanction/screening/account",
            "screening": True,
            "required": ["accountValue", "accountScheme"],
            "optional": ["providerCode", "productChannel", "customerReference"],
        },
        "screenTransaction": {
            "method": "POST",
            "path": "/api/v1/sanction/screening/transaction",
            "screening": True,
            "required": [],
            "optional": [
                "transactionType",
                "direction",
                "amount",
                "currency",
                "channel",
                "occurredAt",
                "parties",
                "accounts",
                "metadataJson",
            ],
            # Neither: the sanction service holds the transaction as not screenable.
            "anyOf": ["parties", "accounts"],
        },
        "screenPublicProcurementBan": {
            "method": "POST",
            "path": "/api/v1/sanction/intelligence/public-procurement-ban",
            "screening": True,
            "required": [],
            "optional": [
                "entityName",
                "tckn",
                "vkn",
                "entityType",
                "onlyActive",
                "limit",
                "customerReference",
                "productChannel",
            ],
            "anyOf": ["entityName", "tckn", "vkn"],
        },
        "screenAdverseMedia": {
            "method": "POST",
            "path": "/api/v1/sanction/intelligence/adverse-media",
            "screening": True,
            "required": [],
            "optional": [
                "entityName",
                "entityType",
                "tckn",
                "vkn",
                "countryCode",
                "limit",
                "onlyActive",
                "customerReference",
                "productChannel",
            ],
        },
        "evaluateBehavioralAlert": {
            "method": "POST",
            "path": "/api/v1/sanction/intelligence/behavioral-alert",
            "screening": True,
            "required": [],
            "optional": [
                "subjectReference",
                "customerReference",
                "productChannel",
                "velocityScore",
                "unusualPattern",
                "countryRiskLevel",
                "metadataJson",
            ],
        },
        "listScreeningHistory": {
            "method": "GET",
            "path": "/api/v1/sanction/screening/history",
            "screening": False,
            "query": [*_PAGE_QUERY],
        },
        # Ongoing monitoring
        "registerMonitoring": {
            "method": "POST",
            "path": "/api/v1/sanction/monitoring/register",
            "screening": False,
            "required": ["externalCustomerId"],
            "optional": ["subjectType", "profileJson", "frequency", "riskDomainScope"],
        },
        "listMonitoringAlerts": {
            "method": "GET",
            "path": "/api/v1/sanction/monitoring/alerts",
            "screening": False,
            "query": ["status", *_PAGE_QUERY, "includeTotal"],
        },
        "listMonitoredEntities": {
            "method": "GET",
            "path": "/api/v1/sanction/monitoring/entities",
            "screening": False,
            "query": ["activeOnly", *_PAGE_QUERY, "includeTotal"],
        },
        "listMonitoringMatches": {
            "method": "GET",
            "path": "/api/v1/sanction/monitoring/matches",
            "screening": False,
            "query": ["status", *_PAGE_QUERY],
        },
        "getDatasetFreshness": {
            "method": "GET",
            "path": "/api/v1/sanction/monitoring/dataset-freshness",
            "screening": False,
        },
        # Entity intelligence
        "searchEntities": {
            "method": "GET",
            "path": "/api/v1/sanction/intelligence/entity-search",
            "screening": False,
            "query": ["q", "limit"],
        },
        "getEntityProfile": {
            "method": "GET",
            "path": "/api/v1/sanction/intelligence/entity-profiles/:entityId",
            "screening": False,
            "query": ["screeningRequestId"],
        },
        "getEntityGraph": {
            "method": "GET",
            "path": "/api/v1/sanction/intelligence/entity-graph/:entityId",
            "screening": False,
            "query": ["depth"],
        },
        "getIndirectExposure": {
            "method": "GET",
            "path": "/api/v1/sanction/intelligence/indirect-exposure/:entityId",
            "screening": False,
            "query": ["maxDepth", "entityIds"],
        },
        "getOwnershipAggregation": {
            "method": "GET",
            "path": "/api/v1/sanction/intelligence/ownership-aggregation/:entityId",
            "screening": False,
            "query": ["depth", "entityIds"],
        },
        # Your own deny list (read; adding an entry is not an API-key route)
        "listBlacklistEntries": {
            "method": "GET",
            "path": "/api/v1/sanction/blacklist",
            "screening": False,
            "query": [*_PAGE_QUERY],
        },
        # Bulk screening: writes need sanction:batch_screen and X-Actor-Id
        # (actorId), reads sanction:batch_view.
        "listCatalog": {
            "method": "GET",
            "path": "/api/v1/sanction/lists",
            "screening": False,
            "query": ["riskDomain"],
        },
        "createBatch": {
            "method": "POST",
            "path": "/api/v1/sanction/batches",
            "screening": False,
            "actorId": True,
            "idempotencyKey": True,
            "required": ["name"],
            "optional": ["retentionDays", "defaultSubjectType", "listScope", "headlineGroups"],
        },
        "createBatchUploadSession": {
            "method": "POST",
            "path": "/api/v1/sanction/batches/:batchId/upload-session",
            "screening": False,
            "actorId": True,
            "required": ["fileName", "contentType", "bytes", "sha256"],
            "optional": [],
        },
        "completeBatchUpload": {
            "method": "POST",
            "path": "/api/v1/sanction/batches/:batchId/upload-complete",
            "screening": False,
            "actorId": True,
            "required": ["uploadId", "parts"],
            "optional": [],
        },
        "appendBatchRows": {
            "method": "POST",
            "path": "/api/v1/sanction/batches/:batchId/rows",
            "screening": False,
            "actorId": True,
            "required": ["chunkNo", "rows"],
            "optional": [],
        },
        "setBatchColumnMapping": {
            "method": "POST",
            "path": "/api/v1/sanction/batches/:batchId/column-mapping",
            "screening": False,
            "actorId": True,
            "required": ["mapping"],
            "optional": ["defaultSubjectType"],
        },
        "getBatchValidation": {
            "method": "GET",
            "path": "/api/v1/sanction/batches/:batchId/validation",
            "screening": False,
        },
        "getBatchEstimate": {
            "method": "GET",
            "path": "/api/v1/sanction/batches/:batchId/estimate",
            "screening": False,
        },
        "submitBatch": {
            "method": "POST",
            "path": "/api/v1/sanction/batches/:batchId/submit",
            "screening": False,
            "actorId": True,
            "required": ["confirmEstimate", "estimateAmountMinor"],
            "optional": [],
        },
        "cancelBatch": {
            "method": "POST",
            "path": "/api/v1/sanction/batches/:batchId/cancel",
            "screening": False,
            "actorId": True,
            "required": [],
            "optional": ["reason"],
        },
        "listBatches": {
            "method": "GET",
            "path": "/api/v1/sanction/batches",
            "screening": False,
            "query": ["limit", "cursor", "status"],
        },
        "getBatch": {
            "method": "GET",
            "path": "/api/v1/sanction/batches/:batchId",
            "screening": False,
        },
        "listBatchResults": {
            "method": "GET",
            "path": "/api/v1/sanction/batches/:batchId/results",
            "screening": False,
            "query": [
                "limit",
                "cursor",
                "decision",
                "tier",
                "group",
                "listId",
                "basis",
                "customerReference",
                "status",
            ],
        },
        "getBatchResultRow": {
            "method": "GET",
            "path": "/api/v1/sanction/batches/:batchId/results/:rowNo",
            "screening": False,
        },
        "getBatchReportUrl": {
            "method": "GET",
            "path": "/api/v1/sanction/batches/:batchId/reports/:format",
            "screening": False,
            "query": ["lang"],
        },
        "eraseBatch": {
            "method": "DELETE",
            "path": "/api/v1/sanction/batches/:batchId",
            "screening": False,
            "actorId": True,
            "required": [],
            "optional": ["reason"],
        },
        "getBatchErasureCertificate": {
            "method": "GET",
            "path": "/api/v1/sanction/batches/:batchId/erasure-certificate",
            "screening": False,
        },
    }
)

#: Fields of the nested lists, checked element by element (the service drops anything else).
SANCTION_NESTED_FIELDS: Mapping[str, Mapping[str, Any]] = MappingProxyType(
    {
        "screenName.identifiers": MappingProxyType(
            {"required": ("type", "value"), "optional": ()},
        ),
        "screenTransaction.parties": MappingProxyType(
            {
                "required": ("name",),
                "optional": (
                    "role",
                    "subjectType",
                    "countryCode",
                    "customerId",
                    "dateOfBirth",
                    "nationalId",
                ),
            }
        ),
        "screenTransaction.accounts": MappingProxyType(
            {"required": ("accountType", "value"), "optional": ("role", "providerCode", "chain")}
        ),
        "createBatch.headlineGroups": MappingProxyType(
            {"required": ("id", "listIds"), "optional": ("labelTr", "labelEn")}
        ),
        "completeBatchUpload.parts": MappingProxyType(
            {"required": ("partNo", "etag"), "optional": ()}
        ),
        "appendBatchRows.rows": MappingProxyType(
            {
                "required": ("name",),
                "optional": (
                    "subjectType",
                    "dateOfBirth",
                    "country",
                    "identifiers",
                    "customerReference",
                    "nationality",
                    "residenceCountry",
                    "registrationCountry",
                ),
            }
        ),
    }
)

#: Value sets checked before sending; the sanction service refuses anything else with 400.
SANCTION_VALUE_SETS = MappingProxyType(
    {
        "screenName.riskDomains": SanctionRiskDomain.ALL,
        "screenName.mode": SanctionScreenMode.ALL,
        "screenName.subjectType": SanctionSubjectType.ALL,
        "screenWallet.mode": SanctionWalletScreenMode.ALL,
        "registerMonitoring.subjectType": SanctionSubjectType.ALL,
        "registerMonitoring.riskDomainScope": SanctionRiskDomain.ALL,
        "createBatch.defaultSubjectType": SanctionSubjectType.ALL,
        # A row's subject type; the gateway checks it (listed for the catalog).
        "appendBatchRows.rows.subjectType": SanctionSubjectType.ALL,
        "setBatchColumnMapping.defaultSubjectType": SanctionSubjectType.ALL,
    }
)

_BLOCKING_DECISIONS = ("block", "blocked", "reject", "rejected", "review", "hit", "escalate")


def is_clear_screening(result: Any) -> bool:
    """Whether a screening answer can be read as "nothing found".

    True only when the answer has no match or hit of any kind and, when it
    reports coverage, its ``coverageStatus`` is ``COMPLETE``. A ``PARTIAL`` or
    ``DEGRADED`` screening, a replay without coverage (``None``), a wallet held
    by a listed party, a matched procurement ban, a transaction that needs a
    case or a blocking decision is never clear. A failed screening (HTTP 503,
    ``status: "failure"``) never reaches this function: the client raises.

    Account and adverse-media screening do not report coverage; for them the
    hits and flags decide.
    """
    if not isinstance(result, Mapping):
        return False
    for key in ("matches", "hits", "publicationHits"):
        value = result.get(key)
        if isinstance(value, list) and len(value) > 0:
            return False
    for flag in ("isSanctioned", "isBlacklisted", "matched", "caseRequired"):
        if result.get(flag) is True:
            return False
    decision = result.get("decision")
    if isinstance(decision, str) and decision.lower() in _BLOCKING_DECISIONS:
        return False
    if "coverageStatus" in result:
        return result["coverageStatus"] == SanctionCoverageStatus.COMPLETE
    return True
