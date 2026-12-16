<p align="center">
  <a href="https://lunixi.com">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/Lunixi-Payment/lunixi-python/main/.github/assets/lunixi-logo-dark.svg">
      <img src="https://raw.githubusercontent.com/Lunixi-Payment/lunixi-python/main/.github/assets/lunixi-logo.svg" alt="Lunixi" height="64">
    </picture>
  </a>
</p>

# Lunixi Python SDK

**Version 1.0.2 uses canonical minor-unit strings for money.** This is a breaking change from 0.x; update request and response handling together. See [migration](MIGRATION-1.0.md).

[![CI](https://github.com/Lunixi-Payment/lunixi-python/actions/workflows/ci.yml/badge.svg)](https://github.com/Lunixi-Payment/lunixi-python/actions/workflows/ci.yml) [![PyPI](https://img.shields.io/pypi/v/lunixi-sdk)](https://pypi.org/project/lunixi-sdk/) [![Python](https://img.shields.io/pypi/pyversions/lunixi-sdk)](https://pypi.org/project/lunixi-sdk/) [![Downloads](https://img.shields.io/pypi/dm/lunixi-sdk)](https://pypi.org/project/lunixi-sdk/) [![Typed](https://img.shields.io/badge/typing-typed-blue)](https://peps.python.org/pep-0561/) [![License](https://img.shields.io/badge/license-MIT-blue)](LICENSE) [![Docs](https://img.shields.io/badge/docs-docs.lunixi.com-FF6B35)](https://docs.lunixi.com/sdks/python)

**[Documentation](https://docs.lunixi.com/sdks/python) · [Changelog](https://github.com/Lunixi-Payment/lunixi-python/blob/main/CHANGELOG.md) · [Issues](https://github.com/Lunixi-Payment/lunixi-python/issues) · [Security](https://github.com/Lunixi-Payment/lunixi-python/blob/main/SECURITY.md)**

Version **1.0.2** adds typed payment APIs and durable checkout orchestration while preserving the existing fraud decision/event API. The SDK is synchronous, thread-safe per client, and ships `py.typed`.

[Turkish](README.tr.md) · [Framework examples](docs/FRAMEWORKS.md) · [Django](docs/DJANGO.md) · [FastAPI](docs/FASTAPI.md) · [Flask](docs/FLASK.md)

| Component | Requirement |
|---|---|
| Core SDK | Python 3.9+; use a maintained Python runtime for deployment |
| Runtime dependencies | `cryptography>=50.0.2,<51`, `rfc8785>=0.1.4,<0.2`; stdlib HTTP/SQLite |
| Verified framework targets | Django 6.1.4 / FastAPI 0.162.0 / Flask 3.1.3 on Python 3.12.14 |
| Payment form | Official Lunixi browser bundle or hosted `pay.lunixi.com` |
| Durable example storage | SQLite on disk; Django's native ORM with IMMEDIATE transactions |

## Install

```sh
pip install lunixi-sdk==1.0.2
```

Version 1.0.2 is published on PyPI. The 0.x packages use the previous money contract.

From a source checkout, `pip install -e .` installs the SDK; `pip install -e '.[frameworks]'` installs optional runtime dependencies. Framework apps and full native tests need Python 3.12+ and the source checkout. They are runnable examples, not separately registered framework packages.

## Payment quick start

```python
import os
from lunixi import LunixiClient, CreateIntent

client = LunixiClient(
    base_url="https://api-gateway.lunixi.com",
    key_id=os.environ["LUNIXI_KEY_ID"],
    private_key=os.environ["LUNIXI_PRIVATE_KEY"],
    max_retries=0,
)
# Order details every payment requires (take them from your checkout, never a placeholder).
order = dict(
    buyer={"name": "Ada", "surname": "Yilmaz", "identityNumber": "11111111111",
           "email": "ada@example.com", "gsmNumber": "+905350000000",
           "city": "Istanbul", "country": "Turkey", "zipCode": "34000"},
    billing_address={"contactName": "Ada Yilmaz", "address": "Example Street 1",
                     "city": "Istanbul", "country": "Turkey", "zipCode": "34000"},
    basket_items=[{"id": "SKU-1", "name": "Gift card", "category1": "Digital",
                   "itemType": "VIRTUAL", "price": "1990"}],
)
intent = client.payments().create_intent(
    CreateIntent("1990", "TRY", "persisted-order-123",
                 callback_url="https://shop.example/return/123",
                 enabled_installments=[1, 2, 3],  # optional: at most 3 installments
                 **order),
    idempotency_key=persisted_attempt_key,
)
# Return only after authenticating ownership of the persisted order:
public_form_configuration = intent.browser_config()
# Or redirect to the validated backend paymentPageUrl:
hosted_url = intent.hosted_url
```

Money is canonical minor-unit strings, from 1 to 9,223,372,036,854,775,807; booleans, floats, zero and removed root amount fields fail before token exchange/network. `minor_units('19.90','TRY')` converts a plain decimal string exactly; JPY has0 decimals and KWD 3. Preauthorization is a JSON boolean; an authorization is on hold, not paid. Available methods, installments, eligible shopping credit/meal cards, insurance and multi-card options belong to the Lunixi form/panel. `enabled_installments` only narrows the installment counts the form offers for one payment (`[1]` = single payment only); the form shows only the counts your panel settings, the card and the platform maximum also allow, and `None` means no restriction. Counts are integers 1–36, distinct and include 1, otherwise `ConfigurationError` is raised before any request; the list is sent as `enabledInstallments` in ascending order. The examples never collect card numbers/CVV.

Every payment body carries the order details (`lunixi.payments.order_details`): `buyer` (`name`, `surname`, `identityNumber` — Turkish ID or passport number, `email` — ASCII, `gsmNumber`, `city`, `country`, `zipCode`, `ip` — the buyer's browser IP), `billingAddress` (`contactName`, `address`, `city`, `country`, `zipCode`) and at least one `basketItems` entry (`id`, `name`, `category1`, `itemType`, `price`; the prices add up to the amount); a `PHYSICAL` item also needs `shippingAddress`. On `CreateIntent` and the marketplace intents `ip` may be left out: the Lunixi form takes it from the buyer's browser. `create_intent`, `create_marketplace_intent`, `direct_method_payment`, `create_split_payment`, marketplace card charges, `store_card` (buyer and billing address only) and the wallet card top-up raise `ConfigurationError` naming the missing paths before sending (`missing_order_details(body)` returns the same list). The gateway answers a missing field with 400 `payment.order.field_required` and an invalid one with `payment.order.field_invalid` (`OrderFieldErrorCode`, `OrderFieldReason`).

Basket items accept the optional `productCategory` on each entry: the Lunixi product category code, used by payment methods with legal installment limits (e.g. shopping loan) and other platform features. Leaving it out keeps today's behaviour; the gateway rejects an unknown code with 400. The codes are available as `ProductCategory` constants (`from lunixi import ProductCategory`; `ProductCategory.MOBILE_PHONE`, all 40 in `ProductCategory.ALL`). The list only grows by appending, so the value stays a plain string and the SDK does not check it before sending.

| Helper | Merchant API |
|---|---|
| `payments().create_intent(CreateIntent(...), idempotency_key=...)` | POST `/api/v1/payments/intents` → canonical response `paymentId` and `token` |
| `get(payment_id)`, `list(**filters)` | GET `/api/v1/payments/{id}`, `/api/v1/payments` |
| `capture(id, amount, idempotency_key=...)` | POST `/api/v1/payments/{id}/capture` |
| `refund(id, amount, idempotency_key=..., reason=...)` | POST `/api/v1/payments/{id}/refund` |
| `refund_to_wallet(id, amount=?, reason=?, program_id=?, customer_id=?, idempotency_key=...)` | POST `/api/v1/payments/{id}/refund-to-wallet` (signed, `payment:refund-to-wallet`; a captured LIVE payment to the buyer's wallet; `customer_id` = STRONG match, else the order's phone = WEAK; no wallet user → card; marketplace / split refused) |
| `refund_to_wallet_eligibility(id, customer_id=?, program_id=?)` | POST `/api/v1/payments/{id}/refund-to-wallet/eligibility` (signed, read-only, no key) → `eligible`, `matchedBy`, `matchStrength`, `maskedTarget`, `defaultDestination` (`CARD`), `reason` |
| `void(id, idempotency_key=...)` | POST `/api/v1/payments/{id}/void` |
| `list_payment_methods(payment_method=None)`, `methods(payment_method=None)` | GET `/api/v1/payments/methods[?paymentMethod=]`, signed |
| `direct_method_payment(DirectMethodPaymentRequest(...), idempotency_key=...)` | POST `/api/v1/payments/direct/payment`, signed |
| `confirm_payment_action(payment_id, action_id, otp=..., consent_accepted=..., fields=...)`, `resend_payment_action(payment_id, action_id)` | POST `/api/v1/payments/{id}/actions/{actionId}/confirm`, `/resend`, signed |
| `get_promissory_notes(id)`, `cancel_promissory_notes(id, serial_numbers=None)`, `download_promissory_note_document(id, locale=None)` | `/api/v1/payments/{id}/promissory-notes`, `/cancel`, `/document` (PDF), signed |
| `list_bank_transfer_exceptions(environment=, status=, limit=)`, `accept_bank_transfer_exception(id)`, `mark_bank_transfer_exception_refunded(id)` | `/api/v1/payments/bank-transfer/exceptions`, `/{id}/accept`, `/{id}/refunded`, signed |
| `create_split_payment(SplitPaymentRequest(...), idempotency_key=...)` | POST `/api/v1/payments/split`, signed |
| `get_split(id)`, `list_splits(**filters)` | GET `/api/v1/payments/split/{id}`, `/api/v1/payments/split` |
| `refund_split(id, amount, idempotency_key=...)` | POST `/api/v1/payments/split/{id}/refund` |
| `create_marketplace_intent(CreateIntent(...), sellers=[...], multi_seller_policy=None, idempotency_key=None)` | POST `/api/v1/payments/marketplace/intents`, signed |
| `bin_info(bin_or_pan)`, `installment_options(InstallmentOptionsRequest(...))`, `card_taxonomy()` | POST `/api/v1/bin/info`, `/api/v1/bin/installments`, GET `/api/v1/bin/card-taxonomy` |
| `store_card(StoreCardRequest(...), idempotency_key=...)`, `deactivate_stored_card(token, idempotency_key=...)` | POST `/api/v1/payments/cards`, DELETE `/api/v1/payments/cards/{token}`, signed |
| `list_stored_cards(card_user_key)`, `get_stored_card(token)` | GET `/api/v1/payments/cards[?cardUserKey=]`, `/api/v1/payments/cards/{token}` |
| `failover_recovery_analytics(**filters)`, `provider_credential_analytics(credential_id, **filters)` | GET `/api/v1/payments/analytics/failover-recovery`, `/provider-credentials/{id}` |
| `client.reference().list_provinces()`, `list_districts(province_code)`, `list_neighborhoods(district_code)` | GET `/api/v1/reference/tr-address/*` |

Non-intent helpers return the complete response envelope, preserving `details`, `pageInfo` and request IDs. Financial helper keys are required and must come from durable application records. An HTTP 2xx mutation response does not prove settlement.

## Payment methods from your server

`list_payment_methods()` lists the methods open for your account with, per provider, the `providerCode` and the `inputFields` to send. Always read the provider code from this answer; never hard-code it. `list_payment_methods("MOBILE_BILLING")` narrows the list to one method (`QR` is sent as `QR_CODE`; a code that is not `[A-Z][A-Z0-9_]{0,31}` raises `ConfigurationError`).

```python
from lunixi import DirectMethodPaymentRequest, PaymentActionType, PaymentMethod

request = (
    DirectMethodPaymentRequest("15000", "TRY", "persisted-order-123")
    .with_method_fields(PaymentMethod.MOBILE_BILLING, provider_code, {"gsmNumber": "+905321234567"})
    .with_callback_url("https://shop.example/return/123")
)
response = client.payments().direct_method_payment(request, idempotency_key=persisted_attempt_key)
action = response["data"].get("action")
if action and action["type"] == PaymentActionType.OTP:
    client.payments().confirm_payment_action(
        response["data"]["paymentId"], action["id"], otp=code_from_buyer
    )
```

The body carries exactly one method block, named after the method (`MOBILE_BILLING` → `mobileBilling`; `METHOD_BLOCK_FIELDS` lists them). Before anything is sent the SDK refuses: an unknown field, `price`/`paidPrice`, a block of another method, a missing block, card fields (`CARD_ONLY_FIELDS`) on a non-card method, a method without a block, a shopping-loan basket outside 1–100 items, and a block with a shape the gateway would refuse (at most 32 fields with names `[A-Za-z][A-Za-z0-9]{0,63}`; values are strings of at most 1024 characters, numbers, booleans, `ADDRESS` objects of at most 16 fields, or `GROUP` lists of at most 10 objects). A raw body mapping passed instead of the builder is checked with the same rules. The `idempotency_key` is required. `with_card(card)` with `with_force3d(True)` and `with_installment(count, quote_token)` is the card variant.

`confirm_payment_action()` sends only `otp` (digits, at most 16), `consent_accepted` (boolean) and `fields`; any other keyword raises `ConfigurationError`. `resend_payment_action()` closes the action and opens a new one.

### Para Transferi (bank transfer)

`BANK_TRANSFER` takes no provider code: pass `None` and the buyer's bank as `{"bankCode": ...}`, or `BANK_TRANSFER_OTHER_BANKS_CODE` (`"9999"`) for a bank that is not listed. The answer is a `DISPLAY` action with the transfer instruction for the buyer:

```python
from lunixi import BankTransferInstruction

request = DirectMethodPaymentRequest("15000", "TRY", "persisted-order-123").with_method_fields(
    PaymentMethod.BANK_TRANSFER, None, {"bankCode": buyer_bank_code}
)
response = client.payments().direct_method_payment(request, idempotency_key=persisted_attempt_key)
instruction = BankTransferInstruction.from_response(response)  # None without a DISPLAY action
if instruction:
    show(instruction.iban, instruction.holder_name, instruction.amount_minor, instruction.payment_code)
```

The money goes to your own bank account and is matched by the payment code. Late, short and excess transfers are listed with `list_bank_transfer_exceptions(environment="LIVE", status="PENDING_DECISION", limit=50)` (`limit` 1–200) and decided with `accept_bank_transfer_exception(id)` or `mark_bank_transfer_exception_refunded(id)` (the id is a UUID). Constants: `PaymentBankTransferExceptionKind`, `PaymentBankTransferExceptionStatus` and the webhook events `PaymentBankTransferEvents` (`payment.bank_transfer.*`).

### Promissory notes

A `PROMISSORY_NOTE` payment carries a plan: `with_promissory_note_schedule([{"amount": "10000", "dueDate": "2027-01-15"}, ...])` (1–24 rows, canonical minor-unit amounts adding up to `amount`, real `YYYY-MM-DD` dates in ascending order) or `with_promissory_note_count(6)` (1–24), never both. `get_promissory_notes(payment_id)` returns the notes, `cancel_promissory_notes(payment_id, serial_numbers=None)` cancels all open notes or the listed ones, and `download_promissory_note_document(payment_id, locale="tr-TR")` returns a `BinaryResponse` whose `content` holds the PDF bytes (`PromissoryNoteDocumentLocale`: `tr-TR`, `en-GB`). Status, result and event constants: `PromissoryNoteStatus`, `PromissoryNoteCancelResult`, `PromissoryNoteCancelErrorCode`, `PromissoryNoteEvents`. Codes for an `ADDRESS` field come from `client.reference()` (provinces, districts, neighborhoods).

### Split payments

```python
from lunixi import SplitPaymentRequest

request = (
    SplitPaymentRequest("30000", "TRY", customer_ref)
    .with_order_id("persisted-order-123")
    .add_card_leg(stored_card_token, "20000")
    .add_method_leg(PaymentMethod.WALLET, provider_code, "10000", {})
)
response = client.payments().create_split_payment(request, idempotency_key=persisted_split_key)
```

The idempotency key (at most 200 characters) is the identity of the split payment: after a step, send the same request with the same key and the payment continues. While it is running the gateway answers HTTP 400 with the status as `code` (`SPLIT_PAYMENT_IN_PROGRESS_STATUSES`) and `data.splitPaymentId`; that answer is returned, not raised. A non-card leg carries only a `mobileBilling`, `wallet` or `promissoryNote` block (`SPLIT_LEG_BLOCK_FIELDS`) with its provider code; meal card, open banking, shopping loan and bank transfer cannot be legs. `list_splits()` checks its filters (`status`, `currency`, `createdFrom`, `createdTo`, `orderId`, `ownerRef`, `limit` 1–100, `after`). Webhook constants: `SplitPaymentEvents` and the leg subscription key `SPLIT_LEG_EVENTS_SUBSCRIPTION`.

### Cards, installments and marketplace intents

`bin_info("54000000")` answers the card, bank and installment eligibility of a BIN; `installment_options(InstallmentOptionsRequest("10050", "TRY", bin_or_pan=bin, installment=3, enabled_installments=[1, 2, 3]))` returns the installment table and, for a BIN with `installment` > 1, a binding `quoteToken` for `DirectMethodPaymentRequest.with_installment(count, quote_token)`. `enabled_installments` follows the same rule as `CreateIntent` (integers 1–36, distinct, 1 included). A BIN or card number is digits only and is never placed in an error message. `store_card(StoreCardRequest(card, card_user_key, callback_url), idempotency_key=...)` and `deactivate_stored_card(token, idempotency_key=...)` are signed and need the key.

```python
from lunixi import CreateIntent, MultiSellerPolicy

response = client.payments().create_marketplace_intent(
    CreateIntent("10050", "TRY", "persisted-order-123", **order),  # order details as above
    sellers=[
        {"subDealerId": "d_alice", "amountMinor": "6000"},
        {"subDealerId": "d_bob", "amountMinor": "4050"},
    ],
    multi_seller_policy=MultiSellerPolicy.ALL_OR_NOTHING,
    idempotency_key=persisted_attempt_key,
)
```

The sellers' `amountMinor` values (canonical minor-unit strings) must add up to `amount`; any other total raises `ConfigurationError` before sending.

## Payment links

`client.payment_links()` creates and manages shareable payment pages. Every call is signed with your key, reads included; the key's environment decides whether you see TEST or LIVE links.

```python
from lunixi import CreatePaymentLinkRequest, PaymentLinkDeliveryChannel, PaymentLinkUsage

links = client.payment_links()
created = links.create(
    CreatePaymentLinkRequest.fixed(PaymentLinkUsage.SINGLE_USE, "150000", "TRY", "Invoice 2026-0042")
    .with_recipient({"name": "Test Buyer", "email": "buyer@example.com"}),
    idempotency_key=persisted_link_key,
)
links.send(created["id"], channel=PaymentLinkDeliveryChannel.EMAIL, idempotency_key=persisted_send_key)
page = links.list(state=["ACTIVE", "PAUSED"], limit=20)
```

`create()` and `send()` need an idempotency key of 8–200 printable ASCII characters; repeating it returns the stored result with `replayed: True`. `update(link_id, expected_row_version, changes)` changes only the given fields (`None` clears one) and refuses `usage`, `amountMode` and `currency`; `pause()`, `resume()` and `deactivate()` change the state. `qr(link_id, format="png", size=512)` returns the image as `BinaryResponse`. `list()`, `list_attempts()` and `list_payments()` return a `Page`; `iterate…()` follows the cursors. Unknown body fields and filters raise `ConfigurationError`.

A link image is uploaded in three steps, or with one call:

```python
image = links.upload_image(file_name="cover.png", content_type="image/png", content=png_bytes)
request = CreatePaymentLinkRequest.fixed(
    PaymentLinkUsage.MULTI_USE, "25000", "TRY", "Concert ticket"
).with_image_asset_id(image["assetId"])
```

`upload_image()` runs `create_image_upload()`, a PUT of the bytes to the presigned `uploadUrl` and `confirm_image_upload(asset_id)`. The PUT goes through your configured transport directly to the storage host with only the returned `uploadHeaders`: it never carries your access token or the request signature. PNG, JPEG and WebP are accepted (SVG is not), up to 2 MiB and 4096×4096 px. A custom `HttpTransport` receives `bytes` as the body of that one request.

## Wallet

`client.wallet()` covers the closed-loop wallet: end users, wallets and accounts, deposits, corporate accounts, fees, transfers, withdrawals, top-ups, merchant payments, QR codes and bulk payouts. Every call is signed. Fields may be passed as a mapping or as keyword arguments, in camelCase or snake_case.

```python
wallet = client.wallet()
user = wallet.end_users.create(
    program_id=program_id, account_type="PERSONAL", phone="+905550000000",
    idempotency_key=persisted_user_key,
)
started = wallet.transfers.initiate_w2w(
    end_user_id=user["endUserId"], source_wallet_account_id=account_id,
    destination_wallet_no="W123456", amount="12550", currency="TRY",
    idempotency_key=persisted_transfer_key,
)
wallet.transfers.complete_w2w(
    started["operationId"], end_user_id=user["endUserId"],
    integrity_hash=started["integrityHash"], nonce=started["nonce"], otp_code=otp,
    idempotency_key=persisted_complete_key,
)
```

Every call is checked against one route table, `WALLET_ROUTES`: an unknown field or filter, a missing required field, an amount that is not a minor-unit digit string (`"12550"`, never `125.5` or `12550`), or a missing `Idempotency-Key` on a route that requires one raises `ConfigurationError` before anything is sent. The `complete_*` calls put `operationId` into the body themselves. Lists return a `Page`; `iterate()` follows the cursor. `qr.image(qr_id, format="png", scale=4)` returns the image as `BinaryResponse`. Bulk payouts are maker-checker: the approving key must differ from the creating key.

### Basket

`payments.request()` and `payments.collect()` require `basket_items`: what the buyer pays for, line by line. `qr.create()` requires it on a `MERCHANT_DYNAMIC` QR (kept with the QR and copied to the payment) and refuses it on the other QR types. An item is a mapping with the card basket item fields (`id`, `name`, `price`, `category1`, `itemType`, optional `category2`, `productCategory`) plus optional wallet fields: `quantity` (decimal string, at most 3 fraction digits), `unit` (`WalletBasketUnit`), `unitPrice`, `discountAmount`, `vatRate`, `vatAmount`, `sku`, `barcode`, `description`, `imageUrl`, `productUrl` (https). `price` is the line total in minor units, and the prices add up to `amount`; shipping is an item too. With `unitPrice`, `price` = `unitPrice` × `quantity` − `discountAmount`. At most 200 items. `order_description` (at most 140 characters) is the order title on the buyer's approval screen, receipt and operation lists.

```python
from lunixi.wallet import WalletBasketUnit

wallet.payments.request(
    buyer_wallet_no=buyer_wallet_no, amount="9900", currency="TRY", payment_purpose="ORDER",
    order_ref=order_ref, order_description="2 items — Coffee, Shipping",
    basket_items=[
        {"id": "COFFEE-250", "name": "Filter Coffee 250 g", "price": "8900", "category1": "Food",
         "itemType": "PHYSICAL", "quantity": "2", "unitPrice": "4450"},
        {"id": "SHIPPING", "name": "Shipping", "price": "1000", "category1": "Shipping",
         "itemType": "VIRTUAL", "unit": WalletBasketUnit.SERVICE},
    ],
    idempotency_key=persisted_payment_key,
)
```

The client checks the fields, formats and total before sending (`ConfigurationError`). The gateway answers a basket error with 400 and books nothing (`WalletBasketErrorCode`: `REQUIRED`, `INVALID`, `TOTAL_MISMATCH`, `TOO_LARGE`). `payments.get()` and `operations.get()` return the basket on `operation`: `basketItems` (each with `lineNo`), `orderDescription`, `basketItemCount`, `basketDigest` (all `None` without a basket); lists carry `orderDescription` and `basketItemCount`. The `wallet.payment.*` webhooks carry the basket; above 32 KB only the summary with `basketTruncated: true` (read the items with `payments.get()`).

### Fee rules

Fee rules: quote with the customer (`endUserId`, and `rail` / `recipientType` / `merchantEndUserId` when the rule depends on them) and show the fee with its reason: `appliedRuleName` (the name you gave the rule in the panel, customer-facing), `resultKind` and the remaining free allowance (`allowance`: `unit`, `period`, `limit`, `remaining`). Send the quote's `feeQuoteToken` back when starting the operation: if the fee changed before the customer confirmed (a rule or schedule changed, the allowance was used, or the token is older than 10 minutes), the gateway refuses the start (400 `WALLET_VALIDATION` "… re-quote required", or `WALLET_INTEGRITY_INVALID` for an altered token) and no money moves. Quote again, show the new fee and ask the customer to confirm again with a new key; never retry silently. Operations carry `initiationChannel`, `feeRuleName` and `feeResultKind`.

Card spending quote (`operationType` `CARD_AUTH`): send the optional `merchantCode` (the merchant's 4-digit category code), `spendRegion` (`DOMESTIC`, `INTERNATIONAL`) and `cardEntryMode` (`CONTACTLESS`, `CHIP`, `ECOMMERCE`, `OTHER`) to get the fee a real card spend would be charged. A field you leave out counts as not provided with the spend: a fee rule that looks at it does not apply. With any other `operationType` the gateway refuses these fields (400 `WALLET_VALIDATION`). Values: `WalletFeeSpendRegion`, `WalletFeeCardEntryMode`.

Card top-up quote (`operationType` `TOPUP_CARD`): the card is charged the amount, and the fee and its tax come out of the money added to the wallet. When fee + tax is not less than the amount the quote carries `amountTooLow: true`, and starting that top-up is refused before the card is charged (422 `WALLET_TOPUP_AMOUNT_TOO_LOW`, `WalletFeeErrorCode.TOPUP_AMOUNT_TOO_LOW`): ask the customer for a higher amount. `amountTooLow` is `false` for every other movement; a gateway that does not send it yet means `false`.

```python
from lunixi.errors import ApiError
from lunixi.wallet import WalletFeeOperationType, WalletFeeRail, is_wallet_fee_requote_error

quote = wallet.fees.quote(
    program_id=program_id, operation_type=WalletFeeOperationType.W2IBAN_WITHDRAW,
    currency="TRY", amount="50000", end_user_id=end_user_id, rail=WalletFeeRail.FAST,
)
# show feeAmount + taxTotal, appliedRuleName, allowance
try:
    wallet.transfers.initiate_w2_iban({**iban_transfer, "feeQuoteToken": quote["feeQuoteToken"]},
                                      idempotency_key=init_key)
except ApiError as error:
    if not is_wallet_fee_requote_error(error):
        raise
    # the fee changed: quote again, show the new fee, ask again (new key)

# what a card spend would cost (card spending only)
card_quote = wallet.fees.quote(
    program_id=program_id, operation_type=WalletFeeOperationType.CARD_AUTH,
    currency="TRY", amount="50000", end_user_id=end_user_id,
    merchant_code="5411", spend_region="INTERNATIONAL", card_entry_mode="CONTACTLESS",
)
```


### Customer session on your site (merchant-vouched)

Your customers can use their wallet on your site without a separate wallet login. Your signature stands in for the password on first activation, never for the code: the session opens only when the customer types the code sent to the e-mail address you pinned when you created them. The key needs `wallet:program:read`, `wallet:enduser:read`, `wallet:enduser:manage` and `wallet:customer-session:create`; a missing one is always 403 `auth.permission.forbidden`. Do not give this key money permissions: the customer's money moves only through the session.

1. Create the end user with `customer_contact={"email": ...}` (requires `external_customer_id` and `account_type="PERSONAL"`). The address is pinned: another one later is 409 `WALLET_CUSTOMER_CONTACT_PINNED`. When the answer's `enrollment.status` is `LINKED_EXISTING`, the customer already had a verified wallet identity with this phone: codes go to that identity's own address and `start()` needs their wallet `password`.
2. `start()` sends the code; the platform picks the channel (EMAIL or SMS). An ACTIVE customer also sends `password`.
3. `complete()` with the code (and `new_password` on first activation, when `passwordSetupRequired` is true) returns the tokens; store them.
4. Call the customer's portal routes through `client.wallet().portal()`.

```python
target = {
    "program_id": program_id,
    "external_customer_id": str(user.id),
    "client_instance_id": installation_id,   # stable per installation: [A-Za-z0-9._:-], 8-128
}
sessions = client.wallet().customer_sessions
challenge = sessions.start(
    **target, client_label="Mağaza: example.com", locale="tr",
    idempotency_key=f"ms-start-{user.id}-{attempt_id}",
    end_user_ip=request_ip,                  # optional signal
)
tokens = sessions.complete(
    **target, challenge_id=challenge["challengeId"], code=code,
    new_password=new_password,               # only when challenge["passwordSetupRequired"]
)

portal = client.wallet().portal(f"{program_id}:{user.id}", token_store)
portal.save_session(tokens)
balances = portal.get_balances()
```

Every portal call carries `Authorization: Bearer <accessToken>` and your Ed25519 signature; a token copied out of your database is useless without your private key. The access token is refreshed before it expires (and once after a 401 `AUTH_CUSTOMER_SESSION_INVALID`), one refresh at a time per customer: a refresh token sent twice revokes the whole session (`AUTH_REFRESH_REUSED`).

`token_store` implements `get(customer_key)`, `set(customer_key, record)` and `delete(customer_key)`; `record` is `{"accessToken", "refreshToken", "sessionId", "expiresAt", "refreshExpiresAt"}` (epoch seconds; the same keys as the other Lunixi SDKs). Encrypt it at rest. When more than one process shares the store (several workers), also implement `with_lock(customer_key, work)` so two processes never refresh the same session at once. `InMemoryWalletCustomerTokenStore` is for tests and single-process servers.

Money moves in two steps; when the operation asks for a step-up, the customer confirms it with their wallet password and a code bound to that operation:

```python
started = portal.initiate_w2w(
    source_wallet_account_id=account_id, destination_wallet_no="5810763412",
    amount="12550", currency="TRY", idempotency_key=f"w2w-{transfer_id}",
)
trusted = None
if started.get("stepUpRequired"):
    step_up_attempt = f"su_{transfer_id}"
    step_up = portal.start_operation_step_up(
        started["operationId"], password=password, idempotency_key=step_up_attempt
    )
    trusted = portal.verify_operation_step_up(
        started["operationId"], challenge_id=step_up["otpChallengeId"], code=code
    )["trustedActionToken"]
portal.complete_w2w(
    started["operationId"], integrity_hash=started["integrityHash"], nonce=started["nonce"],
    trusted_action_token=trusted, idempotency_key=f"w2w-complete-{transfer_id}",
)
```

Errors: `WalletCustomerSessionExpiredError` and `WalletCustomerRefreshReusedError` have `session_ended=True` (the stored tokens are deleted; start a new session), `WalletCustomerSessionBindingError` means the call was signed by another key than the one that opened the session, `WalletCustomerSessionNotIssuedError` (503 on `complete`) means the code was consumed without a session: start again. `WalletCustomerUpstreamError` (502 `AUTH_UPSTREAM_ERROR`) is a service error: the SDK sends the customer session calls once and does not retry it; repeat the same call a little later without changing it. A password policy refusal of `new_password` (422, `WALLET_CUSTOMER_PASSWORD_POLICY_CODES`) does not consume the code: ask for another password and complete again. Every code the routes return is in `WalletCustomerSessionErrorCode`.

Revoke an installation's access with `sessions.revoke(**target, reason=...)` when the user is deleted, the wallet is detached or the user's e-mail or password changes — not on logout (`portal.forget_session()` only deletes your stored tokens). It is idempotent: on `WalletCustomerRevokeIncompleteError` send the same call again.

Before the platform sends codes by SMS, the customer's phone must be verified: `portal.start_phone_verification(locale="tr")` sends an SMS code (or answers `phoneVerified: true` when it already is) and `portal.complete_phone_verification(challenge_id=..., code=...)` confirms it.

The customer can change the wallet's e-mail address (where the codes go) with the wallet password and a code to each address. Completion ends the customer's sessions: the stored tokens are deleted and the customer signs in again.

```python
change = portal.start_email_change(
    new_email=new_email,
    password=password,
    locale="tr",
    idempotency_key=f"email-change-{user.id}-{attempt}",  # required, 16-64 of [A-Za-z0-9_-]
)
# code sent to the current address (change["destinationMasked"])
portal.verify_current_email_change(change["changeId"], code=current_code)
# code sent to the new address
done = portal.complete_email_change(change["changeId"], code=new_code)
# done["reauthRequired"] is True -> portal.has_session() is False; start a new session
```

`resend_email_change(change_id)` sends the current phase's code again and `get_email_change(change_id)` reads the request. Only the session that started the change can continue it.

Pass the customer's IP when you create the portal client for a request; it is sent on every portal call as `X-Lunixi-End-User-Ip` (a signal for 3-D Secure and fraud checks, not signed):

```python
portal = client.wallet().portal(customer_key, token_store, end_user_ip=request.remote_addr)
```

## Bank accounts, transfers and currency exchange

`client.bank_connect()` reads your connected bank accounts (connections are set up in the dashboard). Every call is signed; the key's environment decides whether TEST or LIVE accounts are read.

```python
from datetime import datetime, timezone

bank = client.bank_connect()
page = bank.list_transactions(
    account_id=[account_id], booked_from=datetime(2026, 11, 1, tzinfo=timezone.utc),
    direction="CREDIT", min_amount_minor="10000", limit=50,
)
for transaction in bank.iterate_transactions(account_id=account_id):
    ...
```

Filters are checked locally: known names only, value sets (`BankConnectionStatus`, `BankTransactionDirection`, `BankTransactionType` …), `limit` 1–100, at most 100 account ids, canonical minor-unit amount strings with `min_amount_minor` ≤ `max_amount_minor`, `booked_to` only together with `booked_from`, and a window of at most 92 days. `request_sync(account_id)` asks for a fresh read; new transactions arrive by the `bank_account.transaction.received` webhook.

Outgoing transfers and currency exchange need the `bank-connect:transfer` scope and a key with an IP allowlist:

```python
transfer = bank.transfers.create(
    account_id=account_id, receiver_iban="TR330006100519786457841326",
    receiver_name="Test Receiver", amount_minor="150075",
    idempotency_key=persisted_payout_id,
)
quote = bank.fx.create_quote(
    source_account_id=try_account_id, target_account_id=usd_account_id,
    target_amount_minor="10000",
)
order = bank.fx.create_order(quote_id=quote["id"], idempotency_key=persisted_fx_key)
```

`create()` and `create_order()` check your `idempotency_key` (8–200 printable ASCII) or generate a UUID v4 when you leave it out; a network error or a 5xx is retried with the same key and body. Keep your own key to retry safely across processes. Webhooks: `BankConnectEvents` and `BankTransferEvents` (`bank_transfer.*`, not the `payment.bank_transfer.*` events of a payment); read a verified event with `BankAccountTransactionReceived.from_event(event)` or `BankTransferWebhookData.from_event(event)`.

## Sanctions screening

`client.sanction()` screens names, wallets, accounts and transactions, runs entity intelligence and ongoing monitoring. These calls use the access token (no request signature).

```python
from lunixi import is_clear_screening

result = client.sanction().screen_name(
    name="Test Person", subject_type="person", mode="sanctions_pep",
    customer_reference="customer-42",
)
if not is_clear_screening(result):
    hold_for_review()
```

Screening returns matches, not verdicts. `is_clear_screening()` is true only when there is no match or hit, no blocking flag or decision, and — where coverage is reported — `coverageStatus` is `COMPLETE`; a `PARTIAL` or `DEGRADED` screening is never clear. A screening that could not run raises (HTTP 503, or a 2xx answer whose `status` is not `success`); it never comes back as an empty result. Bodies and filters are checked against `SANCTION_ROUTES`: unknown or missing fields, an empty "at least one of" group, nested row fields and values outside `SANCTION_VALUE_SETS` raise `ConfigurationError`.

Country risk: `screen_name()` also takes `nationality`, `residence_country` (a person) and `registration_country` (an organization), ISO 3166-1 alpha-2, compared only with the country risk lists (`SanctionJurisdictionListCode`) and never read by name matching. The answer's `jurisdictionRisk` holds `ruleVersion`, `status`, `subjectCountries`, `matches`, `lists`, `effect` and `decisionRaised`. A country on the FATF call-for-action list turns an `allow` into a `review` (`REVIEW_HIGH_RISK_JURISDICTION`); the FATF increased-monitoring list and the EU high-risk third countries are information only; a country never blocks. A field that does not apply to the subject type, or an invalid code, is refused with 400 `sanction.screen_name.failed` (`details.issues[].code`: `FIELD_NOT_APPLICABLE_FOR_SUBJECT_TYPE`, `NATIONALITY_INVALID`, `RESIDENCE_COUNTRY_INVALID`, `REGISTRATION_COUNTRY_INVALID`). Bulk rows and column mapping take the same three fields.

```python
from lunixi.sanction import SanctionWebsiteMatchType

site = client.sanction().screen_website(
    website="https://www.example.com/path", customer_reference="customer-42", idempotency_key="site-check-customer-42"
)
# site["domain"]: the compared host; site["hits"][i]["matchType"]: EXACT_HOST or PARENT_DOMAIN;
# site["decision"]: review or allow (never a block)
```

Webhook `SanctionEvents.MONITORING_JURISDICTION_RISK_FOUND` (`sanction.monitoring.jurisdiction_risk_found`): a monitored subject's country entered the FATF call-for-action list.

`screen_name()`, `screen_wallet()`, `screen_website()`, `screen_account()`, `screen_transaction()` and `screen_public_procurement_ban()` take an optional `idempotency_key=`, sent as the `Idempotency-Key` header (8–120 printable ASCII characters without spaces; otherwise 400 `sanction.idempotency_key.invalid`); without it no header is sent. A bulk row read with `get_batch_result_row()` may carry `jurisdictionRisk` (`field`, `country`, `listCode`, `listName`, `effect`, `listDate`); the rows of `list_batch_results()` do not.

## Insurance

`client.insurance()` offers insurance for basket items, turns a quote into an order, follows its policies and documents, and submits leads for types sold by request only. Every call is signed.

```python
from datetime import datetime, timezone

from lunixi import InsuranceClient

insurance = client.insurance()
quote = insurance.create_quote(
    insurance_type="TICKET_CANCELLATION", currency="TRY", context={"items": basket_items},
)
option = quote["options"][0]
order = insurance.create_order(
    quote_id=option["quoteId"],
    consent=InsuranceClient.consent_from_quote(option, datetime.now(timezone.utc)),
    idempotency_key=persisted_order_key,
)
premium_item = InsuranceClient.premium_basket_item(order, name="Insurance", category1="Insurance")
```

The basket of a quote is either a payment's recorded basket (`payment_intent_id`) or the items you will send in the payment (`context`), never both; send neither for a type sold without a basket item. `create_order`, `confirm_payment`, `issue_policy`, `cancel_order`, `refund_premium` and `create_lead` require an `idempotency_key` of 8–200 printable ASCII characters; `create_quote` and `bind_payment` take one optionally. The type objects (`insured`, `tickets` …) are sent as given: the gateway validates them and answers 422 `insurance.validation.invalid` with every field error at once. Policy documents, receipts and certificates come back as `BinaryResponse` (PDF); `export_reconciliation(from_=..., to=...)` returns the CSV with `truncated`, `next_cursor` and `aborted`. Read verified webhooks with `InsuranceWebhookData.from_event(event)` (order events) and `InsuranceLeadWebhookData.from_event(event)` (lead events).

## Subscriptions

`client.subscriptions()` covers `/api/v1/subscriptions/*`: subscriptions plus the sub-clients `plans`, `customers`, `cards`, `invoices`, `portal`, `products`, `features`, `addons` and `usage`. Calls carry the access token (no request signature). Fields may be passed as a mapping or as keyword arguments, in camelCase or snake_case.

```python
from lunixi import SubscriptionCollectionMethod, is_subscription_active

subscriptions = client.subscriptions()
customer = subscriptions.customers.upsert(external_id="user-42", email="ada@example.com")
plan = subscriptions.plans.create(
    product_id="prod_1", code="pro-monthly", name="Pro", price="9900", currency="TRY",
    billing={"frequency": "MONTHLY", "interval": 1}, trial_period_days=14,
)
# The card comes from the checkout SDK's token; a card number is never sent.
card = subscriptions.cards.add(
    customer_id=customer["id"], payment_method_token="pm_tok_1", is_default=True,
)
subscription = subscriptions.create(
    customer_id=customer["id"], plan_id=plan["id"], payment_card_id=card["id"],
    collection_method=SubscriptionCollectionMethod.AUTO_CHARGE,
    idempotency_key="sub-user-42-pro",  # required: reuse it when retrying
)
if is_subscription_active(subscription):  # TRIALING, ACTIVE or PAST_DUE
    ...
subscriptions.change_plan(
    subscription["id"], new_plan_id="plan_team", behavior="NEXT_PERIOD",
    idempotency_key="chg-42-team",
)
subscriptions.cancel(subscription["id"], at_period_end=True, reason="customer request")
```

- `create()` requires an `idempotency_key` (or the request's `idempotencyKey`; both given, they must agree), sent in the header and the body. `plans.create`, `customers.upsert`, `cards.add`, `change_plan` and `invoices.retry_charge` accept one.
- Amounts (`price`, `priceSnapshotAmount`, `totalAmount`, `amountMinor` …) are minor-unit strings, checked in bodies, filters and answers (`"0"` is a free plan).
- Subscription, plan, customer, card and invoice lists return a `SubscriptionPage` (`next_page_token`, `page_size`); pass the token back as `page_token`, or use `iterate()`. Catalog, feature, add-on and portal-link lists return a `Page`.
- Customer portal: `portal.create_sdk_session(customer_id, origin, sdk_mode=...)` returns `portalToken`, `sessionProof`, `proofNonce` and `proofExpiresAt` for the browser portal SDK (`origin` must be allow-listed). `portal.create_portal_link()` returns a hosted link; `subscription_portal_url(link)` is the URL the customer opens. The link routes are under `/api/panel/v1/subscriptions/portal`, the only panel paths the client accepts.
- Webhooks: `SubscriptionEvents` (`subscription.*`, `invoice.*`, `card.*`), verified with `WebhookVerifier` like payment events.
- Every call is checked against `SUBSCRIPTION_ROUTES` before sending: an unknown field or filter, a missing one or an unknown value raises `ConfigurationError`.

## KYC and identity

`client.kyc()` creates and reads KYC, KYB and evidence sessions (`/api/v1/kyc/*`); `client.identity()` reads device and account-linking signals (`/api/v1/identity/*`). Both use the access token. The browser SDKs start with your publishable key; these clients are the server side.

```python
from lunixi import KycAssuranceDomain, KycSessionType, is_identity_device_shared, kyc_assurance_meets

created = client.kyc().create_session(
    subject_id="user-42", session_type=KycSessionType.KYC,
    external_customer_id="user-42",  # echoed on every kyc.* webhook
    jurisdiction="TR", idempotency_key="kyc-user-42-1",
)
# Hand created["session"]["sessionId"] to the browser SDK; the kyc.* webhook carries the result.

result = client.kyc().get_session(created["session"]["sessionId"])
achieved = (result.get("session") or {}).get("decision", {}).get("assuranceSnapshot", {}).get("achieved", {})
if kyc_assurance_meets(achieved.get(KycAssuranceDomain.IDENTITY), "SUBSTANTIAL"):
    ...  # identity gate passed

links = client.identity().account_links(trace_id_from_browser)
if is_identity_device_shared(links):
    ...  # a second account on this device: review
```

- `kyc().list_sessions()` takes only `limit` and `cursor` (`page_size` / `page_token` are read as the same); any other filter raises instead of silently returning every session. `iterate_sessions()` follows the cursor.
- `person` / `company` are sent as `customer` with `customerType`; `metadata` is sent as `evidenceContextJson`. `ttl_minutes` is 1 to 1440. A document image given to `upload_document()` never appears in an error message.
- No personal data comes back: status, decision, risk level and the achieved assurance per domain (`KycAssuranceDomain`). `kyc_assurance_meets(achieved, required)` compares on the ladder `NONE` / `NOT_PERFORMED` < `LOW` < `SUBSTANTIAL` < `HIGH`.
- `KycEvents` lists the `kyc.*`, `kyb.*`, `screening.*` and monitoring events. A rescreen or a screening match on an approved session must revoke access.
- Identity answers are signals (`riskFlags`, `reasonCodes`, probabilities, `identitySnapshot`), not an allow / review / block verdict; that is the fraud decision.
- `identity().analyze_sync()` / `analyze()` send a replay-protection `requestNonce` (`request_nonce=`, 1-200 characters); the SDK generates one per call when you give none (the server refuses a synchronous analysis without it, `identity.analysis.nonce_required`). A repeated attempt of the same call carries the same nonce and gets the stored result; a nonce reused with a different body is refused (`identity.analysis.nonce_reuse`).

### Agents calling your API or MCP tools

When an AI agent calls your API or a tool of your own MCP server there is no browser. `client.identity().agents.verify()` checks the agent's HTTP message signature that reached your server and, optionally, an agent mandate: what the customer allowed the agent to do. The answer is evidence; your own rule decides. Both surfaces take an API key only.

```python
# Once: the customer allows an agent to pay up to TRY 500 per payment, TRY 2,000 in total.
mandate = client.identity().agent_mandates.create(
    subject={"type": "account", "id": "customer-42"},  # your customer id, stored as a keyed hash
    agent={"issuerId": "agent.example"},  # the publisher's agent
    limits={"perTransactionMax": "50000", "totalMax": "200000", "currency": "TRY"},
    valid_until="2027-01-08T00:00:00Z",
)

# Per call: forward the signature headers exactly as received.
evidence = client.identity().agents.verify(
    agent_proof={"httpSignature": {
        "signature": signature, "signatureInput": signature_input, "signatureAgent": signature_agent,
        "method": "POST", "authority": "shop.example.com", "path": "/mcp",
    }},
    surface="mcp",
    idempotency_key="order-42-attempt-1",
    mandate_id=mandate["id"], amount="12500", currency="TRY", subject_ref="customer-42",
    consume=True,
)
# evidence["agent"]["classification"]: verified_agent, verification_failed, none, ...
```

- Only an HTTP message signature is accepted as proof; `agentProof.botTrust` is refused before sending. An agent that cannot be verified is an answer (`verification_failed` or `none`), not an exception.
- The idempotency key is a body field (`idempotencyKey`, 8-128 characters), not a header. The same key returns the first answer (`replayed: true`) and never debits a mandate twice; the same key with another request is 409 `identity.agent_verify.idempotency_conflict`.
- Amounts and limits are minor-unit strings (`"12500"`); `mandate_id` needs `amount` unless `action` is given, and `amount` goes with `currency`.
- `proof.token` and the mandate's `documentJws` are returned only when `proof.verifiable` / `documentVerifiable` is true.
- Mandates: `agent_mandates.get(mandate_id)`, `list(status=..., limit=..., cursor=...)` (a `Page`), `iterate()`, `revoke(mandate_id, reason=...)`. A mandate that is not found (or not yours) answers HTTP 404 and raises `ApiError` with `status_code` 404 and code `IdentityAgentErrorCode.MANDATE_NOT_FOUND`.

#### Action scope and two-step reservation

A mandate can name what the agent may do (`actions`, codes of the action catalog such as `transfer.fast` or your own `custom:<name>`), which tools it may call (`tools`), on which host (`audience`), how much per time window (`velocity`) and above which amount the user must confirm (`confirmationAbove`). A mandate without these fields behaves as before.

With `reserve=True`, `agents.verify()` holds the amount instead of debiting it. Run your tool, then confirm the hold with `commit_reservation()`, or give it back with `release_reservation()` when the tool failed or your own rule refused. A hold that is neither confirmed nor released is given back when it expires.

```python
from lunixi.identity import arguments_digest

mandate = client.identity().agent_mandates.create(
    subject={"type": "account", "id": "customer-001"},
    agent={"issuerId": "agent.example"},
    limits={"perTransactionMax": "50000", "totalMax": "200000", "currency": "TRY"},
    valid_until="2027-01-08T00:00:00Z",
    actions=[
        {"code": "transfer.fast", "limits": {"perTransactionMax": "25000",
                                             "allowList": {"recipientRefs": ["TR000000000000000000000001"]}}},
        {"code": "account.transactions_read", "limits": {"dataScope": {"lookbackDays": 90}}},
    ],
    tools=["create_transfer", "read_transactions"],
    velocity=[{"windowSeconds": 86400, "maxAmount": "100000", "maxCount": 10}],
    confirmation_above="20000",
)

# Per tool call: bind the hold to the exact arguments.
args = {"amount": "12500", "currency": "TRY", "recipient": "TR000000000000000000000001"}
digest = arguments_digest(args)                     # "sha256:..."
agents = client.identity().agents
evidence = agents.verify(
    agent_proof={"httpSignature": http_signature}, surface="mcp", idempotency_key="transfer-001-verify",
    mandate_id=mandate["id"], amount=args["amount"], currency=args["currency"], subject_ref="customer-001",
    action="transfer.fast", arguments_digest=digest,
    context={"toolName": "create_transfer", "recipientRef": args["recipient"]},
    reserve=True, reserve_ttl_seconds=120,
)
hold = evidence.get("mandateReservation") or {}    # performed, outcome, reservationId, expiresAt, ...
# "performed" only says the mandate was asked: the amount is held when "outcome" is "allowed".
held = hold.get("performed") is True and hold.get("outcome") == "allowed"

# Your own rule decides; the evidence never starts or stops a payment.
if held:
    if not my_rule_allows(evidence):
        agents.release_reservation(hold["reservationId"], idempotency_key="transfer-001-release")
    else:
        try:
            create_transfer(args)
        except Exception:
            agents.release_reservation(hold["reservationId"], idempotency_key="transfer-001-release")
            raise
        agents.commit_reservation(hold["reservationId"], amount=args["amount"],
                                  arguments_digest=digest, idempotency_key="transfer-001-commit")
```

- `reserve` and `consume` cannot both be true; `reserve_ttl_seconds` (10-900, default 300) only with `reserve=True`. `context` also accepts `accountRef`, `lookbackDays` (0-3660), `instrumentRef` and `institutionRef`.
- `commit_reservation()` needs the same `amount` and `argumentsDigest` as the hold. A hold that can no longer be confirmed or released is an answer (`applied: False` with `outcome`), not an exception. A reservation that is not found answers HTTP 404 (`IdentityAgentErrorCode.RESERVATION_NOT_FOUND`).
- `arguments_digest(value)` is SHA-256 over canonical JSON (RFC 8785) of the value. Numbers must be whole and within ±9007199254740991 (a float such as `1.0` counts as the integer `1`; `True` / `False` stay booleans): pass amounts and decimals as strings, a fraction or a `Decimal` raises `ConfigurationError`.
- `IDENTITY_AGENT_ACTIONS` lists the 70 action codes of catalog version `IDENTITY_AGENT_ACTION_CATALOG_VERSION` (1), grouped by `IDENTITY_AGENT_ACTION_FAMILIES`. Codes outside the list are accepted; give their `attributes` (`nature`, `limitForms`, `risk`, `reversible`) in the mandate, otherwise the most cautious ones apply.

#### Request body bound to the signature

When the agent's signature covers `content-digest`, forward the request's `Content-Digest` header and the digest of the body you received; the body itself is never sent.

```python
from lunixi.identity import content_digest

raw_body = request.get_data()                      # exactly as received, before parsing
evidence = client.identity().agents.verify(
    agent_proof={"httpSignature": {
        "signature": signature, "signatureInput": signature_input, "signatureAgent": signature_agent,
        "method": "POST", "authority": "shop.example.com", "path": "/mcp",
        "contentDigest": request.headers["Content-Digest"],   # the header, as received
        "bodyDigest": content_digest(raw_body),               # "sha-256=:...:"
    }},
    surface="mcp",
    idempotency_key="order-42-attempt-1",
)
# evidence["bodyBound"]: True when the agent's signature covers this exact body.
```

`content_digest(body)` hashes a `str` as UTF-8 and `bytes` / `bytearray` / `memoryview` as they are (`sha-256` by default, `"sha-512"` as the second argument); anything else raises `ConfigurationError`. When the body does not match, `agent.reasonCodes` carries one of `IDENTITY_AGENT_CONTENT_DIGEST_REASON_CODES`.

#### User confirmation with a passkey

A mandate can ask for the user's own confirmation (`requiresConfirmation` on an action, `confirmationAbove`). The user confirms with a passkey on your domain; Lunixi verifies the assertion against the public key you registered.

```python
# 1. Once per passkey: after the user created a passkey on your page, register its public key.
client.identity().agent_confirmation_keys.register(
    subject={"type": "account", "id": "customer-001"},
    credential_id=credential_id,       # the passkey's rawId, base64url
    public_key=public_jwk,             # e.g. {"kty": "EC", "crv": "P-256", "x": ..., "y": ...}
    algorithm="ES256",                 # ES256 | RS256 | EdDSA
    rp_id="shop.example.com",          # one of your registered domains
)

# 2. A hold that needs the user's confirmation: a single-use challenge (5 minutes).
#    recipient_display is optional: the recipient as you show it, masked by you (at most 6 digits).
from lunixi.identity import verify_confirmation_challenge

challenge = client.identity().agents.create_reservation_confirmation_challenge(
    reservation_id, recipient_display="TR** **** **** **** **** **26"
)
if not verify_confirmation_challenge(challenge) or challenge["context"]["reservationId"] != reservation_id:
    raise RuntimeError("unexpected challenge")

# 3. Your page FIRST shows challenge["statement"] exactly as returned
#    (action, amount, currency, recipient, agentPublisher), THEN runs the passkey prompt
#    (navigator.credentials.get) with challenge["challenge"] and posts the assertion back
#    (rawId, clientDataJSON, authenticatorData, signature; base64url).

# 4. Confirm the hold with the assertion BEFORE your tool runs. The hold stays open.
agents = client.identity().agents
confirmed = agents.confirm_reservation(
    reservation_id,
    idempotency_key="transfer-001-confirm",
    confirmation={
        "type": "webauthn", "challengeId": challenge["challengeId"],
        "credentialId": assertion["rawId"], "clientDataJSON": assertion["clientDataJSON"],
        "authenticatorData": assertion["authenticatorData"], "signature": assertion["signature"],
    },
)
if confirmed["outcome"] != "confirmed":           # confirmation_invalid (confirmed["confirmationReason"]), reservation_expired, ...
    agents.release_reservation(reservation_id, idempotency_key="transfer-001-release")
else:
    # 5. Your tool, then commit (no assertion needed any more); release when the tool fails.
    try:
        create_transfer(args)
    except Exception:
        agents.release_reservation(reservation_id, idempotency_key="transfer-001-release")
        raise
    agents.commit_reservation(reservation_id, amount="12500", arguments_digest=digest,
                              idempotency_key="transfer-001-commit")
```

- The challenge is derived from the hold: `challenge = base64url(SHA-256(serverNonce bytes || contextDigest bytes))`, `contextDigest` = SHA-256 of the canonical JSON of `context` (mandate, hold, action, amount, currency, recipient hash, arguments digest, agent publisher, agent key, expiry). `verify_confirmation_challenge(answer)` recomputes both and compares them in constant time; compare `context` with your own call as well. `statement` carries `recipient` only when you sent `recipient_display` (not stored by Lunixi); a display with more than 6 digits is refused before sending.
- `confirm_reservation()` answers `confirmed` (`userConfirmed: True`; a hold confirmed before answers `confirmed` with `applied: False`), `confirmation_invalid` with `confirmationReason` (see `IDENTITY_AGENT_CONFIRMATION_REASON_CODES`), `reservation_expired`, `reservation_committed` or `reservation_released`; the hold stays open and can still be released (the amount comes back). Every step answer (confirm, commit, release) carries `userConfirmed`.
- A commit of a hold that asks for confirmation and was not confirmed answers `confirmation_required` and the hold stays open; `commit_reservation()` also still accepts `confirmation` directly (verified at commit, after your tool ran). A one-step debit (`consume`) of such a mandate is refused with `confirmation_required`. `agent.mandate.userConfirmed` in the verification evidence is true when the mandate itself was confirmed with a passkey.
- A mandate can be confirmed when it is created: `agent_mandates.create_confirmation_challenge(body)` with the exact body you are about to send, then `agent_mandates.create({**body, "confirmation": ...})`. A confirmation that is not accepted raises `ApiError` 400 `IdentityAgentErrorCode.MANDATE_CONFIRMATION_INVALID`. The mandate then reads `userConfirmation: {"method": "passkey", "confirmed": True, "confirmedAt": ..., "credentialIdHash": ...}`.
- `agent_confirmation_keys.list(subject=..., status=..., limit=..., cursor=...)` (the customer id travels in the body) and `revoke(key_id)`. Lunixi does not check attestation.
- `agent_mandates.list_reservations(mandate_id, status=..., limit=..., cursor=...)` lists the holds of a mandate with their state.
- A mandate is granted to the publisher's agent (`agent.issuerId`); `agent.actorId` is not accepted on creation (refused before sending; the server refuses it too). A mandate created earlier with an actor still shows `agent.actorId` and refuses a call that does not present that actor (`agent_mismatch`). After a customer's data is erased, a mandate's `subject.hash` is `None` and `subjectErasedAt` is set.

#### Integrity, binding on commit and transaction receipts

A mandate can ask that the agent's signature covers the request body: the mandate is then neither debited nor held for an agent call whose body is not bound to the signature (mandate reason `body_not_bound`). `requireBodyBound` on an action overrides the mandate's value.

```python
identity = client.identity()
identity.agent_mandates.create({
    "subject": {"type": "account", "id": "customer-001"},
    "agent": {"issuerId": "agent.example"},
    "limits": {"perTransactionMax": "50000", "totalMax": "200000", "currency": "TRY"},
    "validUntil": "2027-01-08T00:00:00Z",
    "integrity": {"requireBodyBound": True},
    "actions": [{"code": "transfer.fast"}, {"code": "account.balance_read", "requireBodyBound": False}],
})

# Commit: what you send is compared with the hold the user confirmed.
step = identity.agents.commit_reservation(
    reservation_id, amount="12500", arguments_digest=digest, idempotency_key="transfer-001-commit",
    currency="TRY", action="transfer.fast", recipient_ref="beneficiary-42", agent_key_id="agent-key-2026-01",
)
# step["outcome"]: committed, or currency_mismatch | action_mismatch | recipient_mismatch | agent_key_mismatch

receipt = identity.agents.get_reservation_receipt(reservation_id)
# reservationId, mandateId, receipt, receiptDigest, signingAlg, verifiable, receiptJws?, signingKid?, createdAt
```

- Commit binding fields are optional and checked only when sent; `recipientRef` is hashed by the server and never stored. A mismatch leaves the hold open.
- The `strict` agent policy denies a money movement or commitment by a verified agent whose signature does not cover the body (`body_not_bound`).
- The receipt holds the agent verification, the hold, the user's confirmation and the commit time, never a raw signature, recipient or credential; `receiptJws` only when `verifiable` is true. A hold that is not found raises `ApiError` 404 `RESERVATION_NOT_FOUND`; one without a receipt `IdentityAgentErrorCode.RECEIPT_NOT_FOUND`.

#### Agent policy and verification records

If you chose an agent policy in the panel (`strict`, `balanced` or `observe`), `agents.verify()` answers `recommendation` (`decision` `allow`, `deny` or `require_confirmation`, `reasonCodes`, `policy`, `policyVersion`; under `observe` the decision is always `allow` and `wouldDecide` says what `strict` would recommend). It is advice about this agent call: it never starts or stops a payment, it is not a fraud decision, and Lunixi does not act on it (a hold made by the call stays held until you commit or release it). Your own rule decides.

```python
agents = client.identity().agents
policy = agents.get_policy()              # {"policy": None | {...}, "history": [...]}; read only
page = agents.list_verifications(recommendation="deny", created_from="2026-12-01T00:00:00Z", limit=50)
record = agents.get_verification(page.items[0]["verificationId"])
```

`list_verifications()` filters: `classification`, `mandate_id`, `action`, `recommendation`, `session_id`, `created_from`, `created_to` (inclusive), `limit` (1-100), `cursor`. A record holds ids, the classification, reason codes and the mandate, hold and recommendation outcomes, never signature headers or customer references. A record that is not yours raises `ApiError` 404 `IdentityAgentErrorCode.VERIFICATION_NOT_FOUND`.

#### Agent sessions

An agent can log in to your site with the customer's mandate instead of the customer's password. `agents.open_session()` verifies the agent's signature of its login request, debits one `auth.login` from the mandate and opens a short-lived session bound to the mandate, the customer and the agent (publisher and signing key). The mandate must be of action catalog version 2 and allow `auth.login` (`auth.token_refresh` for refresh); mandates created before version 2 answer `catalog_version_unsupported`. At most 10 sessions are open per mandate (`session_limit`). Whether to let the agent in is your decision: the answer is evidence.

```python
agents = client.identity().agents

# 1. Login: the agent signed its request to your login endpoint.
opening = agents.open_session(
    agent_proof={"httpSignature": {
        "signature": signature, "signatureInput": signature_input, "signatureAgent": signature_agent,
        "method": "POST", "authority": "shop.example.com", "path": "/agent/login",
    }},
    surface="api",
    mandate_id="3b2e8f4a-1c5d-4e7f-9a0b-c1d2e3f4a5b6",  # a mandate that allows auth.login
    subject_ref="customer-42",
    idempotency_key="login-customer-42-0001",
    ttl_seconds=900,  # 60-86400, never past the mandate's validity
    idle_timeout_seconds=300,  # 60-3600
)
session = opening["session"]
if session.get("opened") is not True:
    return refuse_login(session.get("reason"))  # session_limit, catalog_version_unsupported, agent_not_verified, ...
# The token (ags_...) is returned ONCE. It stays on the server side: keep the
# session in your server-side store and hand the token to the agent only in the
# body of your login response. Never log it, never put it in a URL.
session_store.save("customer-42", {"sessionId": session["id"], "expiresAt": session["expiresAt"]})
respond_to_agent({"sessionToken": session["token"], "expiresAt": session["expiresAt"]})

# 2. Every agent call: the agent presents the token; verify it with the call's signature.
evidence = agents.verify(
    agent_proof={"httpSignature": call_signature},
    idempotency_key="balance-customer-42-0007",
    surface="api",
    mandate_id="3b2e8f4a-1c5d-4e7f-9a0b-c1d2e3f4a5b6",
    subject_ref="customer-42",
    action="account.balance_read",
    consume=True,
    session_token=presented_token,
)
checked = evidence.get("session") or {}
if checked.get("status") != "active" or checked.get("binding") != "matched":
    return refuse_call()  # ended, expired, not_found, or another agent holds the token
# (Without a mandate check: agents.introspect_session(session_token=..., agent_proof=...) answers the same session state.)

# 3. Logout.
agents.end_session(session["id"], end_reason="logout")
```

- `introspect_session(session_token=..., agent_proof=...)` answers `session` (`status` `active` | `ended` | `expired` | `not_found`, `id`, `mandateId`, `expiresAt`, `idleExpiresAt`, `endReason`?, `binding`?). `binding` (`matched`, `issuer_mismatch`, `key_mismatch`, `proof_failed`, `proof_missing`) is present only with `agent_proof`. An unknown token and another merchant's token both answer `not_found`. A valid use renews the idle timeout.
- `verify()` with `session_token` neither debits nor holds the mandate unless the session is active and was opened by the agent that signed the call (`skippedReason` `session_not_active` / `session_binding_mismatch`).
- `refresh_session(session_id, idempotency_key=..., ttl_seconds=...)` extends an active session (the token does not change); `refreshed: False` with `reason` is an answer, not an exception. `end_session(session_id, end_reason=...)` is idempotent (`ended: False` when already over); `end_reason` is `logout` (default) or `ended_by_merchant`. Revoking the mandate ends its sessions.
- `agent_mandates.list_sessions(mandate_id, status=..., limit=..., cursor=...)` lists the sessions of a mandate, newest first; a session view never carries the token. A session that is not found raises `ApiError` 404 `IdentityAgentErrorCode.SESSION_NOT_FOUND`.
- A malformed `session_token` is refused before sending with a `ConfigurationError` naming the field, never the value.

Constants (`lunixi.identity`): `IDENTITY_AGENT_SESSION_STATUSES`, `IDENTITY_AGENT_SESSION_LOOKUP_STATUSES`, `IDENTITY_AGENT_SESSION_END_REASONS`, `IDENTITY_AGENT_SESSION_REQUESTED_END_REASONS`, `IDENTITY_AGENT_SESSION_BINDINGS`; the `auth` family (`auth.login`, `auth.token_refresh`, `auth.logout`, `auth.signup`, `auth.password_reset`, `auth.session_list`) and the nature `access` are in action catalog version 2 (`IDENTITY_AGENT_ACTION_CATALOG_VERSION`).

#### One customer's mandates (`agent_mandates.search`)

`agent_mandates.search(subject_ref=..., status=..., issuer_id=..., limit=..., cursor=...)`
lists every mandate one customer granted (delegated mandates of the same customer
included), newest first, in the same page shape as `list`. The customer id travels in
the request body, never in a URL, and Lunixi does not store it.

```python
page = client.identity().agent_mandates.search(subject_ref="customer-001", status="active", limit=50)
for mandate in page.items:
    print(mandate["id"], mandate["agent"]["issuerId"])
# next page: the same request with cursor=page.next_cursor while page.has_more
```

#### Revoking all mandates and the emergency stop

`agent_mandates.revoke_all` revokes every mandate of one customer (`subjectRef`,
your customer id, hashed by the server and never stored) or of one agent
publisher (`issuerId`); send exactly one (refused with `ConfigurationError` before sending
otherwise). Each mandate is revoked like a single revoke: its open holds are
released (`releaseReason` `mandate_revoked`), its agent sessions end and its
delegated mandates are revoked too. One call handles at most 500 mandates:
repeat the same request while `hasMore` is true.

```python
while True:
    result = client.identity().agent_mandates.revoke_all({"issuerId": "agent.example", "reason": "publisher_incident"})
    if not result["hasMore"]:
        break
# selector, mandatesRevoked, alreadyRevoked, reservationsReleased, sessionsEnded, processed, hasMore, batchLimit
```

The emergency stop suspends every agent operation of your account at once:

```python
client.identity().agents.set_emergency_stop({"suspended": True, "reason": "suspected agent abuse"})
stop = client.identity().agents.get_emergency_stop()   # suspended, version, changedBy, changedAt, reason, history
client.identity().agents.set_emergency_stop({"suspended": False})
```

- While it is on, no agent debit, hold, confirmation, commit, session open or
  session refresh happens: the reason is `agent_operations_suspended` (mandate
  reason, hold step outcome, `skippedReason` of verify). If you chose an agent
  policy, every preset recommends `deny` with that code alone.
- What keeps working: verify still returns evidence about who the agent is;
  ending sessions, revoking mandates and releasing holds.
- `reason` (at most 256 characters) is required when turning the stop on.
  Setting the current state again changes nothing (`changed` false).

#### Delegation chain

A mandate created with `delegation` (`allowed` True, `maxDepth`) lets its
agent hand part of it to another publisher's agent. You call
`agent_mandates.create_delegation` on behalf of the delegating agent:

```python
parent = client.identity().agent_mandates.create({
    "subject": {"type": "account", "id": "customer-001"},
    "agent": {"issuerId": "agent.example"},
    "limits": {"perTransactionMax": "50000", "totalMax": "200000", "currency": "TRY"},
    "validUntil": "2027-01-08T00:00:00Z",
    "delegation": {"allowed": True, "maxDepth": 1},
})

child = client.identity().agent_mandates.create_delegation(parent["id"], {
    "subject": {"type": "account", "id": "customer-001"},
    "agent": {"issuerId": "booking-helper.example"},
    "limits": {"perTransactionMax": "10000", "totalMax": "30000", "currency": "TRY"},
    "validUntil": "2026-12-31T00:00:00Z",
    "agentProof": {"httpSignature": http_signature},   # the DELEGATING agent's signature, as for verify
    "idempotencyKey": "delegate-0001",
})
chain = client.identity().agent_mandates.get_chain(child["id"])   # mandateId, depth, ancestors, children, childrenHasMore
children = client.identity().agent_mandates.list({"parentMandateId": parent["id"]})
```

Rules (checked by the server; `delegation` and the required fields also before sending):

- `maxDepth` is 1-3 and required with `allowed` True (not sent with False);
  it is the deepest the chain may go, the root being depth 0.
- The delegating agent's proof is verified like verify (replay-protected) and
  must be the parent's publisher; the child's publisher (`agent.issuerId`) must
  be another publisher, registered and active at your account.
- The child fits inside the parent: same customer and currency, a subset of
  the scope, every limit at most the parent's, validity inside the parent's.
  What you leave out is inherited; `confirmation` is not accepted.
- Every use of the child also counts against every ancestor; revoking a
  mandate revokes its delegated mandates.
- A broken rule raises `ApiError` 400 `identity.agent_mandate.delegation_refused`
  with `details.field` and `details.reason`
  (`IDENTITY_AGENT_DELEGATION_REFUSAL_REASONS`). The same `idempotencyKey` and
  body return the first child (`replayed` True).

A refusal by an ancestor names it in `refusedByMandateId`; new reasons are
`parent_not_active` (an ancestor is revoked, expired, exhausted or not yet
valid) and `issuer_inactive` (the publisher of the mandate or of an ancestor is
inactive at your account).

#### No-money mandates

A mandate for actions that carry no amount (data reads, access, settings) can
leave out the money limits:

```python
client.identity().agent_mandates.create({
    "subject": {"type": "account", "id": "customer-001"},
    "agent": {"issuerId": "agent.example"},
    "limits": {"maxCount": 100},                 # or no limits at all
    "actions": [{"code": "account.balance_read"}, {"code": "account.transactions_read"}],
    "validUntil": "2027-01-08T00:00:00Z",
})
```

`actions` must then list catalog actions only (no `custom:` code) and
`confirmationAbove` / `velocity[].maxAmount` cannot be given; the server
decides whether each action carries no amount. Such a mandate refuses every
use with an amount (`amount_not_allowed`) and reads back
`limits.perTransactionMax`, `totalMax` and `currency` as None.

#### Agent history and trust layers

Verify can add two answer blocks with `include`:

```python
evidence = client.identity().agents.verify({**request, "include": ["trust", "agentHistory"]})
# evidence["trust"]: publisher (verified | unverified | failed), session, bodyBound, userConfirmed, history
# evidence["agentHistory"]: issuerId, firstSeenAt, lastSeenAt, last24h, last30d, windowCapped (or None)
detail = client.identity().agents.get_issuer_history("agent.example", key_id="agent-key-2026-01")
# + mandateRefusals, invalidConfirmations, sessionsEnded (by reason, 24 hours and 30 days), computedAt
```

- Verified is not the same as trusted: `publisher` `verified` says the
  publisher's signature checked out, nothing more. Each layer is a separate
  fact and they are never combined into a score or a verdict.
- History is facts, not a score: counts and timestamps at your account (the
  current call excluded), at most the newest 10,000 verifications of 30 days
  (`windowCapped`). No customer data. A publisher not registered for your
  account raises `ApiError` 404 `identity.agent_history.issuer_not_found`.
- Without `include` the answer is unchanged.

#### Agent endpoint domains and the publisher directory

The host names of your MCP / API servers are accepted as the `@authority` of an
agent signature, besides the origins of your identity SDK keys:

```python
client.identity().agents.add_endpoint_domain({"domain": "mcp.shop.example"})   # added, domain
domains = client.identity().agents.list_endpoint_domains()                   # items, maxItems
client.identity().agents.remove_endpoint_domain(domains["items"][0]["id"])
```

A domain is a host name with an optional port; no scheme, path, wildcard or IP
address (refused before sending). At most 50 per account (409
`identity.agent_endpoint_domain.limit_reached`); adding a registered domain
answers `added` False. Passkey origins are not affected.

Lunixi keeps a shared directory of known agent publishers. Enabling an entry
registers that publisher for your account without manual setup:

```python
directory = client.identity().agents.list_publisher_directory()          # items: directoryId, displayName, issuerId, status, enabled, …
client.identity().agents.enable_publisher_directory_entry("example-agent")   # changed, entry
client.identity().agents.disable_publisher_directory_entry("example-agent")  # changed, directoryId
```

Enabling a suspended entry raises 409
`identity.agent_publisher_directory.entry_suspended`; a publisher you
registered manually 409 `identity.agent_publisher_directory.issuer_conflict`.
A suspended entry makes the publisher inactive for every account that enabled
it (mandates then refuse with `issuer_inactive`).

## Marketplace (sub-dealers)

`client.marketplace()` runs split charges across sub-dealers and manages the sub-dealers, commissions, payouts and the audit log. Split charges (`/api/v1/payments/marketplace/*`) are signed per request; the other routes (`/api/v1/marketplace/*`) use the access token.

```python
from lunixi import CreateIntent, MarketplaceMultiSellerPolicy, marketplace_onboarding_url

marketplace = client.marketplace()
dealer = marketplace.create_dealer(
    legal_name="Kurgu Ltd.", tax_id="1234567890", external_ref="vendor-7",
)
link = marketplace.onboarding_token(dealer["id"])
# Send the dealer to marketplace_onboarding_url(link): KYC, IBAN and contract, then ACTIVE.

intent = marketplace.create_checkout_intent(
    CreateIntent("100000", "TRY", "ORD-7", **order),  # order details as above
    [
        {"subDealerId": "d_alice", "amountMinor": "60000"},
        {"subDealerId": "d_bob", "amountMinor": "40000"},
    ],
    MarketplaceMultiSellerPolicy.ALL_OR_NOTHING,
    idempotency_key="mp-ORD-7",
)
```

- Seller legs are aggregate per sub-dealer (`{"subDealerId", "amountMinor", "scenario"?}`, positive minor-unit strings) and must add up to `amount`; the client checks the total before sending. `create_checkout_intent()` raises `ApiError` when the answer carries no token or form (for example a seller that is not eligible under `ALL_OR_NOTHING`). It uses the same route as `payments().create_marketplace_intent()`.
- Direct split card charges (`charge_marketplace_card2d` / `charge_marketplace_card3d`) need the card, buyer, billing address and basket items; they are PCI DSS SAQ-D scope. Card data is sent as given and never logged or put in an error message.
- Only `ACTIVE` dealers receive a split (`MarketplaceDealerStatus`). Dealer lists, the payout ledger, transactions, commission rules and the audit log return a `Page`.
- `resolve_commission(sub_dealer_id, category_code=..., mtd_volume_minor=...)` and `preview_commission_rule(rule)` read the effective commission; payout amounts (`amountMinor`) are minor-unit strings, checked in bodies, filters and answers.

## Durable native checkout

`lunixi.commerce.CheckoutService` persists an immutable merchant/order/amount/currency snapshot and a stable attempt key **before** network I/O. It encrypts persisted browser tokens with a separate 32-byte server key. A native adapter supplies the transaction store and an idempotent native order callback using that **same connection/transaction**.

```python
from lunixi.commerce import CheckoutService, SqliteLedgerStore, SecretBox, OrderSnapshot

ledger = SqliteLedgerStore("/secure/state/commerce.sqlite3")
ledger.install()  # explicit schema setup, outside request handling
service = CheckoutService(client, ledger, SecretBox(server_encryption_key_bytes))
session = service.start(
    "order-123", OrderSnapshot(merchant_id, "order-123", "1990", "TRY"),
    "https://shop.example/return/order-123", hosted=False,
)
# `apply_native` validates current native totals/holds and writes using tx.connection.
decision = service.reconcile("order-123", apply_native)
```

The runnable [framework integrations](docs/FRAMEWORKS.md) implement real order, stock, inbox and native outbox writes; a no-op callback is not a fulfillment implementation. Native fraud/manual holds remain effective after capture. Changed native totals/currency cannot be completed by an older intent. Buyer installment fees require the persisted fingerprint and stay separate from the basket; split success requires complete, balanced parent evidence with no compensation/reconciliation requirement. Partial capture is on hold.

Browser query parameters/form events never mark paid. `service.webhook(raw_bytes, headers, secret, apply_native)` verifies raw-body v2 HMAC/freshness/signed id/type, then queries authenticated payment/split evidence. Payment GET's `data.id`, create result `paymentId` and webhook `data.intentId` identify the same payment. Durable row locking and unique event hashes commit with native writes; a failed callback rolls back both. Signed event-ID content collisions fail. Lost create responses recover only from a verified payment webhook plus authenticated GET echoing the original opaque reservation hash/fingerprint; an existing payment ID is never rebound.

`service.mutate(order_key, persisted_operation_id, 'capture'|'refund'|'void', amount_or_none, apply_native)` reserves a durable operation and stable gateway key. `operation_status(...)` returns `pending`, `uncertain` or `confirmed` without exposing the key. New IDs are blocked while a prior operation is unresolved. Only authenticated balances/releases confirm success; refunds cannot exceed captured funds. Retry the exact original operation ID/amount after a timeout. Unconfirmed create/mutation retries older than 23 hours are blocked before POST, since gateway key retention is finite. GET reconciliation remains available. `FAILED` without outcome certainty stays review; this version provides no automatic ambiguous-attempt reset.

## Authentication, transport and JSON

Generate Ed25519 keys with `generate_key_pair()` and register only the public key. The SDK accepts PKCS8 PEM/DER, base64/hex seeds and validated 64-byte seed/public exports. `cryptography` provides curve/AES-GCM primitives. Keep one client per origin/merchant key; token refresh coalesces concurrent threads. A custom `TokenStore` must be explicitly scoped to that origin/key. Cache lifetime respects expiration/skew; credentials do not appear in config representations.

HTTPS origins cannot contain credentials, path prefixes, query or fragment. API paths remain under `/api/v1/` without traversal or normalization escapes. Redirects are not followed, including authentication redirects. Defaults:30 seconds/request,8MiB response cap,2 extra retries; timeout is bounded to 120 seconds and retries to5. Writes retry only with a nonempty stable key, including a401 refresh. Signing uses exact compact UTF-8 JSON, JavaScript numeric-key ordering and RFC8785 ECMAScript scalar formatting; unsafe integers/non-finite numbers fail locally. An explicit numeric-loopback HTTP opt-in exists for transport tests; Commerce always requires HTTPS.

## Existing fraud API

```python
from lunixi import Channel
result = client.fraud().evaluate(
    channel=Channel.STANDALONE_API,
    transaction_ref="persisted-order-123",
    payment={"amount":"1990","currency":"TRY"},
)
if result.blocked:
    refuse_order()
elif result.requires_review or result.requires_three_d:
    hold_for_review_or_three_ds()
```

Fraud evaluate, decision-log list/get and event record/batch APIs retain their names/results. Decision/log calls remain bearer-authenticated; event ingest is signed per request. Batch ingestion supports up to 500 events and may partially succeed; inspect `result.failures()` and resend failed events with the same event IDs. `Page` preserves top-level cursor metadata; iterate using the returned cursor. No internal console route is a supported merchant API.

## Other documented services and errors

```python
response = client.api().request(
    "GET", "/api/v1/payments/methods", step_up=True,
)  # same as client.payments().list_payment_methods()
```

The generic authenticated layer can reach other documented merchant services with explicit `step_up=True` when required; `client.api().request_binary("GET", path, step_up=True)` returns a file answer as `BinaryResponse`. Browser form submission belongs to the official bundle.

Catch `LunixiError` or typed `ApiError`/`ValidationError`/`AuthenticationError`/`RateLimitError`/`ServiceUnavailableError`. Status, machine code, request ID and quota metadata remain available; raw remote error messages/bodies and transport exception text are withheld. Do not log raw successful responses either: they can carry browser tokens/customer data.

Low-level `WebhookVerifier` verifies signatures but does not claim replay IDs. Default signed id/type binding is strict. `allow_legacy_header_fields=True` preserves the old nonfinancial fallback explicitly and produces no financial replay proof; never use it for order fulfillment. `tolerance_seconds=None` is an explicit offline-fixture option, not a live setting. A secret list supports rotation; retain old endpoint secrets through the grace window.

## Verify and build

```sh
pip install -r requirements-dev.lock
pip install --no-deps -e .
ruff check src integrations tests
ruff format --check src integrations tests
mypy src/lunixi
bandit -r src/lunixi integrations -q
pip-audit
pytest -q
python -m build
```

The lock targets the verified Python 3.12 development environment. Core CI also exercises Python 3.9/3.10/3.14; framework tests run on 3.12. Native tests use real framework clients/users/CSRF/ORM/databases and synthetic external gateway transport. The HTTPS transport fixture binds only loopback. No live charge, external email or automatic shipment occurs in tests. Wheel contains the typed SDK; sdist/source also contains runnable apps, tests, original logos and EN/TR guides.

MIT · [Security](SECURITY.md) · [Contribution guide](CONTRIBUTING.md) · [Changelog](CHANGELOG.md).

## Embedded default and optional backend payment page

The framework examples default to `LUNIXI_CHECKOUT_MODE=embedded`: the existing form mounts on the merchant website using only `https://cdn.lunixi.com/lunixi-checkout.min.js` and the official object/token/mount API. Explicit `hosted` remains supported. `IntentResult.payment_page_url` reads the optional backend `paymentPageUrl`; `hosted_url` validates and returns that exact URL, whose opaque page token can differ from the embedded token. Missing/invalid URLs fail closed; no URL is built from the browser token.

The shared form owns enabled methods, multi-card, installments and insurance in either mode; none requires a redirect. Persisted tokens and page URLs are encrypted with distinct authenticated contexts. The original callback/mode/body/hash/key remain bound to an existing attempt: changing configuration does not create a replacement charge. An older hosted record without a backend URL requires reconciliation. Strict raw webhooks, owner/session/CSRF checks, authenticated settlement and informational 3DS/split returns remain required.

Historical 0.2.1 focused checks: 27 SDK/native Django/FastAPI/Flask cases passed; prior full 0.2.0 verification remains the baseline. No live merchant charge or broad new merchant acceptance was run.

Before upgrading from 0.x, follow [the money-string migration](MIGRATION-1.0.md).

### Card rewards

See [Card rewards](docs/card-rewards.md) for signed balance queries, approved reward selections on direct or split payments, and allocation reporting.
