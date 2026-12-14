import re
from typing import Any, Dict, List

import httpx
import pytest

from clickambassador import AsyncClickAmbassador, ClickAmbassador, device, operations, tools

from .mock_api import UUID, MockAPI


def test_every_operation_is_a_valid_tool_in_each_format() -> None:
    anthropic, chat, responses = tools.anthropic_tools(), tools.openai_tools(), tools.openai_responses_tools()
    assert len(anthropic) == len(chat) == len(responses) == len(operations())
    names = [t["name"] for t in anthropic]
    assert len(set(names)) == len(names)
    for a, c, r in zip(anthropic, chat, responses):
        assert re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", a["name"])
        assert a["name"] == c["function"]["name"] == r["name"]
        assert 0 < len(a["description"]) <= 1024
        schema = a["input_schema"]
        assert schema is c["function"]["parameters"] is r["parameters"]
        assert schema["type"] == "object" and "$ref" not in str(schema)
        assert not {"oneOf", "anyOf", "allOf"} & set(schema)  # not allowed at the top level
        assert set(schema.get("required", [])) <= set(schema["properties"])
        assert c["type"] == r["type"] == "function"


def test_filters() -> None:
    creator = {t["name"] for t in tools.anthropic_tools(audience="creator")}
    assert {"me_get", "creator_campaigns_join", "public_campaigns_list"} <= creator and "campaigns_create" not in creator
    read_only = tools.select_operations(audience="business", read_only=True)
    assert read_only and not any(op["flags"]["mutates"] for op in read_only)
    assert not any(op["flags"]["moneyMovement"] for op in tools.select_operations(allow_money_movement=False))
    assert [t["name"] for t in tools.anthropic_tools(operations=["campaigns.fund"])] == ["campaigns_fund"]
    assert {op["area"] for op in tools.select_operations(areas=["public"])} == {"public"}
    with pytest.raises(ValueError):
        tools.anthropic_tools(operations=["nope.nope"])


def test_tool_schemas_offer_dry_run_and_idempotency_only_where_they_apply() -> None:
    by_name = {t["name"]: t["input_schema"]["properties"] for t in tools.anthropic_tools()}
    assert {"dry_run", "idempotency_key"} <= set(by_name["campaigns_publish"])
    assert "dry_run" not in by_name["campaigns_refund"] and "idempotency_key" in by_name["campaigns_refund"]
    assert not {"dry_run", "idempotency_key"} & set(by_name["campaigns_list"])


def test_call_tool(client: ClickAmbassador, api: MockAPI) -> None:
    result = tools.call_tool(client, "campaigns_publish", {"id": UUID, "dry_run": True, "idempotency_key": "k1"})
    assert "data" in result
    assert api.last.url.path == f"/api/v1/campaigns/{UUID}/publish"
    assert api.last.url.params["dry_run"] == "true" and api.last.headers["idempotency-key"] == "k1"
    assert api.last.content in (b"", b"{}")
    with pytest.raises(ValueError):
        tools.call_tool(client, "not_a_tool", {})


async def test_acall_tool(aclient: AsyncClickAmbassador, api: MockAPI) -> None:
    assert "data" in await tools.acall_tool(aclient, "creator.campaigns.list", {"limit": 1})
    assert api.last.url.params["limit"] == "1"


def test_device_login() -> None:
    answers: List[httpx.Response] = [
        httpx.Response(
            200,
            json={
                "device_code": "dc",
                "user_code": "ABCD-EFGH",
                "verification_uri": "https://x/device",
                "verification_uri_complete": "https://x/device?user_code=ABCD-EFGH",
                "expires_in": 600,
                "interval": 5,
            },
        ),
        httpx.Response(400, json={"error": "authorization_pending", "error_description": "Waiting for approval"}),
        httpx.Response(
            200,
            json={
                "access_token": "ca_cre_secret",
                "token_type": "Bearer",
                "scope": "campaigns:read",
                "audience": "creator",
                "token": {"id": "t1"},
            },
        ),
        httpx.Response(400, json={"error": "access_denied", "error_description": "The request was denied"}),
    ]
    seen: List[Dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        seen.append({"path": request.url.path, **json.loads(request.content)})
        return answers.pop(0)

    http = httpx.Client(transport=httpx.MockTransport(handler))
    waited: List[float] = []
    code = device.start("Test agent", audience="creator", scopes=["campaigns:read"], http_client=http)
    assert seen[0] == {"path": "/api/v1/auth/device/code", "client_name": "Test agent", "audience": "creator", "scopes": ["campaigns:read"]}
    assert "dc" not in repr(code)
    token = device.wait(code, http_client=http, sleep=waited.append)
    assert token.access_token == "ca_cre_secret" and "ca_cre_secret" not in repr(token)
    assert waited == [5.5, 5.5] and seen[1]["device_code"] == "dc"
    with pytest.raises(device.DeviceLoginError) as caught:
        device.poll("dc", http_client=http)
    assert caught.value.code == "access_denied"
