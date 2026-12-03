"""Sanctions screening — ``/api/v1/sanction/*``, ``client.sanction()``.

Calls carry the access token minted from your API key (no per-request
signature). The key needs the ``SANCTION_SERVICE`` product and the
``sanction:view_results`` permission (403 otherwise).

Screening returns matches, not verdicts: the decision is yours. Read a result
with :func:`~lunixi.sanction.values.is_clear_screening`: an empty match list
is clear only when ``coverageStatus`` is ``COMPLETE``. When the screening
cannot run (no list publication can be pinned) the gateway answers 503 and the
call raises :class:`~lunixi.errors.ServiceUnavailableError`; a 2xx answer
whose ``status`` is not ``"success"`` raises :class:`~lunixi.errors.ApiError`.
It never comes back as an empty result.

Responses are the envelope's ``data``. The envelope's ``requestId`` is the
HTTP request's id; the screening's own id is ``screeningRequestId`` (name
screening). List calls return a :class:`~lunixi.http.envelope.Page`.

Every call is checked against :data:`~lunixi.sanction.values.SANCTION_ROUTES`
before anything is sent: an unknown field, a missing required field, an empty
``anyOf`` group, a nested row with an unknown or missing field, a value
outside its set or an unknown filter raises
:class:`~lunixi.errors.ConfigurationError`.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from typing import Any, Dict, Iterator, List, Mapping, Optional, Union, cast

from .._routes import (
    compact,
    cursor_page,
    data_of,
    fill_path,
    merge_request,
    paginate,
    present,
    wire_fields,
)
from ..api_client import ApiClient
from ..configuration import Configuration
from ..errors import ApiError, ConfigurationError
from ..http.envelope import Page, page_info_of
from ..http.transport import TransportError
from .values import (
    SANCTION_NESTED_FIELDS,
    SANCTION_ROUTES,
    SANCTION_VALUE_SETS,
    SanctionBatchReportFormat,
)

__all__ = ["SanctionClient"]

Request = Optional[Mapping[str, Any]]

#: ``X-Actor-Id``: the person in your organization acting (1–64 characters).
_ACTOR_ID = re.compile(r"^[A-Za-z0-9._@+-]{1,64}$")
_IDEMPOTENCY_KEY = re.compile(r"^[\x21-\x7E]{8,160}$")
#: The optional ``Idempotency-Key`` of a screening (``sanction.idempotency_key.invalid`` otherwise).
_SCREENING_IDEMPOTENCY_KEY = re.compile(r"^[\x21-\x7E]{8,120}$")
_MINOR = re.compile(r"^(0|[1-9][0-9]*)$")
_STORAGE_ERROR_CODE = re.compile(r"<Code>([A-Za-z0-9.]{1,64})</Code>")
_BATCH_FILE_TYPES = {
    ".csv": "text/csv",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


class SanctionClient:
    """Screening, ongoing monitoring, entity intelligence, your deny list and bulk screening."""

    def __init__(self, api: ApiClient, config: Optional[Configuration] = None) -> None:
        self._api = api
        # The transport also carries the bulk screening file part PUTs, outside ApiClient.
        self._config = config if config is not None else getattr(api, "_config", None)

    # ── Screening ────────────────────────────────────────────────────────────

    def screen_name(
        self, request: Request = None, *, idempotency_key: Optional[str] = None, **fields: Any
    ) -> Any:
        """Person or organization: ``name``, optional ``subjectType``, ``country``,
        ``dateOfBirth``, ``identifiers`` (``[{type, value}]``), ``riskDomains``, ``mode``,
        ``threshold``, ``customerReference``, ``nationality``, ``residenceCountry``,
        ``registrationCountry``.

        ``nationality`` and ``residenceCountry`` (a person) and ``registrationCountry``
        (an organization) are ISO 3166-1 alpha-2 codes read only by the country risk
        lists, never by name matching; the answer's ``jurisdictionRisk`` reports them.
        A field that does not apply to the subject type is refused with 400 ``sanction.screen_name.failed``,
        details.issues[].code ``FIELD_NOT_APPLICABLE_FOR_SUBJECT_TYPE``; an invalid code likewise
        (``NATIONALITY_INVALID``, ``RESIDENCE_COUNTRY_INVALID``,
        ``REGISTRATION_COUNTRY_INVALID``). A country on the FATF call-for-action list
        turns an allow into a review (``REVIEW_HIGH_RISK_JURISDICTION``); a country
        never blocks on its own."""
        return self._screen("screenName", request, fields, idempotency_key)

    def screen_wallet(
        self, request: Request = None, *, idempotency_key: Optional[str] = None, **fields: Any
    ) -> Any:
        """Crypto wallet address (exact match against the listed addresses)."""
        return self._screen("screenWallet", request, fields, idempotency_key)

    def screen_website(
        self, request: Request = None, *, idempotency_key: Optional[str] = None, **fields: Any
    ) -> Any:
        """Website or host against the websites of the active list publication:
        ``website`` (a URL or host, at most 2048 characters), optional ``customerReference``.

        The host is compared in canonical form (lower case, punycode, no ``www.``, port
        or path): a hit is the listed host itself (``EXACT_HOST``) or a subdomain of it
        (``PARENT_DOMAIN``). The answer carries ``screeningRequestId``, ``website``,
        ``domain``, ``matched``, ``riskScore``, ``decision`` (``review`` or ``allow``,
        never a block), ``hits`` and the publication evidence.

        ``idempotency_key`` (8–120 printable characters) is sent as the
        ``Idempotency-Key`` header; nothing is sent without it.
        """
        return self._screen("screenWebsite", request, fields, idempotency_key)

    def screen_account(
        self, request: Request = None, *, idempotency_key: Optional[str] = None, **fields: Any
    ) -> Any:
        """Bank account / IBAN against your own deny list and account risk data (no list publication)."""
        return self._screen("screenAccount", request, fields, idempotency_key)

    def screen_transaction(
        self, request: Request = None, *, idempotency_key: Optional[str] = None, **fields: Any
    ) -> Any:
        """Every party and account of a transaction, against one list publication.

        At least one of ``parties`` (``name`` required) and ``accounts``
        (``accountType``, ``value``).
        """
        return self._screen("screenTransaction", request, fields, idempotency_key)

    def screen_public_procurement_ban(
        self, request: Request = None, *, idempotency_key: Optional[str] = None, **fields: Any
    ) -> Any:
        """Public procurement debarment lists, by name and TCKN/VKN (at least one of the three).

        The Turkish public procurement list is not published, so
        ``coverageStatus`` is ``PARTIAL`` and ``uncoveredSources`` names it: no
        match is not a clean result for it.
        """
        return self._screen("screenPublicProcurementBan", request, fields, idempotency_key)

    def screen_adverse_media(self, request: Request = None, **fields: Any) -> Any:
        """Adverse media. Runs only when your adverse-media policy is enabled."""
        return self._screen("screenAdverseMedia", request, fields)

    def evaluate_behavioral_alert(self, request: Request = None, **fields: Any) -> Any:
        """Behavioural risk signal evaluation."""
        return self._screen("evaluateBehavioralAlert", request, fields)

    def list_screening_history(self, **filters: Any) -> Page:
        """Earlier screenings (audit trail), newest first. Filters: ``limit``, ``cursor``."""
        return _to_page(self._invoke("listScreeningHistory", {"query": filters}))

    def iterate_screening_history(self, **filters: Any) -> Iterator[Any]:
        return paginate(lambda page: self.list_screening_history(**page), filters)

    # ── Ongoing monitoring ───────────────────────────────────────────────────

    def register_monitoring(self, request: Request = None, **fields: Any) -> Any:
        """Registers a subject for ongoing monitoring; returns ``{monitoredEntityId}``.

        ``externalCustomerId`` is required. ``profile`` (a mapping: name,
        dateOfBirth, country, identifiers…) is sent as ``profileJson``; pass
        one of the two.
        """
        body = wire_fields(merge_request(request, fields), "registerMonitoring body")
        profile = body.pop("profile", None)
        if profile is not None:
            if body.get("profileJson") is not None:
                raise ConfigurationError(
                    "registerMonitoring takes profile or profileJson, not both."
                )
            body["profileJson"] = json.dumps(profile, separators=(",", ":"), ensure_ascii=False)
        return data_of(self._invoke("registerMonitoring", None, body))

    def list_monitoring_alerts(self, **filters: Any) -> Page:
        """New-match alerts raised by monitoring; ``status`` narrows (e.g. ``open``).

        Filters: ``status``, ``limit``, ``cursor``, ``includeTotal``.
        """
        return _to_page(self._invoke("listMonitoringAlerts", {"query": filters}))

    def iterate_monitoring_alerts(self, **filters: Any) -> Iterator[Any]:
        return paginate(lambda page: self.list_monitoring_alerts(**page), filters)

    def list_monitored_entities(self, **filters: Any) -> Page:
        """Monitored subjects; ``activeOnly`` defaults to ``True`` on the gateway.

        Filters: ``activeOnly``, ``limit``, ``cursor``, ``includeTotal``.
        """
        return _to_page(self._invoke("listMonitoredEntities", {"query": filters}))

    def iterate_monitored_entities(self, **filters: Any) -> Iterator[Any]:
        return paginate(lambda page: self.list_monitored_entities(**page), filters)

    def list_monitoring_matches(self, **filters: Any) -> Page:
        """Matches raised by monitoring. Filters: ``status``, ``limit``, ``cursor``."""
        return _to_page(self._invoke("listMonitoringMatches", {"query": filters}))

    def iterate_monitoring_matches(self, **filters: Any) -> Iterator[Any]:
        return paginate(lambda page: self.list_monitoring_matches(**page), filters)

    def get_dataset_freshness(self) -> Any:
        """Freshness of the source lists: ``{manifest}``; a failed manifest raises."""
        return _screening_data(self._invoke("getDatasetFreshness"))

    # ── Entity intelligence ──────────────────────────────────────────────────

    def search_entities(self, **filters: Any) -> Any:
        """Entity search by name: ``q``, optional ``limit``."""
        return data_of(self._invoke("searchEntities", {"query": filters}))

    def get_entity_profile(
        self, entity_id: str, *, screening_request_id: Optional[str] = None
    ) -> Any:
        """Entity risk profile; ``screening_request_id`` reads it on that screening's publication."""
        params = {
            "entityId": entity_id,
            "query": compact({"screeningRequestId": screening_request_id}),
        }
        return data_of(self._invoke("getEntityProfile", params))

    def get_entity_graph(self, entity_id: str, *, depth: Optional[int] = None) -> Any:
        """Relationship graph, ``depth`` 1–3."""
        params = {"entityId": entity_id, "query": compact({"depth": depth})}
        return data_of(self._invoke("getEntityGraph", params))

    def get_indirect_exposure(
        self,
        entity_id: str,
        *,
        max_depth: Optional[int] = None,
        entity_ids: Optional[Any] = None,
    ) -> Any:
        """Indirect exposure paths; ``entity_ids`` are the records of a merged match."""
        query = compact({"maxDepth": max_depth, "entityIds": _id_list(entity_ids)})
        return data_of(self._invoke("getIndirectExposure", {"entityId": entity_id, "query": query}))

    def get_ownership_aggregation(
        self,
        entity_id: str,
        *,
        depth: Optional[int] = None,
        entity_ids: Optional[Any] = None,
    ) -> Any:
        """Ownership aggregation (50% rule); ``entity_ids`` are the records of a merged match."""
        query = compact({"depth": depth, "entityIds": _id_list(entity_ids)})
        params = {"entityId": entity_id, "query": query}
        return data_of(self._invoke("getOwnershipAggregation", params))

    # ── Deny list ────────────────────────────────────────────────────────────

    def list_blacklist_entries(self, **filters: Any) -> Page:
        """Your own deny-list entries (read only with an API key). Filters: ``limit``, ``cursor``."""
        return _to_page(self._invoke("listBlacklistEntries", {"query": filters}))

    def iterate_blacklist_entries(self, **filters: Any) -> Iterator[Any]:
        return paginate(lambda page: self.list_blacklist_entries(**page), filters)

    # ── Bulk screening ───────────────────────────────────────────────────────
    # Writes need ``sanction:batch_screen`` and ``actor_id``, sent as ``X-Actor-Id``
    # (the person in your organization acting; required with an API key). Reads
    # need ``sanction:batch_view``. Heavy writes may answer 503
    # ``sanction.batch.capacity_busy`` with ``Retry-After``.

    def list_catalog(self, *, risk_domain: Optional[str] = None) -> Any:
        """The lists a bulk screening job can cover: ``{lists}``."""
        return data_of(self._invoke("listCatalog", {"query": compact({"riskDomain": risk_domain})}))

    def create_batch(
        self,
        request: Request = None,
        *,
        actor_id: str,
        idempotency_key: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Opens a job (``DRAFT``): ``name``, ``retentionDays`` (1–90, default 30),
        ``defaultSubjectType``, ``listScope``, ``headlineGroups``. Returns ``{batch}``.

        ``idempotency_key`` (8–160 printable characters) makes a retry return the
        same job; when omitted a random key is sent, so the SDK's own retries cannot
        open a second job.
        """
        key = idempotency_key if idempotency_key is not None else f"sanction-batch-{uuid.uuid4()}"
        params = {"actorId": actor_id, "idempotencyKey": key}
        return data_of(self._invoke("createBatch", params, merge_request(request, fields)))

    def append_batch_rows(self, batch_id: str, *, chunk_no: int, rows: Any, actor_id: str) -> Any:
        """Adds API rows to a ``DRAFT`` job (``chunk_no`` 0–99, at most 5000 rows): ``{accepted, rowCount}``."""
        params = {"batchId": batch_id, "actorId": actor_id}
        return data_of(self._invoke("appendBatchRows", params, {"chunkNo": chunk_no, "rows": rows}))

    def create_batch_upload_session(
        self,
        batch_id: str,
        *,
        file_name: str,
        content_type: str,
        bytes: int,  # noqa: A002 - the wire field
        sha256: str,
        actor_id: str,
    ) -> Any:
        """File upload, step 1: ``{uploadId, partSize, expiresAt, parts}``. See :meth:`upload_batch_file`."""
        body = {
            "fileName": file_name,
            "contentType": content_type,
            "bytes": bytes,
            "sha256": sha256,
        }
        return data_of(
            self._invoke(
                "createBatchUploadSession", {"batchId": batch_id, "actorId": actor_id}, body
            )
        )

    def complete_batch_upload(
        self, batch_id: str, *, upload_id: str, parts: Any, actor_id: str
    ) -> Any:
        """File upload, last step (``parts``: ``[{partNo, etag}]``):
        ``{batch, columns, suggestedMapping, unmappedColumns, warnings}``."""
        body = {"uploadId": upload_id, "parts": parts}
        return data_of(
            self._invoke("completeBatchUpload", {"batchId": batch_id, "actorId": actor_id}, body)
        )

    def upload_batch_file(
        self,
        batch_id: str,
        path: Union[str, "os.PathLike[str]"],
        *,
        actor_id: str,
        file_name: Optional[str] = None,
        content_type: Optional[str] = None,
    ) -> Any:
        """Uploads a ``.csv`` or ``.xlsx`` file in one call and returns what
        :meth:`complete_batch_upload` returns.

        Computes the file's sha256, opens the upload session, PUTs every part to its
        signed URL and completes the upload. The PUTs go straight to the storage host
        with only the body and its ``Content-Length``; the access token is never sent
        there. A failed PUT is not retried and the upload is not completed: call
        ``upload_batch_file`` again (a new session replaces the open one).
        """
        actor = _actor_id(actor_id)
        name = (file_name or os.path.basename(os.fspath(path))).strip()
        extension = os.path.splitext(name)[1].lower()
        if extension not in _BATCH_FILE_TYPES:
            raise ConfigurationError(f"file_name must end in .csv or .xlsx; got {name!r}.")
        try:
            size = os.path.getsize(path)
            digest = hashlib.sha256()
            with open(path, "rb") as handle:
                for chunk in iter(lambda: handle.read(1 << 20), b""):
                    digest.update(chunk)
        except OSError:
            raise ConfigurationError("The batch file cannot be read.") from None
        if size < 1:
            raise ConfigurationError("The batch file is empty.")
        session = self.create_batch_upload_session(
            batch_id,
            file_name=name,
            content_type=content_type or _BATCH_FILE_TYPES[extension],
            bytes=size,
            sha256=digest.hexdigest(),
            actor_id=actor,
        )
        parts = _upload_parts(session, size)
        uploaded = []
        with open(path, "rb") as handle:
            for part in parts:
                data = handle.read(part["bytes"])
                if len(data) != part["bytes"]:
                    raise ConfigurationError(
                        "The batch file became shorter while it was being uploaded."
                    )
                uploaded.append({"partNo": part["partNo"], "etag": self._put_part(part, data)})
        return self.complete_batch_upload(
            batch_id, upload_id=session["uploadId"], parts=uploaded, actor_id=actor
        )

    def set_batch_column_mapping(
        self,
        batch_id: str,
        *,
        mapping: Mapping[str, str],
        actor_id: str,
        default_subject_type: Optional[str] = None,
    ) -> Any:
        """Confirms which file column is which field; returns ``{batch}`` (``VALIDATING``)."""
        if not isinstance(mapping, Mapping):
            raise ConfigurationError("mapping must be a mapping of column header to field.")
        body = compact({"mapping": dict(mapping), "defaultSubjectType": default_subject_type})
        return data_of(
            self._invoke("setBatchColumnMapping", {"batchId": batch_id, "actorId": actor_id}, body)
        )

    def get_batch_validation(self, batch_id: str) -> Any:
        """Validation summary: ``{status, counts, invalidByReason, samples}``."""
        return data_of(self._invoke("getBatchValidation", {"batchId": batch_id}))

    def get_batch_estimate(self, batch_id: str) -> Any:
        """What the job will cost: ``{estimateRows, estimateAmountMinor, unitFeeMinor, currency, pricingSource}``."""
        return data_of(self._invoke("getBatchEstimate", {"batchId": batch_id}))

    def submit_batch(self, batch_id: str, *, estimate_amount_minor: str, actor_id: str) -> Any:
        """Queues the job, confirming the shown estimate (409 ``sanction.batch.estimate_mismatch``
        when it changed): ``{batch}``."""
        if not isinstance(estimate_amount_minor, str) or not _MINOR.match(estimate_amount_minor):
            raise ConfigurationError(
                "estimate_amount_minor must be the estimate's integer string in minor units."
            )
        body = {"confirmEstimate": True, "estimateAmountMinor": estimate_amount_minor}
        return data_of(
            self._invoke("submitBatch", {"batchId": batch_id, "actorId": actor_id}, body)
        )

    def cancel_batch(self, batch_id: str, *, actor_id: str, reason: Optional[str] = None) -> Any:
        """Cancels the job; rows screened before stay billed: ``{batch, note}``."""
        params = {"batchId": batch_id, "actorId": actor_id}
        return data_of(self._invoke("cancelBatch", params, compact({"reason": reason})))

    def list_batches(self, **filters: Any) -> Page:
        """Your jobs, newest first. Filters: ``limit``, ``cursor``, ``status`` (one or a list)."""
        return _to_page(self._invoke("listBatches", {"query": _csv_filters(filters, "status")}))

    def iterate_batches(self, **filters: Any) -> Iterator[Any]:
        return paginate(lambda page: self.list_batches(**page), filters)

    def get_batch(self, batch_id: str) -> Any:
        """One job: ``{batch}``."""
        return data_of(self._invoke("getBatch", {"batchId": batch_id}))

    def list_batch_results(self, batch_id: str, **filters: Any) -> Page:
        """Result rows without hits. Filters: ``limit``, ``cursor``, ``decision``, ``tier``,
        ``group``, ``listId``, ``basis``, ``customerReference``, ``status``."""
        query = _csv_filters(filters, "decision", "status")
        return _to_page(self._invoke("listBatchResults", {"batchId": batch_id, "query": query}))

    def iterate_batch_results(self, batch_id: str, **filters: Any) -> Iterator[Any]:
        return paginate(lambda page: self.list_batch_results(batch_id, **page), filters)

    def get_batch_result_row(self, batch_id: str, row_no: int) -> Any:
        """One result row with its hits: ``{row}``; ``row_no`` starts at 1.

        A row may carry ``jurisdictionRisk``: its countries on the country risk lists,
        each ``{field, country, listCode, listName, effect, listDate}`` (absent on rows
        screened before the rule; ``field`` may be empty on older rows).
        """
        if isinstance(row_no, bool) or not isinstance(row_no, int) or row_no < 1:
            raise ConfigurationError(f"row_no must be a positive integer; got {row_no!r}.")
        return data_of(
            self._invoke("getBatchResultRow", {"batchId": batch_id, "rowNo": str(row_no)})
        )

    def get_batch_report_url(
        self, batch_id: str, format: str, *, lang: Optional[str] = None
    ) -> Any:  # noqa: A002
        """A signed report URL (300 s): ``{url, expiresAt, sha256, bytes, fileName}``."""
        if format not in SanctionBatchReportFormat.ALL:
            raise ConfigurationError(
                f"format must be one of {', '.join(SanctionBatchReportFormat.ALL)}."
            )
        if lang is not None and lang not in ("tr", "en"):
            raise ConfigurationError("lang must be tr or en.")
        params = {"batchId": batch_id, "format": format, "query": compact({"lang": lang})}
        return data_of(self._invoke("getBatchReportUrl", params))

    def erase_batch(self, batch_id: str, *, actor_id: str, reason: Optional[str] = None) -> Any:
        """Erases the job's rows, results and reports now: ``{certificate}``."""
        params = {"batchId": batch_id, "actorId": actor_id}
        return data_of(self._invoke("eraseBatch", params, compact({"reason": reason})))

    def get_batch_erasure_certificate(self, batch_id: str) -> Any:
        """The erasure certificate of an erased job: ``{certificate}``."""
        return data_of(self._invoke("getBatchErasureCertificate", {"batchId": batch_id}))

    def _put_part(self, part: Mapping[str, Any], data: bytes) -> str:
        """The PUT of one part to its signed URL. Deliberately NOT ``ApiClient.request()``:
        the access token must never reach the storage host. Returns the ETag verbatim."""
        if self._config is None:
            raise ConfigurationError("The batch file upload needs the client configuration.")
        headers = {"Content-Length": str(len(data))}
        try:
            response = self._config.transport.send(
                "PUT", part["url"], headers, data, self._config.timeout_seconds
            )
        except TransportError:
            raise ApiError("Batch file upload to storage failed without a response.") from None
        if not response.ok:
            match = _STORAGE_ERROR_CODE.search(response.text())
            code = match.group(1) if match else None
            raise ApiError(
                f"Batch file upload to storage failed (part {part['partNo']}, HTTP "
                f"{response.status_code}{', ' + code if code else ''}).",
                status_code=response.status_code,
                code=code,
            )
        etag = response.header("etag")
        if not etag:
            raise ApiError(f"Storage accepted part {part['partNo']} without an ETag.")
        return etag

    # ── the caller ───────────────────────────────────────────────────────────

    def _screen(
        self,
        route_name: str,
        request: Request,
        fields: Mapping[str, Any],
        idempotency_key: Optional[str] = None,
    ) -> Any:
        params = None if idempotency_key is None else {"screeningKey": idempotency_key}
        return _screening_data(self._invoke(route_name, params, merge_request(request, fields)))

    def _invoke(
        self,
        route_name: str,
        params: Optional[Mapping[str, Any]] = None,
        body: Optional[Mapping[str, Any]] = None,
    ) -> Any:
        """Sends one route of :data:`SANCTION_ROUTES` after checking the call against it."""
        route = SANCTION_ROUTES[route_name]
        params = params or {}
        actor_id = _actor_id(params.get("actorId")) if route.get("actorId") else None
        idempotency_key = (
            _idempotency_key(params.get("idempotencyKey")) if route.get("idempotencyKey") else None
        )
        if idempotency_key is None and params.get("screeningKey") is not None:
            idempotency_key = _screening_idempotency_key(params["screeningKey"])
        path = fill_path(
            route["path"],
            {
                k: v
                for k, v in params.items()
                if k not in ("actorId", "idempotencyKey", "screeningKey")
            },
        )
        query = _pick_query(route_name, route, params["query"]) if "query" in params else {}
        payload = None
        if route["method"] != "GET":
            payload = _check_body(route_name, route, body if body is not None else {})
        return self._api.request(
            route["method"],
            path,
            payload,
            query=query or None,
            idempotency_key=idempotency_key,
            actor_id=actor_id,
        )


def _actor_id(value: Any) -> str:
    actor = value.strip() if isinstance(value, str) else ""
    if not _ACTOR_ID.match(actor):
        raise ConfigurationError(
            "actor_id (X-Actor-Id) is required: the person in your organization acting, "
            "1-64 characters of letters, digits and . _ @ + -"
        )
    return actor


def _screening_idempotency_key(value: Any) -> str:
    """The optional key of a screening (name, wallet, website, account, public procurement
    ban): 8–120 printable ASCII characters without spaces (the gateway answers 400
    ``sanction.idempotency_key.invalid`` otherwise)."""
    key = value.strip() if isinstance(value, str) else ""
    if not _SCREENING_IDEMPOTENCY_KEY.match(key):
        raise ConfigurationError(
            "idempotency_key of a screening must be 8-120 printable ASCII characters without spaces."
        )
    return key


def _idempotency_key(value: Any) -> str:
    key = value.strip() if isinstance(value, str) else ""
    if not _IDEMPOTENCY_KEY.match(key):
        raise ConfigurationError(
            "idempotency_key must be 8-160 printable ASCII characters without spaces."
        )
    return key


def _csv_filters(filters: Mapping[str, Any], *keys: str) -> Dict[str, Any]:
    """One value or a list, sent comma-separated (the gateway splits it)."""
    out = dict(filters)
    for key in keys:
        value = out.get(key)
        if isinstance(value, (list, tuple)):
            joined = ",".join(str(entry).strip() for entry in value if str(entry).strip())
            out[key] = joined or None
    return out


def _upload_parts(session: Any, size: int) -> List[Dict[str, Any]]:
    """The session's parts, used only if they are 1..n with http(s) URLs adding up to the file."""
    parts = session.get("parts") if isinstance(session, Mapping) else None
    checked: List[Dict[str, Any]] = []
    usable = (
        isinstance(session, Mapping)
        and isinstance(session.get("uploadId"), str)
        and bool(session.get("uploadId"))
    )
    usable = usable and isinstance(parts, list) and len(parts) > 0
    if usable:
        for index, part in enumerate(cast(List[Any], parts)):
            ok = (
                isinstance(part, Mapping)
                and part.get("partNo") == index + 1
                and isinstance(part.get("url"), str)
                and part["url"].lower().startswith(("https://", "http://"))
                and isinstance(part.get("bytes"), int)
                and part["bytes"] > 0
            )
            if not ok:
                usable = False
                break
            checked.append({"partNo": part["partNo"], "url": part["url"], "bytes": part["bytes"]})
    if not usable or sum(part["bytes"] for part in checked) != size:
        raise ApiError("The batch upload session did not return usable upload parts.")
    return checked


def _check_body(route_name: str, route: Mapping[str, Any], body: Any) -> Dict[str, Any]:
    plain = _fields(route_name, body, route.get("required", ()), route.get("optional", ()))
    any_of = route.get("anyOf")
    if any_of and not any(present(plain.get(key)) for key in any_of):
        raise ConfigurationError(f"{route_name} requires at least one of {', '.join(any_of)}.")
    for key, value in list(plain.items()):
        nested = SANCTION_NESTED_FIELDS.get(f"{route_name}.{key}")
        if nested is not None:
            plain[key] = _rows(f"{route_name}.{key}", nested, value)
        allowed = SANCTION_VALUE_SETS.get(f"{route_name}.{key}")
        if allowed is not None:
            _check_values(f"{route_name}.{key}", allowed, value)
    return plain


def _fields(label: str, value: Any, required: Any, optional: Any) -> Dict[str, Any]:
    plain = compact(wire_fields(value, label))
    allowed = (*required, *optional)
    unknown = [key for key in plain if key not in allowed]
    if unknown:
        raise ConfigurationError(f"{label} does not accept {', '.join(unknown)}.")
    missing = [key for key in required if not present(plain.get(key))]
    if missing:
        raise ConfigurationError(f"{label} requires {', '.join(missing)}.")
    return plain


def _rows(label: str, spec: Mapping[str, Any], rows: Any) -> List[Dict[str, Any]]:
    if not isinstance(rows, (list, tuple)):
        raise ConfigurationError(f"{label} must be a list.")
    return [
        _fields(f"{label}[{index}]", row, spec["required"], spec["optional"])
        for index, row in enumerate(rows)
    ]


def _check_values(label: str, allowed: Any, value: Any) -> None:
    values = list(value) if isinstance(value, (list, tuple)) else [value]
    outside = [entry for entry in values if entry not in allowed]
    if outside:
        raise ConfigurationError(
            f"{label} must be one of {', '.join(allowed)}; got "
            + ", ".join(repr(entry) for entry in outside)
            + "."
        )


def _pick_query(route_name: str, route: Mapping[str, Any], filters: Any) -> Dict[str, Any]:
    allowed = route.get("query", ())
    given = compact(wire_fields(filters, f"{route_name} filters"))
    unknown = [key for key in given if key not in allowed]
    if unknown:
        raise ConfigurationError(
            f"{route_name} does not accept the filter(s) {', '.join(unknown)}."
        )
    return {key: given[key] for key in allowed if key in given}


def _id_list(entity_ids: Any) -> Optional[str]:
    """Member ids of a merged match, sent comma-separated."""
    if entity_ids is None:
        return None
    values = entity_ids if isinstance(entity_ids, (list, tuple)) else [entity_ids]
    ids = [str(entity_id).strip() for entity_id in values if str(entity_id).strip()]
    return ",".join(ids) if ids else None


def _screening_data(response: Any) -> Any:
    """A 2xx answer that is not ``status: "success"`` is refused rather than read.

    A screening that did not run must never look like an empty result.
    """
    status = response.get("status") if isinstance(response, Mapping) else None
    if isinstance(status, str) and status != "success":
        code = response.get("code")
        status_code = response.get("statusCode")
        request_id = response.get("requestId")
        raise ApiError(
            "The screening did not complete.",
            status_code=status_code if isinstance(status_code, int) else 0,
            code=code if isinstance(code, str) and code != "" else None,
            request_id=request_id if isinstance(request_id, str) else None,
        )
    return data_of(response)


def _to_page(response: Any) -> Page:
    """Sanction lists answer ``{items, nextCursor}`` (history, alerts, entities) or
    ``{items}`` with the envelope's ``pageInfo`` beside ``data`` (matches, deny list)."""
    payload = data_of(response)
    payload = payload if payload is not None else {}
    page_info = page_info_of(response) if isinstance(response, Mapping) else {}
    if isinstance(payload, list):
        items: Any = payload
        data_cursor = None
        data_total = None
    elif isinstance(payload, Mapping):
        items = payload.get("items")
        data_cursor = payload.get("nextCursor")
        data_total = payload.get("totalCount")
    else:
        items, data_cursor, data_total = [], None, None
    cursor = data_cursor if data_cursor is not None else page_info.get("nextCursor")
    total = data_total if data_total is not None else page_info.get("totalCount")
    has_more = page_info.get("hasMore")
    return cursor_page(
        response, items, cursor, has_more if isinstance(has_more, bool) else None, total
    )
