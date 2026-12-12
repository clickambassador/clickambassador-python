"""The operation table generated from the API document (``_generated/operations.json``), loaded on first use."""

import json
from functools import cache
from importlib import resources
from typing import Any, Dict, List, Optional

from typing_extensions import Literal, TypedDict


class OperationFlags(TypedDict):
    mutates: bool
    idempotent: bool
    destructive: bool
    moneyMovement: bool


OperationParam = TypedDict("OperationParam", {"name": str, "py": str, "in": Literal["path", "query", "body"], "required": bool})


class Operation(TypedDict):
    """One API operation, as the API document describes it."""

    id: str
    audience: Literal["business", "creator", "any"]
    area: str
    scopes: List[str]
    method: str
    path: str
    summary: str
    description: str
    flags: OperationFlags
    dryRun: bool
    public: bool
    hasBody: bool
    pageParam: Optional[str]
    params: List[OperationParam]
    inputSchema: Dict[str, Any]


@cache
def operations() -> Dict[str, Operation]:
    """Every operation by id (``campaigns.create``), in the API document's order."""
    text = resources.files("clickambassador._generated").joinpath("operations.json").read_text(encoding="utf-8")
    return {op["id"]: op for op in json.loads(text)}
