"""Every operation of the API document, called through its generated method against the schema-derived mock."""

import json
import keyword
from typing import Any, Dict

import pytest
from pydantic import BaseModel

from clickambassador import AsyncClickAmbassador, AsyncPage, ClickAmbassador, SyncPage, operations
from clickambassador._generated import API_VERSION, OPERATION_COUNT

from .mock_api import SPEC, MockAPI, find, sample, success

OPS = operations()


def arguments(op: Dict[str, Any]) -> Dict[str, Any]:
    """A value for every input of the operation, keyed by the Python argument name."""
    properties = op["inputSchema"]["properties"]
    return {p["py"]: sample(properties[p["name"]]) for p in op["params"]}


def method_of(client: Any, operation_id: str) -> Any:
    target = client
    for part in operation_id.split("."):
        target = getattr(target, part + "_" if keyword.iskeyword(part) else part)  # creators.import is client.creators.import_
    return target


def check_request(api: MockAPI, op: Dict[str, Any], args: Dict[str, Any]) -> None:
    request = api.last
    assert request.method == op["method"]
    by_py = {p["py"]: p for p in op["params"]}
    expected_path = op["path"]
    for py, value in args.items():
        if by_py[py]["in"] == "path":
            expected_path = expected_path.replace("{" + by_py[py]["name"] + "}", str(value))
    assert request.url.path == expected_path
    assert set(request.url.params.keys()) == {p["name"] for p in op["params"] if p["in"] == "query"}
    if op["hasBody"]:
        assert set(json.loads(request.content)) == {p["name"] for p in op["params"] if p["in"] == "body"}
    else:
        assert request.content == b""
    assert ("idempotency-key" in request.headers) == op["flags"]["mutates"]
    assert ("authorization" in request.headers) == (not op["public"])


def test_the_table_matches_the_document() -> None:
    assert (
        len(OPS)
        == OPERATION_COUNT
        == sum(1 for item in SPEC["paths"].values() for m in item if m in ("get", "post", "put", "patch", "delete"))
    )
    assert API_VERSION == SPEC["info"]["version"]


@pytest.mark.parametrize("operation_id", list(OPS))
def test_sync_method(operation_id: str, client: ClickAmbassador, api: MockAPI) -> None:
    op = OPS[operation_id]
    args = arguments(op)
    result = method_of(client, operation_id)(**args)
    check_request(api, op, args)
    assert isinstance(result, (BaseModel, list, dict, type(None)))
    documented = find(op["method"], api.last.url.path)
    assert documented is not None and documented["operationId"] == operation_id
    paged = "pagination" in success(documented)[1]
    assert isinstance(result, SyncPage) == paged


async def test_async_methods(aclient: AsyncClickAmbassador, api: MockAPI) -> None:
    for operation_id, op in OPS.items():
        args = arguments(op)
        result = await method_of(aclient, operation_id)(**args)
        check_request(api, op, args)
        assert isinstance(result, (BaseModel, list, dict, type(None))), operation_id
        assert not isinstance(result, SyncPage)
    assert isinstance(await aclient.campaigns.list(), AsyncPage)


def test_the_escape_hatch_reaches_every_operation(client: ClickAmbassador, api: MockAPI) -> None:
    for operation_id, op in OPS.items():
        properties = op["inputSchema"]["properties"]
        wire = {p["name"]: sample(properties[p["name"]]) for p in op["params"]}
        body = client.request(operation_id, wire)
        assert "data" in body, operation_id
        assert api.last.method == op["method"]


def test_models_use_python_names_and_keep_cents_whole(client: ClickAmbassador) -> None:
    campaign = client.campaigns.create(name="Launch", type="clipping", budget_cents=250_000)
    assert isinstance(campaign.budget_cents, int)
    assert campaign.created_at.year == 2026
    assert campaign.model_dump(by_alias=True)["budgetCents"] == campaign.budget_cents
