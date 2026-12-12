"""The API's operations as tool definitions for agent frameworks, and a function that runs a tool call.

    import anthropic
    from clickambassador import ClickAmbassador, tools

    client = ClickAmbassador()                                  # ca_cre_... in CLICKAMBASSADOR_API_KEY
    definitions = tools.anthropic_tools(audience="creator", areas=["marketplace", "campaigns"])
    ...                                                         # the model answers with a tool_use block
    result = tools.call_tool(client, block.name, block.input)   # the decoded JSON answer

A tool is named like the hosted MCP server's (the operation id with dots as underscores, ``campaigns_create``)
and takes one flat input: path, query and body fields together, plus ``dry_run`` and ``idempotency_key`` where
the operation supports them. Built from the operation table generated from the vendored API document.

The whole API is about 200 tools: narrow it with ``audience``, ``areas``, ``operations`` and ``read_only``.
"""

from typing import TYPE_CHECKING, Any, Collection, Dict, List, Mapping, Optional

from typing_extensions import Literal, TypedDict

from ._operations import Operation, operations

if TYPE_CHECKING:
    from ._client import AsyncClickAmbassador, ClickAmbassador

_MAX_DESCRIPTION = 1024  # OpenAI's limit for a function description


class AnthropicTool(TypedDict):
    """A tool for the Anthropic Messages API (``tools=[...]``)."""

    name: str
    description: str
    input_schema: Dict[str, Any]


class OpenAIFunction(TypedDict):
    name: str
    description: str
    parameters: Dict[str, Any]


class OpenAIChatTool(TypedDict):
    """A tool for OpenAI Chat Completions (``tools=[...]``)."""

    type: Literal["function"]
    function: OpenAIFunction


class OpenAIResponsesTool(TypedDict):
    """A tool for the OpenAI Responses API (``tools=[...]``)."""

    type: Literal["function"]
    name: str
    description: str
    parameters: Dict[str, Any]


def tool_name(operation_id: str) -> str:
    """``campaigns.program.check`` -> ``campaigns_program_check``."""
    return operation_id.replace(".", "_")


def _description(op: Operation) -> str:
    text = op["summary"].rstrip(".") + ". " + op["description"]
    notes = []
    if op["flags"]["moneyMovement"]:
        notes.append("Moves money.")
    if op["flags"]["destructive"]:
        notes.append("Destructive: confirm with the person first.")
    if notes:
        text += " " + " ".join(notes)
    return text if len(text) <= _MAX_DESCRIPTION else text[: _MAX_DESCRIPTION - 3] + "..."


def select_operations(
    *,
    audience: Optional[Literal["business", "creator"]] = None,
    areas: Optional[Collection[str]] = None,
    operations_: Optional[Collection[str]] = None,
    read_only: bool = False,
    allow_money_movement: bool = True,
    allow_destructive: bool = True,
) -> List[Operation]:
    """The operations a filter keeps, in the API document's order.

    ``audience`` keeps that audience's operations and the ones for both (``me.get``, tokens, public reads).
    ``areas`` are the area names of the operations index (``campaigns``, ``marketplace``, ``public`` ...).
    """
    if operations_ is not None:
        unknown = set(operations_) - set(operations())
        if unknown:
            raise ValueError(f"Unknown operation id(s): {', '.join(sorted(unknown))}")
    out = []
    for op in operations().values():
        if audience is not None and op["audience"] not in (audience, "any"):
            continue
        if areas is not None and op["area"] not in areas:
            continue
        if operations_ is not None and op["id"] not in operations_:
            continue
        if read_only and op["flags"]["mutates"]:
            continue
        if not allow_money_movement and op["flags"]["moneyMovement"]:
            continue
        if not allow_destructive and op["flags"]["destructive"]:
            continue
        out.append(op)
    return out


def anthropic_tools(
    *,
    audience: Optional[Literal["business", "creator"]] = None,
    areas: Optional[Collection[str]] = None,
    operations: Optional[Collection[str]] = None,
    read_only: bool = False,
    allow_money_movement: bool = True,
    allow_destructive: bool = True,
) -> List[AnthropicTool]:
    """Tool definitions in the Anthropic format: ``{"name", "description", "input_schema"}``."""
    selected = select_operations(
        audience=audience,
        areas=areas,
        operations_=operations,
        read_only=read_only,
        allow_money_movement=allow_money_movement,
        allow_destructive=allow_destructive,
    )
    return [{"name": tool_name(op["id"]), "description": _description(op), "input_schema": op["inputSchema"]} for op in selected]


def openai_tools(
    *,
    audience: Optional[Literal["business", "creator"]] = None,
    areas: Optional[Collection[str]] = None,
    operations: Optional[Collection[str]] = None,
    read_only: bool = False,
    allow_money_movement: bool = True,
    allow_destructive: bool = True,
) -> List[OpenAIChatTool]:
    """Tool definitions in the OpenAI Chat Completions format: ``{"type": "function", "function": {...}}``."""
    selected = select_operations(
        audience=audience,
        areas=areas,
        operations_=operations,
        read_only=read_only,
        allow_money_movement=allow_money_movement,
        allow_destructive=allow_destructive,
    )
    return [
        {"type": "function", "function": {"name": tool_name(op["id"]), "description": _description(op), "parameters": op["inputSchema"]}}
        for op in selected
    ]


def openai_responses_tools(
    *,
    audience: Optional[Literal["business", "creator"]] = None,
    areas: Optional[Collection[str]] = None,
    operations: Optional[Collection[str]] = None,
    read_only: bool = False,
    allow_money_movement: bool = True,
    allow_destructive: bool = True,
) -> List[OpenAIResponsesTool]:
    """Tool definitions in the OpenAI Responses API format: ``{"type": "function", "name", ...}``."""
    selected = select_operations(
        audience=audience,
        areas=areas,
        operations_=operations,
        read_only=read_only,
        allow_money_movement=allow_money_movement,
        allow_destructive=allow_destructive,
    )
    return [
        {"type": "function", "name": tool_name(op["id"]), "description": _description(op), "parameters": op["inputSchema"]}
        for op in selected
    ]


def _resolve(name: str, arguments: Optional[Mapping[str, Any]]) -> "tuple[str, Dict[str, Any], Optional[str], bool]":
    by_name = {tool_name(op_id): op_id for op_id in operations()}
    operation_id = name if name in operations() else by_name.get(name)
    if operation_id is None:
        raise ValueError(f"Unknown tool {name!r}")
    params = dict(arguments or {})
    idempotency_key = params.pop("idempotency_key", None)
    dry_run = bool(params.pop("dry_run", False))
    return operation_id, params, idempotency_key, dry_run


def call_tool(client: "ClickAmbassador", name: str, arguments: Optional[Mapping[str, Any]] = None) -> Any:
    """Runs one tool call (tool name or operation id) and returns the decoded JSON answer.

    Failures raise the client's typed errors; give ``str(error)`` back to the model as the tool result.
    """
    operation_id, params, idempotency_key, dry_run = _resolve(name, arguments)
    return client.request(operation_id, params, idempotency_key=idempotency_key, dry_run=dry_run)


async def acall_tool(client: "AsyncClickAmbassador", name: str, arguments: Optional[Mapping[str, Any]] = None) -> Any:
    """:func:`call_tool` for the asynchronous client."""
    operation_id, params, idempotency_key, dry_run = _resolve(name, arguments)
    return await client.request(operation_id, params, idempotency_key=idempotency_key, dry_run=dry_run)
