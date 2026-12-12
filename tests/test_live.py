"""Against the live API, through endpoints that need no credentials only. Skipped when it cannot be reached."""

import runpy
from pathlib import Path

import httpx
import pytest

from clickambassador import DEFAULT_BASE_URL, ClickAmbassador, UnauthorizedError, operations

EXAMPLES = Path(__file__).parent.parent / "examples"


def _reachable() -> bool:
    try:
        return httpx.get(f"{DEFAULT_BASE_URL}/api/v1/operations", timeout=10).status_code == 200
    except httpx.HTTPError:
        return False


pytestmark = [pytest.mark.live, pytest.mark.skipif(not _reachable(), reason="the live API is not reachable")]


@pytest.mark.parametrize("example", ["public_marketplace.py", "agent_tools.py"])
def test_the_credential_free_examples_run(example: str, capsys: pytest.CaptureFixture[str]) -> None:
    runpy.run_path(str(EXAMPLES / example), run_name="__main__")
    assert capsys.readouterr().out.strip()


def test_public_reads_parse_into_the_generated_models() -> None:
    with ClickAmbassador() as client:
        assert client.operations.list()
        assert client.public.categories.list()[0].slug
        for page in (client.public.campaigns.list(), client.public.companies.list(), client.public.creators.list()):
            assert page.pagination.page == 1
            list(page)  # walks every page there is


def test_an_invalid_token_is_a_typed_401() -> None:
    with ClickAmbassador("ca_cre_not_a_real_token") as client, pytest.raises(UnauthorizedError) as caught:
        client.me.get()
    assert caught.value.status == 401 and caught.value.code == "unauthorized"


def test_the_vendored_document_lists_operations_the_live_api_still_has() -> None:
    """Additions are fine (the daily sync picks them up); an operation that disappeared would be a break."""
    live = {op["id"] for op in httpx.get(f"{DEFAULT_BASE_URL}/api/v1/operations", timeout=20).json()["data"]}
    assert not set(operations()) - live
