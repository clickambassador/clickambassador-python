# Click Ambassador Python SDK

[![CI](https://github.com/clickambassador/clickambassador-python/actions/workflows/ci.yml/badge.svg)](https://github.com/clickambassador/clickambassador-python/actions/workflows/ci.yml)

The official Python client for the [Click Ambassador API](https://clickambassador.com/developers). Click Ambassador is
a creator-distribution marketplace: businesses run clipping campaigns (paid per verified view) and ambassador campaigns
(paid per referral outcome); creators join, publish, earn and get paid. Everything a business or a creator can do in the
dashboard is an API operation, and every operation is a typed method here.

- Sync and async clients on [httpx](https://www.python-httpx.org/), fully typed (`py.typed`), Python 3.9+.
- [Pydantic v2](https://docs.pydantic.dev/) models for every response, generated from the API's OpenAPI document.
- Retries, idempotency keys, typed errors, pagination and dry runs built in.
- Tool definitions for agent frameworks (Anthropic and OpenAI formats).

Generated from version **1.0.0** of the API document (280 operations); `clickambassador.API_VERSION` says which.

## Install

```sh
pip install git+https://github.com/clickambassador/clickambassador-python@v0.1.1
```

Once published to PyPI:

```sh
pip install clickambassador
```

## Quickstart

The token decides who you act as. Create one at <https://clickambassador.com/developers> and put it in
`CLICKAMBASSADOR_API_KEY`:

| Token | Acts as | Methods |
| --- | --- | --- |
| `ca_org_...` (organization token) | a member inside one organization | the business operations: `client.campaigns`, `client.participations`, `client.publications`, `client.payouts`, ... |
| `ca_cre_...` (personal token) | one creator | the creator operations: `client.creator.*`, `client.marketplace`, `client.profile`, `client.social_accounts`, ... |
| none | anyone | the public marketplace reads: `client.public.*` |

### As a business

```python
from clickambassador import ClickAmbassador

client = ClickAmbassador()  # ca_org_... from CLICKAMBASSADOR_API_KEY

me = client.me.get()
print(me.organization.name, me.scopes)

draft = client.campaigns.create(
    name="Spring launch",
    type="clipping",
    budget_cents=250_000,  # money is always integer cents
    currency="USD",
    platforms=["tiktok", "youtube"],
)
client.campaigns.publish(draft.id, dry_run=True)  # checks readiness, changes nothing

for campaign in client.campaigns.list(status="active"):  # walks every page
    print(campaign.name)
```

### As a creator

```python
from clickambassador import ClickAmbassador

client = ClickAmbassador()  # ca_cre_... from CLICKAMBASSADOR_API_KEY

found = client.marketplace.campaigns.search(type="clipping", sort="highest_cpm", limit=5)
campaign = found.data[0]

participation = client.creator.campaigns.join(campaign.id)
publication = client.creator.publications.submit(
    campaign_id=campaign.id,
    social_account_id=client.social_accounts.list()[0].id,
    url="https://www.tiktok.com/@me/video/123",
)
print(client.creator.balance.get().available_cents)
```

### Without a token: the public marketplace

```python
from clickambassador import ClickAmbassador

client = ClickAmbassador()
for campaign in client.public.campaigns.list(q="fitness"):
    print(campaign.name, campaign.headline.label)
```

### Async

`AsyncClickAmbassador` has the same surface with awaitable methods:

```python
import asyncio
from clickambassador import AsyncClickAmbassador


async def main() -> None:
    async with AsyncClickAmbassador() as client:
        page = await client.creator.publications.list()
        async for publication in page:  # walks every page
            print(publication.status, publication.url)


asyncio.run(main())
```

Runnable versions are in [`examples/`](examples): [`public_marketplace.py`](examples/public_marketplace.py) (no token),
[`business.py`](examples/business.py), [`creator.py`](examples/creator.py), [`async_creator.py`](examples/async_creator.py)
and [`agent_tools.py`](examples/agent_tools.py).

## How the surface is shaped

An operation id is the method path: `campaigns.program.check` is `client.campaigns.program.check(...)`,
`creator.publications.submit` is `client.creator.publications.submit(...)`. The `creator.` prefix exists only where a
creator operation would otherwise share a name with a business one; creator-only resources (`profile`, `marketplace`,
`social_accounts`, `payout_profile`, ...) have none. The full list with scopes and flags is at
<https://clickambassador.com/developers/api>, or in code:

```python
from clickambassador import operations

for op in operations().values():
    print(op["id"], op["audience"], op["scopes"], op["flags"])
```

- Path parameters are positional; everything else is a keyword argument in snake_case (`budget_cents` is sent as
  `budgetCents`).
- An argument you leave out is not sent. `None` is sent as JSON `null` (to clear a nullable field).
- Objects nested inside the input are plain dicts with the API's own key names; `clickambassador.types` has a
  `TypedDict` for each.
- Methods return pydantic models with snake_case attributes (`campaign.budget_cents`); `model.model_dump(by_alias=True)`
  gives the API's names back. All of them are importable from `clickambassador.types`.
- Fields and enum values the API adds later do not break parsing: unknown fields are kept in `model_extra`.

## Authentication and configuration

```python
client = ClickAmbassador(
    api_key="ca_org_...",  # default: CLICKAMBASSADOR_API_KEY
    base_url="https://clickambassador.com",  # default: CLICKAMBASSADOR_BASE_URL, then this
    timeout=30.0,  # seconds or an httpx.Timeout; default 30 s (10 s to connect)
    max_retries=2,  # default 2
)
```

Each operation needs a scope (`campaigns:read`, `campaigns:write`; write includes read); `client.me.get()` tells what
the token holds. The token is sent as `Authorization: Bearer ...` and never to the public operations. One call can
override the client's settings: `client.me.get(request_options={"timeout": 5, "max_retries": 0, "headers": {...}})`.
Pass `http_client=httpx.Client(...)` to bring your own proxy, transport or event hooks.

To get a token for a person without handling their password, use device login:

```python
from clickambassador import ClickAmbassador, device

code = device.start("My agent", audience="creator", scopes=["campaigns:read", "publications:write"])
print("Approve at", code.verification_uri_complete)
token = device.wait(code)  # blocks until the person approves at clickambassador.com/device
client = ClickAmbassador(token.access_token)
```

## Errors

A failed call raises a subclass of `clickambassador.APIError`, chosen by the API's `error.code`:

| Exception | Code | Status |
| --- | --- | --- |
| `UnauthorizedError` | `unauthorized` | 401 |
| `ForbiddenError` | `forbidden` (missing scope, wrong audience, daily cap reached) | 403 |
| `NotFoundError` | `not_found` (or it belongs to someone else) | 404 |
| `ConflictError` | `conflict` | 409 |
| `InvalidRequestError` | `invalid`, with `details` per field | 422 |
| `RateLimitedError` | `rate_limited`, with `retry_after` | 429 |
| `UnsupportedError` | `unsupported` | 501 |
| `InternalServerError` | `internal` | 5xx |

```python
from clickambassador import APIError, InvalidRequestError

try:
    client.campaigns.publish(campaign_id)
except InvalidRequestError as error:
    for detail in error.details:
        print(detail.path, detail.message)
except APIError as error:
    print(error.status, error.code, error.message, error.request_id)
```

Every error carries `status`, `code`, `message`, `details`, `request_id` (when the response has one) and the raw
`response`. `APIConnectionError` and `APITimeoutError` mean no answer arrived; `MissingAPIKeyError` means the client
has no token for an operation that needs one. All inherit from `ClickAmbassadorError`.

## Pagination

List methods return a page. Iterating it yields every item and fetches the following pages as needed:

```python
for entry in client.earnings.list(limit=100):
    ...

page = client.campaigns.list(limit=20)
page.data  # this page's items
page.pagination.total  # limit / offset / total, or has_more, or page / page_size: whichever the list has
page.has_next_page()
page = page.next_page()
for page in client.campaigns.list().iter_pages():
    ...
```

Lists with totals keep them on the page (`client.earnings.list().totals`, `.fee_bps`).

## Idempotency and retries

Every mutating call is sent with an `Idempotency-Key`: yours (`idempotency_key="order-42"`) or a generated one. The
API replays the first result for 24 hours when the same key arrives again, and answers 409 when the key comes with a
different request. Pass your own key when your program might repeat a step after a crash.

Calls are retried up to `max_retries` times on 429, 5xx (not 501) and network errors, with exponential backoff and
jitter, waiting as long as `Retry-After` says when it is sent. Only requests that are safe to repeat are retried:
reads, operations flagged idempotent, and anything carrying an Idempotency-Key (the retry reuses the same key).

The rate limit is 600 requests a minute per token.

## Dry run

Operations that support it take `dry_run=True`: the API validates and answers as the real call would, and changes
nothing.

```python
client.campaigns.fund(campaign_id, amount_cents=100_000, dry_run=True)
```

## Money safety

- Money is integer cents next to a currency, in and out. This package never converts it to a float.
- Operations that move money (`campaigns.fund`, `campaigns.refund`, `orders.place`, `orders.pay`, `orders.approve`,
  `participations.activity_bonus.pay`, `creator.payouts.request`) need the `money:write` scope in addition to their
  own, and count against the token's optional daily spending cap (`client.me.get().limits`). Past the cap they raise
  `ForbiddenError`.
- Give an agent a token with a cap and without `money:write` unless it must pay, and try `dry_run=True` first.

## Reports as CSV

The two analytics reports are also available as CSV text:

```python
csv_text = client.analytics.organization.get_csv(report="financial")
```

## Any operation by id

`client.request` calls an operation by its id with one flat input and returns the decoded JSON, for operations newer
than the installed package:

```python
body = client.request("campaigns.list", {"status": "active", "limit": 5})
body["data"]
```

## Tools for agents

`clickambassador.tools` turns the operations into tool definitions, named like the hosted MCP server's tools
(`campaigns_create`) with one flat JSON Schema input each:

```python
from clickambassador import ClickAmbassador, tools

client = ClickAmbassador()
definitions = tools.anthropic_tools(audience="creator", areas=["marketplace", "campaigns"], allow_money_movement=False)
# tools.openai_tools(...) for Chat Completions, tools.openai_responses_tools(...) for the Responses API

# when the model asks for a tool:
result = tools.call_tool(client, tool_name, tool_input)  # tools.acall_tool for the async client
```

The whole API is about 280 tools; select with `audience`, `areas`, `operations`, `read_only`,
`allow_money_movement` and `allow_destructive`. If your agent speaks MCP, the hosted server at
`https://clickambassador.com/api/mcp` (Streamable HTTP, Bearer token) needs no SDK at all.

## Versioning

The package follows semantic versioning. It is generated from the API's OpenAPI document, a snapshot of which is in
[`openapi/openapi.json`](openapi/openapi.json); `clickambassador.API_VERSION` and
`clickambassador.API_DOCUMENT_SHA256` say which document a build came from. Operation ids, paths and field names of
the API are permanent once shipped, so a newer API only adds. A daily workflow regenerates the package when the live
document changes and opens a pull request.

## Development

```sh
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
make check test          # ruff, mypy --strict, pytest
make generate            # regenerate src/clickambassador/_generated from openapi/*.json
make sync                # fetch the live API document first, then regenerate
```

Everything under `src/clickambassador/_generated/` is written by [`scripts/generate.py`](scripts/generate.py) and must
not be edited by hand; the transport, retries, errors, pagination and tools are hand-written beside it. The tests run
offline against a mock derived from the API document, plus a few calls to the live API's credential-free endpoints
(skipped when offline).

The daily `sync-spec` workflow opens its pull request with the built-in token, which needs "Allow GitHub Actions to
create and approve pull requests" switched on for the organization and then the repository (Settings, Actions,
General). While it is off the workflow still pushes the branch `sync/api-document` and says so in a warning.

## Releases and provenance

Pushing a `v*` tag builds the sdist and wheel, attests their build provenance, and attaches them to a GitHub Release.
Verify a download with:

```sh
gh attestation verify clickambassador-0.1.1-py3-none-any.whl --repo clickambassador/clickambassador-python
```

### Publishing to PyPI (maintainers)

The release workflow publishes to PyPI with [Trusted Publishing](https://docs.pypi.org/trusted-publishers/) (no token
is stored) once it is switched on. Until then the step is skipped with a notice. To switch it on:

1. On <https://pypi.org/manage/account/publishing/>, add a pending GitHub publisher with: PyPI project name
   `clickambassador`, owner `clickambassador`, repository `clickambassador-python`, workflow `release.yml`,
   environment `pypi`.
2. In this repository, set the Actions variable `PYPI_PUBLISH` to `true`
   (`gh variable set PYPI_PUBLISH --body true --repo clickambassador/clickambassador-python`).
3. Push the next `v*` tag, or re-run the release workflow for an existing tag from the Actions tab
   (Run workflow, with the tag).

## Links

- Developer hub: <https://clickambassador.com/developers>
- API reference: <https://clickambassador.com/developers/api>
- OpenAPI document: <https://clickambassador.com/api/v1/openapi.json>
- For language models: <https://clickambassador.com/llms.txt>
- Security: [SECURITY.md](SECURITY.md)
- License: [MIT](LICENSE)
