"""The facade a caller constructs.

One object owns the configuration, the signer, the token cache and the feature
clients, so an application builds it once at start-up and shares it. Sharing it
matters: the token cache lives on this object, and a fresh client per request
would exchange a fresh token per request.
"""

from __future__ import annotations

from typing import Optional

from .api_client import ApiClient
from .auth.ed25519_signer import Ed25519Signer
from .auth.token_manager import TokenManager, TokenStore
from .bank_connect import BankConnectClient
from .configuration import DEFAULT_AUTH_TOKEN_PATH, Configuration
from .fraud.fraud_client import FraudClient
from .http.transport import HttpTransport
from .identity import IdentityClient
from .insurance import InsuranceClient
from .kyc import KycClient
from .marketplace import MarketplaceClient
from .payment_links import PaymentLinksClient
from .payments import PaymentsClient
from .physical_pos import PhysicalPosClient, PhysicalPosManagementClient
from .reference import ReferenceClient
from .sanction import SanctionClient
from .subscriptions import SubscriptionsClient
from .wallet import WalletClient
from .webhook.verifier import WebhookVerifier

__all__ = ["LunixiClient"]


class LunixiClient:
    """Entry point to the Lunixi platform.

    .. code-block:: python

        from lunixi import LunixiClient

        client = LunixiClient(
            base_url="https://api-gateway.lunixi.com",
            key_id="kid_...",
            private_key=open("lunixi-private-key.pem").read(),
        )
        decision = client.fraud().evaluate(
            channel="standalone_api",
            transaction_ref="order-2026-0001",
        )

    Args:
        base_url: Gateway origin.
        key_id: Key id from the console.
        private_key: Your Ed25519 private key; see
            :class:`~lunixi.auth.ed25519_signer.Ed25519Signer` for the accepted
            shapes. Load it from your secret store — not from source, and not
            from a file inside your repository.
        auth_token_path: Token endpoint path; the default is correct.
        timeout_seconds: Per-request timeout.
        max_retries: Extra attempts for an idempotent request.
        user_agent: Appended to, or replacing, the default.
        transport: Your own HTTP stack.
        token_store: A shared token cache. Supply one in a multi-process
            deployment so the workers share a token instead of each exchanging
            their own.

    This object is thread-safe: the token cache is guarded, and nothing else is
    mutated after construction.
    """

    def __init__(
        self,
        *,
        base_url: str,
        key_id: str,
        private_key: str,
        auth_token_path: str = DEFAULT_AUTH_TOKEN_PATH,
        timeout_seconds: float = 30.0,
        max_retries: int = 2,
        user_agent: Optional[str] = None,
        transport: Optional[HttpTransport] = None,
        token_store: Optional[TokenStore] = None,
        allow_loopback_http: bool = False,
        max_response_bytes: int = 8 * 1024 * 1024,
    ) -> None:
        self._config = Configuration(
            base_url=base_url,
            key_id=key_id,
            auth_token_path=auth_token_path,
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
            user_agent=user_agent,
            transport=transport,
            allow_loopback_http=allow_loopback_http,
            max_response_bytes=max_response_bytes,
        )
        self._signer = Ed25519Signer(private_key)
        self._tokens = TokenManager(self._config, self._signer, token_store)
        self._api = ApiClient(self._config, self._signer, self._tokens)
        self._fraud = FraudClient(self._api)
        self._payments = PaymentsClient(self._api)
        self._payment_links = PaymentLinksClient(self._api, self._config)
        self._physical_pos = PhysicalPosClient(self._api)
        self._physical_pos_management = PhysicalPosManagementClient(self._api)
        self._reference = ReferenceClient(self._api)
        self._wallet = WalletClient(self._api)
        self._bank_connect = BankConnectClient(self._api)
        # The transport also carries the bulk screening file part PUTs, outside ApiClient.
        self._sanction = SanctionClient(self._api, self._config)
        self._insurance = InsuranceClient(self._api)
        self._subscriptions = SubscriptionsClient(self._api)
        self._kyc = KycClient(self._api)
        self._identity = IdentityClient(self._api)
        self._marketplace = MarketplaceClient(self._api)

    def payments(self) -> PaymentsClient:
        """Typed payment intent, method, card, read, capture, refund, void and split operations."""
        return self._payments

    def payment_links(self) -> PaymentLinksClient:
        """Payment links: create, change, share and follow them, and upload link images."""
        return self._payment_links

    def reference(self) -> ReferenceClient:
        """Reference data: the Türkiye address dictionary for ``ADDRESS`` input fields."""
        return self._reference

    def physical_pos(self) -> PhysicalPosClient:
        """Physical POS payments, transactions, reports and end-of-day results."""
        return self._physical_pos

    def physical_pos_management(self) -> PhysicalPosManagementClient:
        """Physical POS overview, catalog, stores, registers, terminals and devices."""
        return self._physical_pos_management

    def wallet(self) -> WalletClient:
        """Wallet end users, transfers, withdrawals, top-ups, payments, QR and bulk payouts."""
        return self._wallet

    def bank_connect(self) -> BankConnectClient:
        """Connected bank accounts, balances and transactions; ``.transfers`` and ``.fx``."""
        return self._bank_connect

    def sanction(self) -> SanctionClient:
        """Sanctions screening, ongoing monitoring and entity intelligence."""
        return self._sanction

    def insurance(self) -> InsuranceClient:
        """Insurance products, quotes, orders, policies, reconciliation and leads."""
        return self._insurance

    def subscriptions(self) -> SubscriptionsClient:
        """Subscriptions; ``.plans``, ``.customers``, ``.cards``, ``.invoices``, ``.portal``,
        ``.products``, ``.features``, ``.addons`` and ``.usage``."""
        return self._subscriptions

    def kyc(self) -> KycClient:
        """KYC, KYB and evidence sessions, your KYC policy and webhook outbox."""
        return self._kyc

    def identity(self) -> IdentityClient:
        """Device and account-linking signals of a browser trace."""
        return self._identity

    def marketplace(self) -> MarketplaceClient:
        """Split charges across sub-dealers, the sub-dealer lifecycle, commissions,
        payouts and the audit log."""
        return self._marketplace

    def fraud(self) -> FraudClient:
        """The fraud surface: decisions, decision logs and event ingest."""
        return self._fraud

    def api(self) -> ApiClient:
        """The raw authenticated request path.

        Use it to reach a gateway route this version does not wrap yet, with
        the signing, retry and error mapping already handled.
        """
        return self._api

    def tokens(self) -> TokenManager:
        """The token manager — call ``invalidate()`` to force a fresh token."""
        return self._tokens

    def signer(self) -> Ed25519Signer:
        """The signer, for signing a canonical string yourself."""
        return self._signer

    def configuration(self) -> Configuration:
        """The validated configuration."""
        return self._config

    def webhooks(self, secret: "str | list[str]", **kwargs) -> WebhookVerifier:
        """Builds a verifier for one webhook endpoint's secret.

        A secret belongs to an endpoint, not to an account, so this is a
        factory rather than a property: an application with several endpoints
        holds several verifiers.
        """
        return WebhookVerifier(secret, **kwargs)
