"""Bank accounts (``/api/v1/bank-connect``, product ``BANK_CONNECT``) — value sets, filters and routes.

:data:`BANK_CONNECT_FILTERS` lists the query filters of each read route;
:data:`BANK_TRANSFER_ROUTES` is the single description of the transfer and
currency-exchange routes (method, path, body fields, query fields and the
``Idempotency-Key`` rule). Both are the same lists as the Node SDK and the
shared catalog (``contracts/products/bank-connect.json``).
"""

from __future__ import annotations

from types import MappingProxyType

from .._routes import freeze_routes

__all__ = [
    "BankConnectionStatus",
    "BankAccountStatus",
    "BankTransactionDirection",
    "BankTransactionType",
    "BankAvailability",
    "BankCapability",
    "BankSyncStatus",
    "BankProviderKind",
    "BankOnboardingMode",
    "BankCapabilityStatus",
    "BankCapabilityStatusReason",
    "BankConnectionStatusReason",
    "BankAccountLinkMatchedBy",
    "BankConnectEvents",
    "BANK_CONNECT_EVENT_PATTERN",
    "BANK_CONNECT_EVENT_TYPES",
    "BankConnectionEvents",
    "BANK_CONNECTION_EVENT_PATTERN",
    "BANK_CONNECTION_EVENT_TYPES",
    "BANK_CONNECT_FILTERS",
    "BANK_CONNECT_MAX_LIMIT",
    "BANK_CONNECT_MAX_ACCOUNT_FILTER",
    "BANK_CONNECT_BOOKED_RANGE_MAX_DAYS",
    "BANK_CONNECT_CURSOR_MAX_LENGTH",
    "BankPosTransactionType",
    "BankPosChannel",
    "BankPosTransactionSource",
    "BankPosRecordStatus",
    "BankPosDayStatus",
    "BankPosEvents",
    "BANK_POS_EVENT_PATTERN",
    "BANK_POS_EVENT_TYPES",
    "BANK_POS_CARD_BRAND_PATTERN",
    "BANK_POS_FILTERS",
    "BANK_POS_TRANSACTION_RANGE_MAX_DAYS",
    "BankTransferStatus",
    "BankTransferRail",
    "BankTransferArrival",
    "BankFastStatus",
    "BankTransferPreviewNote",
    "BankTransferInitiatedVia",
    "BankFxOrderStatus",
    "BankFxRequestedSide",
    "BankTransferEvents",
    "BANK_TRANSFER_EVENT_PATTERN",
    "BANK_TRANSFER_EVENT_TYPES",
    "BANK_TRANSFER_ROUTES",
    "BANK_TRANSFER_IDEMPOTENCY_KEY_PATTERN",
    "BANK_TRANSFER_DESCRIPTION_MAX",
    "BANK_TRANSFER_RECEIVER_NAME_MIN",
    "BANK_TRANSFER_RECEIVER_NAME_MAX",
    "BANK_TRANSFER_IBAN_MAX",
    "BANK_TRANSFER_PAYMENT_PURPOSE_PATTERN",
    "BANK_TRANSFER_RECEIVER_FIELDS",
    "BANK_TRANSFER_RECIPIENT_NICKNAME_MAX",
    "BANK_TRANSFER_RECIPIENT_SEARCH_MAX",
]


class BankConnectionStatus:
    """Status of a bank connection.

    Data is read only while a connection is ``ACTIVE`` or ``DEGRADED``
    (``DEGRADED``: the last reads from the bank failed, so the data may be
    older; see the account's ``freshness``). ``request_sync()`` on any other
    status is 409 ``bank_connect.connection.not_active``.
    """

    PENDING_DOCUMENTS = "PENDING_DOCUMENTS"
    UNDER_REVIEW = "UNDER_REVIEW"
    PENDING_SETUP = "PENDING_SETUP"
    ACTIVE = "ACTIVE"
    DEGRADED = "DEGRADED"
    SUSPENDED = "SUSPENDED"
    DISCONNECTED = "DISCONNECTED"
    ALL = (
        PENDING_DOCUMENTS,
        UNDER_REVIEW,
        PENDING_SETUP,
        ACTIVE,
        DEGRADED,
        SUSPENDED,
        DISCONNECTED,
    )


class BankAccountStatus:
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    ALL = (ACTIVE, INACTIVE)


class BankTransactionDirection:
    """Money in (``CREDIT``) or out (``DEBIT``). ``amountMinor`` is always positive."""

    CREDIT = "CREDIT"
    DEBIT = "DEBIT"
    ALL = (CREDIT, DEBIT)


class BankTransactionType:
    """Lunixi's bank-independent transaction type (``canonicalType``)."""

    TRANSFER_IN = "TRANSFER_IN"
    TRANSFER_OUT = "TRANSFER_OUT"
    INTERNAL_IN = "INTERNAL_IN"
    INTERNAL_OUT = "INTERNAL_OUT"
    POS_SETTLEMENT = "POS_SETTLEMENT"
    POS_SETTLEMENT_REFUND = "POS_SETTLEMENT_REFUND"
    FEE = "FEE"
    TAX = "TAX"
    CASH_IN = "CASH_IN"
    CASH_OUT = "CASH_OUT"
    CARD = "CARD"
    LOAN = "LOAN"
    FX = "FX"
    INTEREST = "INTEREST"
    OTHER = "OTHER"
    ALL = (
        TRANSFER_IN,
        TRANSFER_OUT,
        INTERNAL_IN,
        INTERNAL_OUT,
        POS_SETTLEMENT,
        POS_SETTLEMENT_REFUND,
        FEE,
        TAX,
        CASH_IN,
        CASH_OUT,
        CARD,
        LOAN,
        FX,
        INTEREST,
        OTHER,
    )


class BankAvailability:
    """``AVAILABLE``: the bank can be connected (connections are started in the Lunixi dashboard)."""

    AVAILABLE = "AVAILABLE"
    COMING_SOON = "COMING_SOON"
    ALL = (AVAILABLE, COMING_SOON)


class BankCapability:
    """What a bank, a provider or a connection offers (``capabilities``).

    A bank's ``capabilities`` are those of its recommended provider; a
    connection's ``capabilities`` list only the features that are ``ENABLED``
    (see ``capabilityStatus`` and :class:`BankCapabilityStatus`).
    ``OUTGOING_TRANSFER`` and ``FX_EXCHANGE``: the connection can send
    transfers (``bank_connect().transfers``) and exchange currency
    (``bank_connect().fx``). ``POS_ACQUIRING``: the bank's merchant (POS)
    records are read (``bank_connect().pos_accounts``). Every feature but
    ``ACCOUNT_LIST``, ``POS_ACQUIRING`` included, can be turned on and off in
    the Lunixi dashboard; a call that needs a feature turned off is 409
    ``bank_connect.capability.disabled`` (``details.capability``).
    """

    ACCOUNT_LIST = "ACCOUNT_LIST"
    BALANCE = "BALANCE"
    TRANSACTIONS = "TRANSACTIONS"
    OUTGOING_TRANSFER = "OUTGOING_TRANSFER"
    FX_EXCHANGE = "FX_EXCHANGE"
    POS_ACQUIRING = "POS_ACQUIRING"
    ALL = (ACCOUNT_LIST, BALANCE, TRANSACTIONS, OUTGOING_TRANSFER, FX_EXCHANGE, POS_ACQUIRING)


class BankSyncStatus:
    """``QUEUED``: the read starts now or is already waiting. ``SCHEDULED``: it runs at ``scheduledAt``."""

    QUEUED = "QUEUED"
    SCHEDULED = "SCHEDULED"
    ALL = (QUEUED, SCHEDULED)


class BankProviderKind:
    """Kind of a bank's provider (``providers[].kind`` of ``list_banks()``); unknown values are kept.

    ``BANK_DIRECT``: the bank's own channel. ``AGGREGATOR``: a service that
    connects several banks. ``SIMULATOR``: the test bank.
    """

    BANK_DIRECT = "BANK_DIRECT"
    AGGREGATOR = "AGGREGATOR"
    SIMULATOR = "SIMULATOR"
    ALL = (BANK_DIRECT, AGGREGATOR, SIMULATOR)


class BankOnboardingMode:
    """How a provider is set up (``providers[].onboardingMode``); unknown values are kept.

    ``MANUAL``: through the bank's own process (branch or bank application).
    ``API``: set up online.
    """

    MANUAL = "MANUAL"
    API = "API"
    ALL = (MANUAL, API)


class BankCapabilityStatus:
    """Status of one feature of a connection (``capabilityStatus[].status``); unknown values are kept.

    ``ENABLED``: in use (only these are in ``capabilities``). ``DISABLED``:
    turned off in the dashboard. ``SETUP_REQUIRED``: credentials or a signing
    certificate for it are missing. ``BANK_DENIED``: the bank did not authorise
    it; the other features keep working. ``UNAVAILABLE``: the connection's
    provider does not offer it.
    """

    ENABLED = "ENABLED"
    DISABLED = "DISABLED"
    SETUP_REQUIRED = "SETUP_REQUIRED"
    BANK_DENIED = "BANK_DENIED"
    UNAVAILABLE = "UNAVAILABLE"
    ALL = (ENABLED, DISABLED, SETUP_REQUIRED, BANK_DENIED, UNAVAILABLE)


class BankCapabilityStatusReason:
    """Why a feature is not ``ENABLED`` (``capabilityStatus[].reason``); unknown values are kept."""

    MERCHANT_DISABLED = "merchant_disabled"
    CREDENTIAL_FIELDS = "credential_fields"
    SIGNING_CERTIFICATE = "signing_certificate"
    PROVIDER_DENIED = "provider_denied"
    NOT_SUPPORTED_BY_PROVIDER = "not_supported_by_provider"
    ALL = (
        MERCHANT_DISABLED,
        CREDENTIAL_FIELDS,
        SIGNING_CERTIFICATE,
        PROVIDER_DENIED,
        NOT_SUPPORTED_BY_PROVIDER,
    )


class BankConnectionStatusReason:
    """Codes of a connection's ``statusReasonCode``; other codes may appear and are kept.

    ``provider_migrated``: the connection was moved to another provider and is
    ``DISCONNECTED``; the new connection is announced by the
    ``bank_connection.provider_changed`` webhook.
    """

    PROVIDER_MIGRATED = "provider_migrated"


class BankAccountLinkMatchedBy:
    """How an account of the previous connection was matched to the new one after a provider change
    (``accountLinks[].matchedBy`` of ``bank_connection.provider_changed``); unknown values are kept."""

    IBAN = "IBAN"
    ACCOUNT_NUMBER = "ACCOUNT_NUMBER"
    ALL = (IBAN, ACCOUNT_NUMBER)


class BankConnectEvents:
    """Bank-account webhook event types, verified with :class:`~lunixi.webhook.verifier.WebhookVerifier`."""

    #: A new transaction (CREDIT or DEBIT) was read from one of your connected
    #: accounts. Sent once per transaction first seen by a regular read after
    #: the connection became active; the history loaded when an account is
    #: first connected does not send it. Deduplicate on the event id.
    TRANSACTION_RECEIVED = "bank_account.transaction.received"
    #: Subscription pattern covering every bank-account event.
    ALL_EVENTS = "bank_account.*"
    ALL = (TRANSACTION_RECEIVED,)


BANK_CONNECT_EVENT_PATTERN = BankConnectEvents.ALL_EVENTS
BANK_CONNECT_EVENT_TYPES = BankConnectEvents.ALL


class BankConnectionEvents:
    """Bank connection webhook event types (``bank_connection.*``), verified with
    :class:`~lunixi.webhook.verifier.WebhookVerifier`; read the payload with
    :class:`~lunixi.bank_connect.events.BankConnectionProviderChanged`."""

    #: A connection was moved to another provider (chosen in the dashboard):
    #: the previous connection is ``DISCONNECTED`` (``provider_migrated``) and
    #: its accounts are matched to the new connection's accounts. Once per move.
    PROVIDER_CHANGED = "bank_connection.provider_changed"
    #: Subscription pattern covering every bank connection event.
    ALL_EVENTS = "bank_connection.*"
    ALL = (PROVIDER_CHANGED,)


BANK_CONNECTION_EVENT_PATTERN = BankConnectionEvents.ALL_EVENTS
BANK_CONNECTION_EVENT_TYPES = BankConnectionEvents.ALL


class BankTransferStatus:
    """Status of an outgoing transfer.

    ``PENDING_OTP``: started in the dashboard, waiting for the user's e-mail
    code (an API-key transfer never has it). ``SUBMITTED``: approved and queued
    or sent to the bank. ``PROCESSING``: the bank is processing it.
    ``COMPLETED``: the bank completed it; it can still become ``RETURNED``.
    ``FAILED``, ``RETURNED`` and ``CANCELED`` are final.
    """

    PENDING_OTP = "PENDING_OTP"
    SUBMITTED = "SUBMITTED"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    RETURNED = "RETURNED"
    CANCELED = "CANCELED"
    ALL = (PENDING_OTP, SUBMITTED, PROCESSING, COMPLETED, FAILED, RETURNED, CANCELED)


class BankTransferRail:
    """The rail the bank chose: own accounts, same bank, FAST, EFT; ``UNKNOWN`` until it says."""

    INTERNAL = "INTERNAL"
    INTRABANK = "INTRABANK"
    FAST = "FAST"
    EFT = "EFT"
    UNKNOWN = "UNKNOWN"
    ALL = (INTERNAL, INTRABANK, FAST, EFT, UNKNOWN)


class BankTransferArrival:
    """When a previewed transfer arrives: ``INSTANT`` (internal, same bank, FAST) or ``BANK_HOURS`` (EFT)."""

    INSTANT = "INSTANT"
    BANK_HOURS = "BANK_HOURS"
    UNKNOWN = "UNKNOWN"
    ALL = (INSTANT, BANK_HOURS, UNKNOWN)


class BankFastStatus:
    """The receiving bank's FAST status in a route preview; ``UNKNOWN`` means EFT is used (safe default)."""

    ACTIVE = "ACTIVE"
    NOT_PARTICIPANT = "NOT_PARTICIPANT"
    OUT_OF_SERVICE = "OUT_OF_SERVICE"
    UNKNOWN = "UNKNOWN"
    ALL = (ACTIVE, NOT_PARTICIPANT, OUT_OF_SERVICE, UNKNOWN)


class BankTransferPreviewNote:
    """Machine codes in ``transfers.preview()["notes"]``; they explain why a route was chosen."""

    OWN_ACCOUNT_INTERNAL = "own_account_internal"
    OWN_ACCOUNT_OTHER_CONNECTION = "own_account_other_connection"
    OWN_ACCOUNT_CURRENCY_MISMATCH = "own_account_currency_mismatch"
    FAST_LIMIT_EXCEEDED = "fast_limit_exceeded"
    FAST_RECEIVER_NOT_PARTICIPANT = "fast_receiver_not_participant"
    FAST_RECEIVER_OUT_OF_SERVICE = "fast_receiver_out_of_service"
    FAST_PARTICIPANTS_UNKNOWN = "fast_participants_unknown"
    FAST_SENDER_IDENTITY_MISSING = "fast_sender_identity_missing"
    EFT_LARGE_AMOUNT_DESCRIPTION_REQUIRED = "eft_large_amount_description_required"
    ALL = (
        OWN_ACCOUNT_INTERNAL,
        OWN_ACCOUNT_OTHER_CONNECTION,
        OWN_ACCOUNT_CURRENCY_MISMATCH,
        FAST_LIMIT_EXCEEDED,
        FAST_RECEIVER_NOT_PARTICIPANT,
        FAST_RECEIVER_OUT_OF_SERVICE,
        FAST_PARTICIPANTS_UNKNOWN,
        FAST_SENDER_IDENTITY_MISSING,
        EFT_LARGE_AMOUNT_DESCRIPTION_REQUIRED,
    )


class BankTransferInitiatedVia:
    """Where the transfer or exchange order was started."""

    PANEL = "PANEL"
    API = "API"
    ALL = (PANEL, API)


class BankFxOrderStatus:
    """Status of a currency exchange order. An order is created ``SUBMITTED``."""

    SUBMITTED = "SUBMITTED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    ALL = (SUBMITTED, COMPLETED, FAILED)


class BankFxRequestedSide:
    """Which amount of a quote you fixed: ``SOURCE`` (sell amount) or ``TARGET`` (buy amount)."""

    SOURCE = "SOURCE"
    TARGET = "TARGET"
    ALL = (SOURCE, TARGET)


class BankTransferEvents:
    """Bank Connect transfer webhook event types (``bank_transfer.*``).

    One event per transfer and type; the event id is the same on every
    redelivery. Not to be confused with the ``payment.bank_transfer.*`` events
    of a payment (:class:`~lunixi.payments.PaymentBankTransferEvents`).
    Exchange orders have no webhook.
    """

    #: A transfer was created (API: ``SUBMITTED``; dashboard: ``PENDING_OTP``).
    CREATED = "bank_transfer.created"
    #: The bank completed the transfer.
    COMPLETED = "bank_transfer.completed"
    #: The transfer failed; ``failureCode`` says why.
    FAILED = "bank_transfer.failed"
    #: The receiving bank sent a completed transfer back.
    RETURNED = "bank_transfer.returned"
    #: Subscription pattern covering every transfer event.
    ALL_EVENTS = "bank_transfer.*"
    ALL = (CREATED, COMPLETED, FAILED, RETURNED)


BANK_TRANSFER_EVENT_PATTERN = BankTransferEvents.ALL_EVENTS
BANK_TRANSFER_EVENT_TYPES = BankTransferEvents.ALL

#: Query filters each read route accepts (the gateway rejects any other with 400).
BANK_CONNECT_FILTERS = MappingProxyType(
    {
        "listBanks": ("limit", "cursor"),
        "listConnections": ("limit", "cursor", "status", "bankId"),
        "listAccounts": ("limit", "cursor", "connectionId", "bankId", "currency", "status"),
        "listBalances": ("limit", "cursor", "accountId", "currency"),
        "listTransactions": (
            "limit",
            "cursor",
            "accountId",
            "bookedFrom",
            "bookedTo",
            "direction",
            "minAmountMinor",
            "maxAmountMinor",
            "canonicalType",
        ),
    }
)

#: Largest page (``limit`` 1–100; the gateway's default is 25).
BANK_CONNECT_MAX_LIMIT = 100
#: Most account ids one ``accountId`` filter may carry.
BANK_CONNECT_MAX_ACCOUNT_FILTER = 100
#: Widest ``bookedFrom`` … ``bookedTo`` window of one transaction request, in days.
BANK_CONNECT_BOOKED_RANGE_MAX_DAYS = 92
#: Longest cursor the gateway hands out.
BANK_CONNECT_CURSOR_MAX_LENGTH = 2048

_TRANSFER_BASE = "/api/v1/bank-connect"

#: Transfer and exchange routes (Node ``BANK_TRANSFER_ROUTES``). Every route
#: is signed and needs ``bank-connect:transfer`` plus a key with an IP allowlist.
BANK_TRANSFER_ROUTES = freeze_routes(
    {
        "listTransferPurposes": {
            "method": "GET",
            "path": f"{_TRANSFER_BASE}/transfer-purposes",
            "idempotencyKey": False,
            "query": ["connectionId"],
        },
        "previewTransfer": {
            "method": "POST",
            "path": f"{_TRANSFER_BASE}/transfers/preview",
            "idempotencyKey": False,
            "required": ["accountId", "amountMinor"],
            "optional": ["receiverIban", "recipientId", "receiverAccountId", "currency"],
        },
        "createTransfer": {
            "method": "POST",
            "path": f"{_TRANSFER_BASE}/transfers",
            "idempotencyKey": True,
            "required": ["accountId", "amountMinor"],
            "optional": [
                "receiverIban",
                "recipientId",
                "receiverAccountId",
                "receiverName",
                "currency",
                "paymentPurpose",
                "description",
                "saveRecipient",
            ],
        },
        "listTransfers": {
            "method": "GET",
            "path": f"{_TRANSFER_BASE}/transfers",
            "idempotencyKey": False,
            "query": ["limit", "cursor", "accountId", "status", "createdFrom", "createdTo"],
        },
        "getTransfer": {
            "method": "GET",
            "path": f"{_TRANSFER_BASE}/transfers/:transferId",
            "idempotencyKey": False,
        },
        "listFxRates": {
            "method": "GET",
            "path": f"{_TRANSFER_BASE}/fx/rates",
            "idempotencyKey": False,
            "query": ["connectionId"],
        },
        "createFxQuote": {
            "method": "POST",
            "path": f"{_TRANSFER_BASE}/fx/quotes",
            "idempotencyKey": False,
            "required": ["sourceAccountId", "targetAccountId"],
            "optional": ["sourceAmountMinor", "targetAmountMinor"],
        },
        "createFxOrder": {
            "method": "POST",
            "path": f"{_TRANSFER_BASE}/fx/orders",
            "idempotencyKey": True,
            "required": ["quoteId"],
            "optional": ["description"],
        },
        "listFxOrders": {
            "method": "GET",
            "path": f"{_TRANSFER_BASE}/fx/orders",
            "idempotencyKey": False,
            "query": ["limit", "cursor", "status"],
        },
        "getFxOrder": {
            "method": "GET",
            "path": f"{_TRANSFER_BASE}/fx/orders/:orderId",
            "idempotencyKey": False,
        },
        "listTransferRecipients": {
            "method": "GET",
            "path": f"{_TRANSFER_BASE}/transfer-recipients",
            "idempotencyKey": False,
            "query": ["limit", "cursor", "q"],
        },
        "createTransferRecipient": {
            "method": "POST",
            "path": f"{_TRANSFER_BASE}/transfer-recipients",
            "idempotencyKey": False,
            "required": ["iban", "name"],
            "optional": ["nickname"],
        },
        "updateTransferRecipient": {
            "method": "PATCH",
            "path": f"{_TRANSFER_BASE}/transfer-recipients/:recipientId",
            "idempotencyKey": False,
            "required": [],
            "optional": ["name", "nickname"],
        },
        "deleteTransferRecipient": {
            "method": "DELETE",
            "path": f"{_TRANSFER_BASE}/transfer-recipients/:recipientId",
            "idempotencyKey": False,
        },
    }
)

#: The receiver of a transfer or a preview: exactly one of these fields.
BANK_TRANSFER_RECEIVER_FIELDS = ("receiverIban", "recipientId", "receiverAccountId")
#: Longest saved recipient ``nickname``.
BANK_TRANSFER_RECIPIENT_NICKNAME_MAX = 64
#: Longest ``q`` of ``transfer_recipients.list()``.
BANK_TRANSFER_RECIPIENT_SEARCH_MAX = 64

#: ``Idempotency-Key`` of ``transfers.create`` / ``fx.create_order``: 8–200 printable ASCII characters.
BANK_TRANSFER_IDEMPOTENCY_KEY_PATTERN = r"^[\x21-\x7E]{8,200}$"
#: Longest ``description`` of a transfer or an exchange order.
BANK_TRANSFER_DESCRIPTION_MAX = 140
#: ``receiverName`` length range (characters).
BANK_TRANSFER_RECEIVER_NAME_MIN = 2
BANK_TRANSFER_RECEIVER_NAME_MAX = 140
#: Longest ``receiverIban`` the gateway accepts (spaces included); the service checks the mod-97 sum.
BANK_TRANSFER_IBAN_MAX = 42
#: ``paymentPurpose``: a code from ``transfers.list_purposes()``.
BANK_TRANSFER_PAYMENT_PURPOSE_PATTERN = r"^[A-Za-z0-9_]{1,64}$"


class BankPosTransactionType:
    """Type of a POS transaction in the bank's records; the amount is positive, the direction comes from the type."""

    SALE = "SALE"
    INSTALLMENT_SALE = "INSTALLMENT_SALE"
    REFUND = "REFUND"
    VOID = "VOID"
    PREAUTH_CLOSE = "PREAUTH_CLOSE"
    BONUS_SALE = "BONUS_SALE"
    OTHER = "OTHER"
    ALL = (SALE, INSTALLMENT_SALE, REFUND, VOID, PREAUTH_CLOSE, BONUS_SALE, OTHER)


class BankPosChannel:
    """``CARD_PRESENT``, ``ECOMMERCE``, ``MOTO`` (mail/telephone order) or ``UNKNOWN``."""

    CARD_PRESENT = "CARD_PRESENT"
    ECOMMERCE = "ECOMMERCE"
    MOTO = "MOTO"
    UNKNOWN = "UNKNOWN"
    ALL = (CARD_PRESENT, ECOMMERCE, MOTO, UNKNOWN)


class BankPosTransactionSource:
    """``DAILY``: intraday (provisional). ``END_OF_DAY``: the bank's final record. ``FORWARD``: forward value date list."""

    DAILY = "DAILY"
    END_OF_DAY = "END_OF_DAY"
    FORWARD = "FORWARD"
    ALL = (DAILY, END_OF_DAY, FORWARD)


class BankPosRecordStatus:
    """POS account and terminal status. ``MISSING``: not in the bank's latest list; the record is kept."""

    ACTIVE = "ACTIVE"
    MISSING = "MISSING"
    ALL = (ACTIVE, MISSING)


class BankPosDayStatus:
    """End-of-day read status of one POS account day."""

    PENDING = "PENDING"
    COMPLETE = "COMPLETE"
    FAILED = "FAILED"
    ALL = (PENDING, COMPLETE, FAILED)


class BankPosEvents:
    """POS account webhook event types (``bank_pos.*``), verified with
    :class:`~lunixi.webhook.verifier.WebhookVerifier`; read the payload with
    :class:`~lunixi.bank_connect.events.BankPosDayClosed`."""

    #: A POS account's day closed: the bank's end of day was read for the first
    #: time. Once per account and day, usually after 01:30 the next day.
    DAY_CLOSED = "bank_pos.day_closed"
    #: Subscription pattern covering every POS account event.
    ALL_EVENTS = "bank_pos.*"
    ALL = (DAY_CLOSED,)


BANK_POS_EVENT_PATTERN = BankPosEvents.ALL_EVENTS
BANK_POS_EVENT_TYPES = BankPosEvents.ALL

#: Card brands the POS transaction filter takes (the gateway accepts 1–16 letters).
BANK_POS_CARD_BRAND_PATTERN = r"^[A-Za-z]{1,16}$"

#: Query fields each POS account list accepts (the gateway rejects any other with 400).
BANK_POS_FILTERS = MappingProxyType(
    {
        "listPosAccounts": ("limit", "cursor", "connectionId"),
        "listPosTerminals": ("limit", "cursor"),
        "listPosTransactions": (
            "limit",
            "cursor",
            "terminalId",
            "from",
            "to",
            "type",
            "cardBrand",
            "minAmountMinor",
            "maxAmountMinor",
            "provisional",
        ),
        "listPosStatement": ("limit", "cursor", "terminalId", "from", "to"),
    }
)

#: Widest ``from`` … ``to`` window of one POS transaction request, in days.
BANK_POS_TRANSACTION_RANGE_MAX_DAYS = 92
