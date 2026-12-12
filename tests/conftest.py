from typing import AsyncIterator, Iterator

import httpx
import pytest

from clickambassador import AsyncClickAmbassador, ClickAmbassador

from .mock_api import MockAPI


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CLICKAMBASSADOR_API_KEY", raising=False)
    monkeypatch.delenv("CLICKAMBASSADOR_BASE_URL", raising=False)


@pytest.fixture(autouse=True)
def sleeps(monkeypatch: pytest.MonkeyPatch) -> list:
    """Retries do not really wait; the delays they asked for are recorded."""
    waited: list = []

    async def fake_async_sleep(seconds: float) -> None:
        waited.append(seconds)

    monkeypatch.setattr("clickambassador._client.time.sleep", waited.append)
    monkeypatch.setattr("clickambassador._client.asyncio.sleep", fake_async_sleep)
    return waited


@pytest.fixture
def api() -> MockAPI:
    return MockAPI()


@pytest.fixture
def client(api: MockAPI) -> Iterator[ClickAmbassador]:
    with ClickAmbassador("ca_org_test", http_client=httpx.Client(transport=httpx.MockTransport(api))) as c:
        yield c


@pytest.fixture
async def aclient(api: MockAPI) -> AsyncIterator[AsyncClickAmbassador]:
    async with AsyncClickAmbassador("ca_cre_test", http_client=httpx.AsyncClient(transport=httpx.MockTransport(api))) as c:
        yield c
