"""Small shared types: the "not given" sentinel and per-request options."""

from typing import Dict, Union

import httpx
from typing_extensions import Literal, TypedDict, final


@final
class NotGiven:
    """Marks an argument that was left out, as distinct from an explicit ``None`` (JSON ``null``)."""

    _instance = None

    def __new__(cls) -> "NotGiven":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __bool__(self) -> Literal[False]:
        return False

    def __repr__(self) -> str:
        return "NOT_GIVEN"


NOT_GIVEN = NotGiven()


class RequestOptions(TypedDict, total=False):
    """Overrides for one call."""

    timeout: Union[float, httpx.Timeout, None]
    max_retries: int
    headers: Dict[str, str]
