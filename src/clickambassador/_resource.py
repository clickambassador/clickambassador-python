"""Base classes of the generated resource namespaces."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ._client import AsyncClickAmbassador, ClickAmbassador


class SyncResource:
    _client: "ClickAmbassador"

    def __init__(self, client: "ClickAmbassador") -> None:
        self._client = client


class AsyncResource:
    _client: "AsyncClickAmbassador"

    def __init__(self, client: "AsyncClickAmbassador") -> None:
        self._client = client
