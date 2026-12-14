"""The hand-written behaviour: configuration, auth, idempotency, retries, errors, pagination, dry run."""

import json
from typing import Any, Dict, List

import httpx
import pytest

import clickambassador
from clickambassador import (
    APIConnectionError,
    APIResponseValidationError,
    APITimeoutError,
    AsyncClickAmbassador,
    ClickAmbassador,
    ConflictError,
    ForbiddenError,
    InternalServerError,
    InvalidRequestError,
    MissingAPIKeyError,
    NotFoundError,
    RateLimitedError,
    UnauthorizedError,
    UnsupportedError,
)

from .mock_api import UUID, MockAPI, sample


def make(api: MockAPI, **kwargs: Any) -> ClickAmbassador:
    return ClickAmbassador(http_client=httpx.Client(transport=httpx.MockTransport(api)), **kwargs)


# --- configuration and auth ---------------------------------------------------------------------------------


def test_reads_token_and_base_url_from_the_environment(api: MockAPI, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLICKAMBASSADOR_API_KEY", "ca_org_env")
    monkeypatch.setenv("CLICKAMBASSADOR_BASE_URL", "https://staging.example.test/")
    make(api).me.get()
    assert api.last.headers["authorization"] == "Bearer ca_org_env"
    assert str(api.last.url) == "https://staging.example.test/api/v1/me"
    assert api.last.headers["user-agent"] == f"clickambassador-python/{clickambassador.__version__}"


def test_constructor_arguments_win(api: MockAPI, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLICKAMBASSADOR_API_KEY", "ca_org_env")
    monkeypatch.setenv("CLICKAMBASSADOR_BASE_URL", "https://staging.example.test")
    make(api, api_key="ca_org_arg", base_url="https://other.example.test").me.get()
    assert api.last.headers["authorization"] == "Bearer ca_org_arg"
    assert api.last.url.host == "other.example.test"


def test_public_reads_need_no_token_and_never_send_one(api: MockAPI) -> None:
    make(api).public.campaigns.list()
    assert "authorization" not in api.last.headers
    make(api, api_key="ca_cre_secret").public.campaigns.list()
    assert "authorization" not in api.last.headers


def test_a_missing_token_fails_before_any_request(api: MockAPI) -> None:
    with pytest.raises(MissingAPIKeyError):
        make(api).campaigns.list()
    assert api.requests == []


def test_the_token_is_not_in_the_repr() -> None:
    assert "ca_org_secret" not in repr(ClickAmbassador("ca_org_secret"))


def test_path_parameters_are_escaped_and_never_empty(client: ClickAmbassador, api: MockAPI) -> None:
    client.public.creators.get("a/b c")
    assert api.last.url.raw_path == b"/api/v1/public/creators/a%2Fb%20c"
    with pytest.raises(ValueError):
        client.campaigns.get("")


# --- input encoding -----------------------------------------------------------------------------------------


def test_only_given_fields_are_sent_and_none_is_null(client: ClickAmbassador, api: MockAPI) -> None:
    client.campaigns.update(UUID, description=None, budget_cents=5000)
    assert json.loads(api.last.content) == {"description": None, "budgetCents": 5000}


def test_query_values(client: ClickAmbassador, api: MockAPI) -> None:
    client.notifications.list(unread_only=True)
    assert api.last.url.params["unreadOnly"] == "true"
    client.campaigns.list(limit=5)
    assert dict(api.last.url.params) == {"limit": "5"}


def test_dry_run(client: ClickAmbassador, api: MockAPI) -> None:
    client.campaigns.publish(UUID, dry_run=True)
    assert api.last.url.params["dry_run"] == "true"
    client.campaigns.publish(UUID)
    assert "dry_run" not in api.last.url.params
    with pytest.raises(ValueError, match="does not support dry_run"):
        client.request("campaigns.refund", {"id": UUID}, dry_run=True)


def test_csv_variant(client: ClickAmbassador, api: MockAPI) -> None:
    text = client.analytics.organization.get_csv(report="financial")
    assert api.last.headers["accept"] == "text/csv"
    assert text.startswith("creator,views")


# --- idempotency --------------------------------------------------------------------------------------------


def test_every_mutating_call_carries_an_idempotency_key(client: ClickAmbassador, api: MockAPI) -> None:
    client.campaigns.pause(UUID)
    first = api.last.headers["idempotency-key"]
    client.campaigns.pause(UUID)
    assert first and first != api.last.headers["idempotency-key"]
    client.campaigns.pause(UUID, idempotency_key="mine")
    assert api.last.headers["idempotency-key"] == "mine"
    client.campaigns.list()
    assert "idempotency-key" not in api.last.headers


def test_a_retry_repeats_the_same_idempotency_key(client: ClickAmbassador, api: MockAPI, sleeps: List[float]) -> None:
    api.push_error(500, "internal")
    client.campaigns.fund(UUID, **funding())
    assert len(api.requests) == 2
    assert api.requests[0].headers["idempotency-key"] == api.requests[1].headers["idempotency-key"]
    assert api.requests[0].content == api.requests[1].content


def funding() -> Dict[str, Any]:
    op = clickambassador.operations()["campaigns.fund"]
    return {p["py"]: sample(op["inputSchema"]["properties"][p["name"]]) for p in op["params"] if p["in"] == "body" and p["required"]}


# --- retries ------------------------------------------------------------------------------------------------


def test_retries_429_after_the_time_the_api_asked_for(client: ClickAmbassador, api: MockAPI, sleeps: List[float]) -> None:
    api.push(429, {"error": {"code": "rate_limited", "message": "slow"}}, {"Retry-After": "7"})
    client.me.get()
    assert sleeps == [7.0]


def test_backoff_grows_and_gives_up(client: ClickAmbassador, api: MockAPI, sleeps: List[float]) -> None:
    for _ in range(3):
        api.push_error(503, "internal")
    with pytest.raises(InternalServerError) as caught:
        client.me.get()
    assert caught.value.status == 503
    assert len(api.requests) == 3 and len(sleeps) == 2
    assert 0.25 <= sleeps[0] <= 0.5 and 0.5 <= sleeps[1] <= 1.0


def test_network_errors_are_retried_then_typed(client: ClickAmbassador, api: MockAPI) -> None:
    api.push_exception(httpx.ConnectError("refused"))
    assert client.me.get() is not None
    for _ in range(3):
        api.push_exception(httpx.ReadTimeout("slow"))
    with pytest.raises(APITimeoutError):
        client.me.get()
    for _ in range(3):
        api.push_exception(httpx.ConnectError("refused"))
    with pytest.raises(APIConnectionError):
        client.me.get()


def test_client_errors_and_unsupported_are_not_retried(client: ClickAmbassador, api: MockAPI) -> None:
    api.push_error(501, "unsupported")
    with pytest.raises(UnsupportedError):
        client.me.get()
    api.push_error(409, "conflict")
    with pytest.raises(ConflictError):
        client.campaigns.pause(UUID)
    assert len(api.requests) == 2


def test_max_retries_can_be_set_per_client_and_per_call(api: MockAPI) -> None:
    client = make(api, api_key="ca_org_test", max_retries=0)
    api.push_error(500, "internal")
    with pytest.raises(InternalServerError):
        client.me.get()
    assert len(api.requests) == 1
    api.push_error(500, "internal")
    client.me.get(request_options={"max_retries": 1})
    assert len(api.requests) == 3


def test_a_request_that_could_act_twice_is_not_retried(client: ClickAmbassador, api: MockAPI) -> None:
    # Not reachable through the generated surface (every mutating call gets a key); this guards the rule itself.
    api.push_error(500, "internal")
    with pytest.raises(InternalServerError):
        client._request("POST", "/api/v1/campaigns", body={"name": "x", "type": "clipping"})
    assert len(api.requests) == 1


# --- errors -------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "code", "error"),
    [
        (401, "unauthorized", UnauthorizedError),
        (403, "forbidden", ForbiddenError),
        (404, "not_found", NotFoundError),
        (422, "invalid", InvalidRequestError),
        (409, "conflict", ConflictError),
        (429, "rate_limited", RateLimitedError),
        (501, "unsupported", UnsupportedError),
        (500, "internal", InternalServerError),
    ],
)
def test_errors_are_typed_by_code(api: MockAPI, status: int, code: str, error: type) -> None:
    client = make(api, api_key="ca_org_test", max_retries=0)
    api.push(status, {"error": {"code": code, "message": "why"}}, {"X-Request-Id": "req_1"})
    with pytest.raises(error) as caught:
        client.me.get()
    exc = caught.value
    assert (exc.status, exc.code, exc.message, exc.request_id) == (status, code, "why", "req_1")
    assert exc.response.status_code == status


def test_invalid_carries_field_details(client: ClickAmbassador, api: MockAPI) -> None:
    api.push_error(422, "invalid", "Check the input", details=[{"path": "budgetCents", "message": "Too small"}])
    with pytest.raises(InvalidRequestError) as caught:
        client.campaigns.create(name="x", type="clipping", budget_cents=-1)
    assert [(d.path, d.message) for d in caught.value.details] == [("budgetCents", "Too small")]
    assert "budgetCents: Too small" in str(caught.value)


def test_an_error_without_the_envelope_still_maps(api: MockAPI) -> None:
    client = make(api, api_key="ca_org_test", max_retries=0)
    api.queue.append(lambda request: httpx.Response(502, text="<html>Bad gateway</html>"))
    with pytest.raises(InternalServerError) as caught:
        client.me.get()
    assert caught.value.status == 502 and "Bad gateway" in caught.value.message


def test_rate_limited_exposes_retry_after(api: MockAPI) -> None:
    client = make(api, api_key="ca_org_test", max_retries=0)
    api.push(429, {"error": {"code": "rate_limited", "message": "slow"}}, {"Retry-After": "12"})
    with pytest.raises(RateLimitedError) as caught:
        client.me.get()
    assert caught.value.retry_after == 12.0


def test_an_answer_that_breaks_the_document_is_reported(client: ClickAmbassador, api: MockAPI) -> None:
    api.push(200, {"data": {"id": 5}})
    with pytest.raises(APIResponseValidationError):
        client.campaigns.pause(UUID)


def test_unknown_fields_and_enum_values_do_not_break_parsing(client: ClickAmbassador, api: MockAPI) -> None:
    body = sample({"$ref": "#/components/schemas/Campaign"})
    body.update(status="a_status_added_later", somethingNew=1)
    api.push(200, {"data": body})
    campaign = client.campaigns.pause(UUID)
    assert campaign.status == "a_status_added_later"
    assert campaign.model_extra == {"somethingNew": 1}


# --- pagination ---------------------------------------------------------------------------------------------


def summaries(n: int) -> List[Dict[str, Any]]:
    return [sample({"$ref": "#/components/schemas/CampaignSummary"}) for _ in range(n)]


def test_offset_pages_with_a_total(client: ClickAmbassador, api: MockAPI) -> None:
    api.push(200, {"data": summaries(2), "pagination": {"limit": 2, "offset": 0, "total": 3}})
    api.push(200, {"data": summaries(1), "pagination": {"limit": 2, "offset": 2, "total": 3}})
    page = client.campaigns.list(limit=2, status="active")
    assert page.has_next_page() and page.pagination.total == 3
    assert len(list(page)) == 3
    assert dict(api.last.url.params) == {"limit": "2", "status": "active", "offset": "2"}
    assert len(api.requests) == 2


def test_offset_pages_with_has_more(client: ClickAmbassador, api: MockAPI) -> None:
    entry = sample({"$ref": "#/components/schemas/CreatorLedgerEntry"})
    api.push(200, {"data": [entry], "pagination": {"limit": 1, "offset": 0, "hasMore": True}})
    api.push(200, {"data": [entry], "pagination": {"limit": 1, "offset": 1, "hasMore": False}})
    pages = list(client.creator.ledger.list(limit=1).iter_pages())
    assert [p.pagination.offset for p in pages] == [0, 1]
    assert api.last.url.params["offset"] == "1"


def test_numbered_pages(client: ClickAmbassador, api: MockAPI) -> None:
    card = sample({"$ref": "#/components/schemas/PublicCampaignCard"})
    api.push(200, {"data": [card], "pagination": {"page": 1, "pageSize": 1, "hasMore": True}})
    api.push(200, {"data": [card], "pagination": {"page": 2, "pageSize": 1, "hasMore": False}})
    assert len(list(client.public.campaigns.list(q="shoes"))) == 2
    assert dict(api.last.url.params) == {"q": "shoes", "page": "2"}


def test_numbered_request_with_an_offset_answer(client: ClickAmbassador, api: MockAPI) -> None:
    # creators.search takes page/pageSize and answers limit/offset/total.
    result = sample({"$ref": "#/components/schemas/CreatorSearchResult"})
    api.push(200, {"data": [result], "pagination": {"limit": 1, "offset": 1, "total": 3}})
    page = client.creators.search(page=2, page_size=1)
    api.push(200, {"data": [result], "pagination": {"limit": 1, "offset": 2, "total": 3}})
    assert not page.next_page().has_next_page()
    assert api.last.url.params["page"] == "3"


def test_a_page_keeps_the_extra_totals(client: ClickAmbassador) -> None:
    page = client.earnings.list()
    assert isinstance(page.fee_bps, int) and page.totals is not None


async def test_async_pagination_and_retry(aclient: AsyncClickAmbassador, api: MockAPI, sleeps: List[float]) -> None:
    api.push_error(500, "internal")
    api.push(200, {"data": summaries(1), "pagination": {"limit": 1, "offset": 0, "total": 2}})
    api.push(200, {"data": summaries(1), "pagination": {"limit": 1, "offset": 1, "total": 2}})
    page = await aclient.campaigns.list(limit=1)
    assert [c.id async for c in page] == [UUID, UUID]
    assert len(api.requests) == 3 and len(sleeps) == 1


async def test_async_errors(aclient: AsyncClickAmbassador, api: MockAPI) -> None:
    api.push_error(404, "not_found")
    with pytest.raises(NotFoundError):
        await aclient.creator.campaigns.get(UUID)
    assert (await aclient.request("me.get"))["data"]
