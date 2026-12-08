"""The customer-facing fraud surface.

🔴 THIS SURFACE IS EXACTLY SIX ROUTES. They are the documented machine
surface, and nothing else belongs here:

===========================================  ==================================
``POST /api/v1/fraud/decisions/evaluate``     :meth:`FraudClient.evaluate`
``GET  /api/v1/fraud/decision-logs``          :meth:`FraudDecisionsClient.list`
``GET  /api/v1/fraud/decision-logs/{id}``     :meth:`FraudDecisionsClient.get`
``POST /api/v1/fraud/events/transactions``    :meth:`FraudEventsClient.record`
``POST .../events/transactions/batch``        :meth:`FraudEventsClient.record_batch`
``POST /api/v1/fraud/uk-claims``              :meth:`FraudUkClaimsClient.open`
===========================================  ==================================

The console's own routes are NOT a customer surface. They are not published
here, they carry no stability guarantee, and an integration built on them
breaks without notice.

⚠️ THE ``/api/v1`` PREFIX IS PART OF EVERY PATH. The gateway applies it as a
global prefix and the fraud routes are not excluded from it; a path written
without the prefix returns 404 for the whole surface.
"""

from __future__ import annotations

from typing import Any, Dict, Iterator, List, Mapping, Optional, Sequence

from ..api_client import ApiClient
from ..errors import ConfigurationError
from ..http.envelope import Page, data_of
from ..http.transport import encode_path_segment
from .evaluate_request import to_evaluate_body
from .named_list_request import (
    to_add_items_body,
    to_create_body,
    to_items_query,
    to_list_id,
    to_remove_items_body,
    to_update_body,
)
from .results import EventBatchResult, EventResult, FraudDecision
from .uk_claim_request import to_actor_id, to_uk_claim_body

__all__ = [
    "FraudClient",
    "FraudEventsClient",
    "FraudDecisionsClient",
    "FraudUkClaimsClient",
    "EVENT_BATCH_LIMIT",
]

_BASE = "/api/v1/fraud"

#: Hard upper bound on events per batch call, enforced by the gateway.
#:
#: Checked locally as well, because the gateway rejects the WHOLE batch when it
#: is exceeded: failing before the network keeps a caller from losing 500 good
#: events to one oversized call.
EVENT_BATCH_LIMIT = 500

#: Filters the decision-log list accepts, as Python name → query parameter.
_LOG_FILTERS: Dict[str, str] = {
    "payment_id": "paymentId",
    "decision": "decision",
    "integration_mode": "integrationMode",
    "product_context": "productContext",
    "limit": "limit",
    "cursor": "cursor",
}


class FraudEventsClient:
    """Transaction event ingest — the history that counting rules read.

    🔴 THESE TWO ROUTES ARE SIGNED PER REQUEST, not bearer-only like the
    decision surface. The signature is what binds an event to your account, so
    a body value cannot claim a different one: the merchant is stamped from the
    authenticated key and the body is never read for it.
    """

    def __init__(self, api: ApiClient) -> None:
        self._api = api

    def record(
        self,
        event: Mapping[str, Any],
        *,
        idempotency_key: Optional[str] = None,
    ) -> EventResult:
        """Records one transaction event.

        Required keys: ``eventId``, ``eventType``, ``subjectType``,
        ``occurredAt``. ``eventType`` must be a value the gateway's vocabulary
        knows — an unknown type is a 400 rather than a row that is stored and
        never read.

        Retrying with the same ``eventId`` is safe: the second call is
        deduplicated and reports :attr:`~lunixi.fraud.results.EventResult.deduplicated`.

        Args:
            event: The event body. Event fields are passed through as given;
                the dictionary is open, so it is not re-keyed here.
            idempotency_key: Sent as ``Idempotency-Key``. Supplying one also
                makes this write eligible for automatic retry after a network
                failure — without it a timed-out call is not retried, because
                the SDK cannot tell a lost request from a lost response.
        """
        if not isinstance(event, Mapping) or not event:
            raise ConfigurationError("A fraud event must be a non-empty mapping.")

        response = self._api.request(
            "POST",
            f"{_BASE}/events/transactions",
            dict(event),
            step_up=True,
            idempotency_key=idempotency_key,
        )
        return EventResult(data_of(response))

    def record_batch(
        self,
        events: "List[Mapping[str, Any]]",
        *,
        idempotency_key: Optional[str] = None,
    ) -> EventBatchResult:
        """Records up to :data:`EVENT_BATCH_LIMIT` events in one signed call.

        🔴 The result can be PARTIAL. Check
        :meth:`~lunixi.fraud.results.EventBatchResult.failures` — a 200 does
        not mean every event landed.

        Raises:
            ConfigurationError: when the list is empty, holds a non-mapping, or
                exceeds :data:`EVENT_BATCH_LIMIT`.
        """
        if not isinstance(events, (list, tuple)) or len(events) == 0:
            raise ConfigurationError("A fraud event batch must be a non-empty list of events.")
        if any(not isinstance(event, Mapping) for event in events):
            raise ConfigurationError("Every item in a fraud event batch must be a mapping.")
        if len(events) > EVENT_BATCH_LIMIT:
            raise ConfigurationError(
                f"This batch holds {len(events)} events; the per-request limit is "
                f"{EVENT_BATCH_LIMIT}. Split the feed into chunks."
            )

        response = self._api.request(
            "POST",
            f"{_BASE}/events/transactions/batch",
            [dict(event) for event in events],
            step_up=True,
            idempotency_key=idempotency_key,
        )
        return EventBatchResult(data_of(response))


class FraudDecisionsClient:
    """The stored decision logs — what the engine decided and why."""

    def __init__(self, api: ApiClient) -> None:
        self._api = api

    def list(self, **filters: Any) -> Page:
        """Lists decision logs, newest first.

        Paging is cursor-based: pass the previous page's ``next_cursor`` back
        as ``cursor``. ``limit`` is the page size.

        Keyword Args:
            payment_id: Filter by payment intent.
            decision: Filter by outcome (see
                :class:`~lunixi.fraud.taxonomy.Decision`).
            integration_mode: Filter by integration mode.
            product_context: Filter by product context.
            limit: Page size.
            cursor: Cursor from the previous page.

        Raises:
            ConfigurationError: for an unrecognised filter name.
        """
        unknown = sorted(set(filters) - set(_LOG_FILTERS))
        if unknown:
            raise ConfigurationError(
                "Unknown decision-log filter(s): {}. Accepted filters: {}.".format(
                    ", ".join(unknown), ", ".join(_LOG_FILTERS)
                )
            )

        query = {_LOG_FILTERS[name]: value for name, value in filters.items() if value is not None}
        return Page(self._api.request("GET", f"{_BASE}/decision-logs", None, query=query))

    def get(self, trace_id: str) -> Dict[str, Any]:
        """Returns one decision log by trace id."""
        if not isinstance(trace_id, str) or trace_id.strip() == "":
            raise ConfigurationError("trace_id is required.")
        path = f"{_BASE}/decision-logs/{encode_path_segment(trace_id.strip())}"
        payload = data_of(self._api.request("GET", path))
        return dict(payload) if isinstance(payload, Mapping) else {}

    def latest_for_payment(self, payment_id: str) -> Optional[Dict[str, Any]]:
        """The most recent decision for one payment intent, or ``None``."""
        page = self.list(payment_id=payment_id, limit=1)
        if not page.items:
            return None
        first = page.items[0]
        return dict(first) if isinstance(first, Mapping) else None

    def iterate(self, **filters: Any) -> Iterator[Dict[str, Any]]:
        """Yields every decision log matching the filters, following cursors.

        Stops when the server reports no further page. A ``cursor`` passed in
        is used as the starting point.
        """
        cursor = filters.pop("cursor", None)
        while True:
            page = self.list(cursor=cursor, **filters)
            for item in page.items:
                yield item
            if not page.has_more or not page.next_cursor:
                return
            cursor = page.next_cursor


class FraudUkClaimsClient:
    """UK APP reimbursement claims.

    Opening a claim is the only claim action available with an API key; the
    assessment, approval, milestones and clock stops are done in the panel.
    """

    def __init__(self, api: ApiClient) -> None:
        self._api = api

    def open(self, claim: Mapping[str, Any], *, actor_id: str) -> Dict[str, Any]:
        """Records a UK APP reimbursement claim and returns the claim view.

        The view carries ``id``, ``caseId``, ``regime``, ``claimState``,
        ``amounts``, ``deadlines``, ``deadlineAlerts`` and ``channel: "api"``.
        Sending the same ``externalClaimRef`` again returns the existing claim.

        Args:
            claim: The claim body, with the API's camelCase keys. ``role``,
                ``reportedAt`` and 1-200 ``payments`` (each with
                ``executedAt`` and ``amountMinor``) are required. Amounts are
                minor-unit strings (``"250000"`` = 2,500.00 GBP); the currency
                is GBP only. Your account comes from the access token, so
                ``merchantId`` / ``tenantId`` are not accepted.
            actor_id: Sent as ``X-Actor-Id``: the analyst recording the claim,
                stored as your declaration. Required with an API key; 1-64
                characters of letters, digits and ``. _ @ + -``.

        Raises:
            ConfigurationError: for an invalid ``actor_id`` or claim body,
                before any request is sent.
        """
        actor = to_actor_id(actor_id)
        body = to_uk_claim_body(claim)
        response = self._api.request("POST", f"{_BASE}/uk-claims", body, actor_id=actor)
        payload = data_of(response)
        return dict(payload) if isinstance(payload, Mapping) else {}


_LIST_ACTOR = "the person in your organization making the change"


def _mapping(response: Any) -> Dict[str, Any]:
    payload = data_of(response)
    return dict(payload) if isinstance(payload, Mapping) else {}


class FraudNamedListsClient:
    """Named lists, referenced in rule values as ``@list:<slug>``.

    Needs the ``fraud:manage_lists`` permission. Writes need ``actor_id`` (sent
    as ``X-Actor-Id``, written to the audit log). Changes reach decisions within
    seconds; flows do not need to be republished. Ready-made lists
    (``scope: "platform"``, ``readOnly: true``) can be read but not changed.
    """

    def __init__(self, api: ApiClient) -> None:
        self._api = api

    def list(self, *, include_archived: bool = False) -> List[Dict[str, Any]]:
        """Your lists and the platform's ready-made lists."""
        query = {"includeArchived": "true"} if include_archived is True else None
        payload = _mapping(self._api.request("GET", f"{_BASE}/named-lists", query=query))
        lists = payload.get("lists")
        return [dict(entry) for entry in lists] if isinstance(lists, list) else []

    def create(self, named_list: Mapping[str, Any], *, actor_id: str) -> Dict[str, Any]:
        """Creates a list (``slug``, ``label``, ``valueKind``, optional ``description``).

        The slug and value kind cannot be changed later.
        """
        actor = to_actor_id(actor_id, _LIST_ACTOR)
        body = to_create_body(named_list)
        return _mapping(self._api.request("POST", f"{_BASE}/named-lists", body, actor_id=actor))

    def update(self, list_id: str, changes: Mapping[str, Any], *, actor_id: str) -> Dict[str, Any]:
        """Changes the ``label`` and/or ``description``."""
        segment = to_list_id(list_id)
        actor = to_actor_id(actor_id, _LIST_ACTOR)
        body = to_update_body(changes)
        return _mapping(
            self._api.request("PATCH", f"{_BASE}/named-lists/{segment}", body, actor_id=actor)
        )

    def archive(self, list_id: str, *, actor_id: str) -> Dict[str, Any]:
        """Archives a list.

        A list used by a flow or rule group that is not archived is refused
        with 409 ``fraud.named_list.in_use`` (``details.usage``).
        """
        segment = to_list_id(list_id)
        actor = to_actor_id(actor_id, _LIST_ACTOR)
        return _mapping(
            self._api.request("DELETE", f"{_BASE}/named-lists/{segment}", actor_id=actor)
        )

    def list_items(
        self,
        list_id: str,
        *,
        limit: Optional[int] = None,
        offset: Optional[int] = None,
        search: Optional[str] = None,
    ) -> Dict[str, Any]:
        """One page of a list's values: ``list``, ``items``, ``total``, ``limit``, ``offset``.

        Personal data kinds are returned masked; ``search`` matches an exact value.
        """
        segment = to_list_id(list_id)
        query = to_items_query(limit, offset, search)
        return _mapping(
            self._api.request("GET", f"{_BASE}/named-lists/{segment}/items", query=query or None)
        )

    def add_items(
        self,
        list_id: str,
        items: Sequence[Mapping[str, Any]],
        *,
        actor_id: str,
        dry_run: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """Adds up to 5,000 values (``value``, optional ``note`` and ``expiresAt``).

        Values already on the list are reported, not rewritten. Every row comes
        back with a ``verdict`` (``new``, ``already_listed``,
        ``duplicate_in_request``, ``invalid``) and, when invalid, a ``reason``.
        With ``dry_run=True`` nothing is written.
        """
        segment = to_list_id(list_id)
        actor = to_actor_id(actor_id, _LIST_ACTOR)
        body = to_add_items_body(items, dry_run)
        return _mapping(
            self._api.request("POST", f"{_BASE}/named-lists/{segment}/items", body, actor_id=actor)
        )

    def remove_items(
        self,
        list_id: str,
        *,
        actor_id: str,
        values: Optional[Sequence[str]] = None,
        item_ids: Optional[Sequence[str]] = None,
    ) -> Dict[str, Any]:
        """Removes values by value and/or by item id (up to 5,000 together).

        Returns ``removed``, ``notFound``, ``invalid``, ``listVersion``, ``itemCount``.
        """
        segment = to_list_id(list_id)
        actor = to_actor_id(actor_id, _LIST_ACTOR)
        body = to_remove_items_body(values, item_ids)
        return _mapping(
            self._api.request(
                "POST", f"{_BASE}/named-lists/{segment}/items/remove", body, actor_id=actor
            )
        )


class FraudClient:
    """Entry point for the fraud surface.

    Attributes:
        events: :class:`FraudEventsClient` — event ingest.
        decisions: :class:`FraudDecisionsClient` — stored decision logs.
        uk_claims: :class:`FraudUkClaimsClient` — UK APP reimbursement claims.
        named_lists: :class:`FraudNamedListsClient` — named lists (``@list:<slug>``).
    """

    def __init__(self, api: ApiClient) -> None:
        self._api = api
        self.events = FraudEventsClient(api)
        self.decisions = FraudDecisionsClient(api)
        self.uk_claims = FraudUkClaimsClient(api)
        self.named_lists = FraudNamedListsClient(api)

    def evaluate(self, request: Optional[Mapping[str, Any]] = None, **fields: Any) -> FraudDecision:
        """Evaluates a transaction and returns the decision.

        Call it either with a mapping or with keyword arguments:

        .. code-block:: python

            decision = client.fraud().evaluate(
                integration_mode=INTEGRATION_MODE_STANDALONE,
                channel=Channel.STANDALONE_API,
                transaction_ref="order-2026-0001",
                payment={"amount": 14990, "currency": "TRY"},
            )

        Fields use Python names; the camelCase spelling from the API reference
        is accepted as an alias. An unknown field raises locally rather than
        costing a 400.

        ⚠️ There is no automatic retry on this route. It runs inside your
        payment flow, so whether a timed-out decision is retried, treated as a
        soft allow, or held is YOUR policy — the SDK will not decide it for
        you.
        """
        merged: Dict[str, Any] = dict(request or {})
        overlap = sorted(set(merged) & set(fields))
        if overlap:
            raise ConfigurationError(
                "Field(s) given both in the request mapping and as keyword "
                "arguments: {}. Pass each one once.".format(", ".join(overlap))
            )
        merged.update(fields)

        response = self._api.request(
            "POST", f"{_BASE}/decisions/evaluate", to_evaluate_body(merged)
        )
        return FraudDecision(data_of(response))
