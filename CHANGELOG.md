# Changelog

All notable changes to this package are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and the package follows [Semantic Versioning](https://semver.org/).

## [0.1.0] - 2026-12-12

First release. Generated from version 1.0.0 of the Click Ambassador API document (206 operations).

### Added

- `ClickAmbassador` and `AsyncClickAmbassador` clients on httpx, with a typed method for every operation, grouped by
  resource (`client.campaigns.create`, `client.creator.publications.submit`, `client.public.campaigns.list`).
- Pydantic v2 models for every response and TypedDicts for nested request input, generated from the API document.
- Token from `CLICKAMBASSADOR_API_KEY`, base URL from `CLICKAMBASSADOR_BASE_URL`.
- An `Idempotency-Key` on every mutating call; retries with exponential backoff and jitter on 429, 5xx and network
  errors, honouring `Retry-After`.
- Typed errors by `error.code`, with status, message, field details and request id.
- Pages that iterate every item of every page, for the API's three pagination shapes.
- `dry_run=True` on the operations that support it; `get_csv()` on the two analytics reports.
- `client.request(operation_id, params)` for any operation by id.
- `clickambassador.tools`: the operations as tool definitions for the Anthropic and OpenAI formats, and `call_tool`.
- `clickambassador.device`: device login (RFC 8628).

[0.1.0]: https://github.com/clickambassador/clickambassador-python/releases/tag/v0.1.0
