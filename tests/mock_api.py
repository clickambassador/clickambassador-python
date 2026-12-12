"""An offline stand-in for the API, derived from the vendored API document.

Every operation answers with a body built from its documented response schema, so the suite checks the whole
generated surface (routing, input encoding, response models) without credentials or network.
"""

import json
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx

SPEC: Dict[str, Any] = json.loads((Path(__file__).parent.parent / "openapi" / "openapi.json").read_text(encoding="utf-8"))
UUID = "3f2b8c1e-5d47-4a9b-8e21-0c6d7f9a1b23"


def resolve(schema: Any) -> Any:
    while isinstance(schema, dict) and "$ref" in schema:
        target: Any = SPEC
        for part in schema["$ref"].lstrip("#/").split("/"):
            target = target[part]
        schema = target
    return schema


def sample(schema: Any) -> Any:
    """A value that satisfies the schema: every property present, first variant of a union."""
    schema = resolve(schema)
    if not isinstance(schema, dict) or not schema:
        return {"anything": 1}
    for key in ("anyOf", "oneOf"):
        if key in schema:
            variants = [v for v in schema[key] if resolve(v).get("type") != "null"]
            return sample(variants[0]) if variants else None
    if "const" in schema:
        return schema["const"]
    if "enum" in schema:
        return schema["enum"][0]
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = next(k for k in kind if k != "null")
    if kind == "string":
        fmt = schema.get("format")
        if fmt == "uuid":
            return UUID
        if fmt == "date-time":
            return "2026-01-02T03:04:05.000Z"
        if fmt == "date":
            return "2026-01-02"
        if fmt == "uri":
            return "https://example.com/x"
        if fmt == "email":
            return "someone@example.com"
        if "pattern" in schema:
            return "abc"
        return "text".ljust(schema.get("minLength", 0), "x")[: schema.get("maxLength", 1000)]
    if kind == "integer":
        return max(int(schema.get("minimum", 0)), int(schema.get("exclusiveMinimum", 0)) + 1, 1)
    if kind == "number":
        return 1.5
    if kind == "boolean":
        return True
    if kind == "null":
        return None
    if kind == "array":
        return [sample(schema.get("items", {}))]
    if kind == "object" or "properties" in schema:
        out = {name: sample(prop) for name, prop in schema.get("properties", {}).items()}
        extra = schema.get("additionalProperties")
        if not out and extra is not False:
            out["key"] = sample(extra) if isinstance(extra, dict) and extra else "value"
        return out
    return {"anything": 1}


def _operations() -> List[Tuple[str, "re.Pattern[str]", str, Dict[str, Any]]]:
    out = []
    for path, item in SPEC["paths"].items():
        pattern = re.compile("^" + re.sub(r"\{\w+\}", "[^/]+", path) + "$")
        for method, op in item.items():
            if method in ("get", "post", "put", "patch", "delete"):
                out.append((method.upper(), pattern, path, op))
    # Literal paths before parameterised ones (/creators/saved before /creators/{id}).
    out.sort(key=lambda entry: entry[2].count("{"))
    return out


OPERATIONS = _operations()


def find(method: str, path: str) -> Optional[Dict[str, Any]]:
    return next((op for m, pattern, _, op in OPERATIONS if m == method and pattern.match(path)), None)


def success(op: Dict[str, Any]) -> Tuple[int, Any]:
    code, response = next((c, r) for c, r in op["responses"].items() if c.startswith("2"))
    return int(code), sample(response["content"]["application/json"]["schema"])


class MockAPI:
    """An ``httpx`` transport handler. Records every request; ``override`` replaces the next answers."""

    def __init__(self) -> None:
        self.requests: List[httpx.Request] = []
        self.queue: List[Callable[[httpx.Request], httpx.Response]] = []

    def push(self, status: int, body: Any = None, headers: Optional[Dict[str, str]] = None) -> None:
        self.queue.append(lambda request: httpx.Response(status, json=body, headers=headers))

    def push_error(self, status: int, code: str, message: str = "nope", **extra: Any) -> None:
        self.push(status, {"error": {"code": code, "message": message, **extra}})

    def push_exception(self, exc: Exception) -> None:
        def fail(request: httpx.Request) -> httpx.Response:
            raise exc

        self.queue.append(fail)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.queue:
            return self.queue.pop(0)(request)
        op = find(request.method, request.url.raw_path.decode().split("?")[0])
        if op is None:
            return httpx.Response(404, json={"error": {"code": "not_found", "message": "No such operation"}})
        if op["security"] and not request.headers.get("authorization", "").startswith("Bearer "):
            return httpx.Response(401, json={"error": {"code": "unauthorized", "message": "Send a valid API token as a Bearer token"}})
        if "text/csv" in request.headers.get("accept", ""):
            return httpx.Response(200, text="creator,views\nada,10\n", headers={"content-type": "text/csv"})
        status, body = success(op)
        headers = {"RateLimit-Limit": "600", "RateLimit-Remaining": "599", "RateLimit-Reset": "30"}
        if request.url.params.get("dry_run") == "true":
            status, headers["X-Dry-Run"] = 200, "true"
        return httpx.Response(status, json=body, headers=headers)

    @property
    def last(self) -> httpx.Request:
        return self.requests[-1]
