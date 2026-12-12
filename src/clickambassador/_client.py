"""The clients: configuration, auth, idempotency keys, retries, error mapping and response parsing.

Hand-written. The resource namespaces (``client.campaigns`` ...) are generated and mixed in from ``_generated``.
"""

import asyncio
import datetime as dt
import os
import random
import time
import uuid
from functools import cache
from typing import Any, Dict, Mapping, NamedTuple, Optional, Tuple, Union
from urllib.parse import quote

import httpx
from pydantic import BaseModel, TypeAdapter, ValidationError

from ._errors import (
    APIConnectionError,
    APIResponseValidationError,
    APITimeoutError,
    ClickAmbassadorError,
    MissingAPIKeyError,
    error_from_response,
    parse_retry_after,
)
from ._generated.async_resources import AsyncRootResource
from ._generated.resources import RootResource
from ._operations import Operation, operations
from ._types import NOT_GIVEN, NotGiven, RequestOptions
from ._version import __version__

DEFAULT_BASE_URL = "https://clickambassador.com"
DEFAULT_TIMEOUT = httpx.Timeout(30.0, connect=10.0)
DEFAULT_MAX_RETRIES = 2
USER_AGENT = f"clickambassador-python/{__version__}"

_MAX_BACKOFF_SECONDS = 8.0
_MAX_RETRY_AFTER_SECONDS = 60.0


class _Prepared(NamedTuple):
    method: str
    url: str
    params: Dict[str, str]
    headers: Dict[str, str]
    body: Any  # NOT_GIVEN when the operation takes no body
    timeout: Union[float, httpx.Timeout, None]
    max_retries: int
    retry_safe: bool
    query: Dict[str, Any]  # the caller's query without dry_run, kept to ask for the next page


def _jsonable(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json", by_alias=True, exclude_unset=True)
    if isinstance(value, Mapping):
        return {str(k): _jsonable(v) for k, v in value.items() if not isinstance(v, NotGiven)}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (dt.datetime, dt.date)):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        # Money is integer cents; a whole float must never go out as 10.0.
        return int(value)
    return value


def _query_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dt.datetime, dt.date)):
        return value.isoformat()
    return str(value)


@cache
def _adapter(tp: Any) -> "TypeAdapter[Any]":
    return TypeAdapter(tp)


def _retry_delay(attempt: int, response: Optional[httpx.Response]) -> float:
    """Seconds to wait before retry number ``attempt`` (0-based): Retry-After when sent, else backoff with jitter."""
    retry_after = parse_retry_after(response) if response is not None else None
    if retry_after is not None:
        return min(retry_after, _MAX_RETRY_AFTER_SECONDS)
    return min(0.5 * 2.0**attempt, _MAX_BACKOFF_SECONDS) * (0.5 + random.random() / 2)


def _retryable_status(status: int) -> bool:
    return status == 429 or (status >= 500 and status != 501)


def _split_params(op: Operation, params: Optional[Mapping[str, Any]]) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    """Sorts one flat input into path, query and body, by the API's names or their Python spellings."""
    where: Dict[str, Tuple[str, str]] = {}
    for p in op["params"]:
        where[p["py"]] = (p["in"], p["name"])
        where[p["name"]] = (p["in"], p["name"])
    out: Dict[str, Dict[str, Any]] = {"path": {}, "query": {}, "body": {}}
    for key, value in (params or {}).items():
        if key in where:
            place, name = where[key]
            out[place][name] = value
        elif op["hasBody"]:
            out["body"][key] = value
        else:
            raise ValueError(f"{op['id']} takes no parameter named {key!r}")
    missing = [p["name"] for p in op["params"] if p["in"] == "path" and p["name"] not in out["path"]]
    if missing:
        raise ValueError(f"{op['id']} needs the path parameter(s): {', '.join(missing)}")
    return out["path"], out["query"], out["body"]


class _BaseClient:
    def __init__(
        self,
        api_key: Optional[str],
        base_url: Optional[str],
        timeout: Union[float, httpx.Timeout, None],
        max_retries: int,
        default_headers: Optional[Mapping[str, str]],
    ) -> None:
        self.api_key = api_key or os.environ.get("CLICKAMBASSADOR_API_KEY") or None
        self.base_url = (base_url or os.environ.get("CLICKAMBASSADOR_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries
        self._default_headers = dict(default_headers or {})

    def __repr__(self) -> str:
        # Never the token itself.
        return f"{type(self).__name__}(base_url={self.base_url!r}, api_key={'set' if self.api_key else 'not set'})"

    def _prepare(
        self,
        method: str,
        path: str,
        path_params: Optional[Mapping[str, Any]],
        query: Optional[Mapping[str, Any]],
        body: Any,
        public: bool,
        mutates: bool,
        idempotent: bool,
        idempotency_key: Optional[str],
        dry_run: bool,
        options: Optional[RequestOptions],
        accept: Optional[str],
    ) -> _Prepared:
        if not public and not self.api_key:
            raise MissingAPIKeyError(
                "This operation needs an API token: pass api_key=... or set CLICKAMBASSADOR_API_KEY "
                "(ca_org_... for a business, ca_cre_... for a creator)"
            )
        for name, value in (path_params or {}).items():
            if value is None or str(value) == "":
                raise ValueError(f"Path parameter {name!r} must not be empty")
            path = path.replace("{" + name + "}", quote(str(value), safe=""))
        kept = {k: v for k, v in (query or {}).items() if v is not None and not isinstance(v, NotGiven)}
        params = {k: _query_value(v) for k, v in kept.items()}
        if dry_run:
            params["dry_run"] = "true"
        headers = {"Accept": accept or "application/json", "User-Agent": USER_AGENT}
        # The token is not sent to operations that need no credentials.
        if not public and self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        if mutates:
            headers["Idempotency-Key"] = idempotency_key or str(uuid.uuid4())
        headers.update(self._default_headers)
        options = options or {}
        headers.update(options.get("headers") or {})
        return _Prepared(
            method=method,
            url=self.base_url + path,
            params=params,
            headers=headers,
            body=NOT_GIVEN if body is None else _jsonable(body),
            timeout=options.get("timeout", self.timeout),
            max_retries=options.get("max_retries", self.max_retries),
            # Blind retries only where a repeat cannot act twice.
            retry_safe=method == "GET" or idempotent or "Idempotency-Key" in headers,
            query=kept,
        )

    @staticmethod
    def _parse(response: httpx.Response, cast_to: Any, unwrap: bool, accept: Optional[str]) -> Any:
        if accept and accept != "application/json":
            return response.text
        try:
            payload = response.json()
        except ValueError as exc:
            raise APIResponseValidationError(f"The API answered {response.status_code} with a body that is not JSON") from exc
        if cast_to is None:
            return payload
        try:
            if unwrap:
                payload = payload["data"]
            return _adapter(cast_to).validate_python(payload)
        except (ValidationError, KeyError, TypeError) as exc:
            raise APIResponseValidationError(f"The API's answer does not match {getattr(cast_to, '__name__', cast_to)}: {exc}") from exc

    @staticmethod
    def _operation(operation_id: str, dry_run: bool) -> Operation:
        op = operations().get(operation_id)
        if op is None:
            raise ValueError(f"Unknown operation id {operation_id!r}; see clickambassador.operations()")
        if dry_run and not op["dryRun"]:
            raise ValueError(f"{operation_id} does not support dry_run")
        return op


class ClickAmbassador(_BaseClient, RootResource):
    """Synchronous client.

    ``api_key`` falls back to ``CLICKAMBASSADOR_API_KEY`` and ``base_url`` to ``CLICKAMBASSADOR_BASE_URL``. An
    organization token (``ca_org_...``) acts as a business, a personal token (``ca_cre_...``) as a creator; the
    public marketplace reads under ``client.public`` need no token at all.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        *,
        base_url: Optional[str] = None,
        timeout: Union[float, httpx.Timeout, None] = DEFAULT_TIMEOUT,
        max_retries: int = DEFAULT_MAX_RETRIES,
        default_headers: Optional[Mapping[str, str]] = None,
        http_client: Optional[httpx.Client] = None,
    ) -> None:
        _BaseClient.__init__(self, api_key, base_url, timeout, max_retries, default_headers)
        self._http = http_client or httpx.Client()
        RootResource.__init__(self, self)

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "ClickAmbassador":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def request(
        self,
        operation_id: str,
        params: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        dry_run: bool = False,
        request_options: Optional[RequestOptions] = None,
    ) -> Any:
        """Calls any operation by id with one flat input (path, query and body fields together).

        The escape hatch for operations newer than this package's typed surface. Returns the decoded JSON body
        (``{"data": ...}``) without model validation; auth, idempotency, retries and errors are the same.
        """
        op = self._operation(operation_id, dry_run)
        path_params, query, body = _split_params(op, params)
        return self._request(
            op["method"],
            op["path"],
            path_params=path_params,
            query=query,
            body=body if op["hasBody"] else None,
            public=op["public"],
            mutates=op["flags"]["mutates"],
            idempotent=op["flags"]["idempotent"],
            idempotency_key=idempotency_key,
            dry_run=dry_run,
            options=request_options,
        )

    def _request(
        self,
        method: str,
        path: str,
        *,
        path_params: Optional[Mapping[str, Any]] = None,
        query: Optional[Mapping[str, Any]] = None,
        body: Any = None,
        public: bool = False,
        mutates: bool = False,
        idempotent: bool = False,
        idempotency_key: Optional[str] = None,
        dry_run: bool = False,
        options: Optional[RequestOptions] = None,
        cast_to: Any = None,
        unwrap: bool = True,
        paged: bool = False,
        page_param: Optional[str] = None,
        accept: Optional[str] = None,
    ) -> Any:
        req = self._prepare(method, path, path_params, query, body, public, mutates, idempotent, idempotency_key, dry_run, options, accept)
        response = self._send(req)
        if not paged:
            return self._parse(response, cast_to, unwrap, accept)
        page = self._parse(response, cast_to, False, accept)
        page._bind(
            lambda next_query: self._request(
                method,
                path,
                path_params=path_params,
                query=next_query,
                public=public,
                options=options,
                cast_to=cast_to,
                paged=True,
                page_param=page_param,
            ),
            req.query,
            page_param,
        )
        return page

    def _send(self, req: _Prepared) -> httpx.Response:
        kwargs: Dict[str, Any] = {} if isinstance(req.body, NotGiven) else {"json": req.body}
        attempt = 0
        while True:
            can_retry = req.retry_safe and attempt < req.max_retries
            try:
                response = self._http.request(req.method, req.url, params=req.params, headers=req.headers, timeout=req.timeout, **kwargs)
            except httpx.TransportError as exc:
                if can_retry:
                    time.sleep(_retry_delay(attempt, None))
                    attempt += 1
                    continue
                if isinstance(exc, httpx.TimeoutException):
                    raise APITimeoutError(f"{req.method} {req.url} timed out") from exc
                raise APIConnectionError(f"{req.method} {req.url} failed: {exc}") from exc
            if response.status_code < 400:
                return response
            if can_retry and _retryable_status(response.status_code):
                time.sleep(_retry_delay(attempt, response))
                attempt += 1
                continue
            raise error_from_response(response)


class AsyncClickAmbassador(_BaseClient, AsyncRootResource):
    """Asynchronous client: the same surface as :class:`ClickAmbassador`, with awaitable methods."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        *,
        base_url: Optional[str] = None,
        timeout: Union[float, httpx.Timeout, None] = DEFAULT_TIMEOUT,
        max_retries: int = DEFAULT_MAX_RETRIES,
        default_headers: Optional[Mapping[str, str]] = None,
        http_client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        _BaseClient.__init__(self, api_key, base_url, timeout, max_retries, default_headers)
        self._http = http_client or httpx.AsyncClient()
        AsyncRootResource.__init__(self, self)

    async def close(self) -> None:
        await self._http.aclose()

    async def __aenter__(self) -> "AsyncClickAmbassador":
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self.close()

    async def request(
        self,
        operation_id: str,
        params: Optional[Mapping[str, Any]] = None,
        *,
        idempotency_key: Optional[str] = None,
        dry_run: bool = False,
        request_options: Optional[RequestOptions] = None,
    ) -> Any:
        """Calls any operation by id with one flat input. See :meth:`ClickAmbassador.request`."""
        op = self._operation(operation_id, dry_run)
        path_params, query, body = _split_params(op, params)
        return await self._request(
            op["method"],
            op["path"],
            path_params=path_params,
            query=query,
            body=body if op["hasBody"] else None,
            public=op["public"],
            mutates=op["flags"]["mutates"],
            idempotent=op["flags"]["idempotent"],
            idempotency_key=idempotency_key,
            dry_run=dry_run,
            options=request_options,
        )

    async def _request(
        self,
        method: str,
        path: str,
        *,
        path_params: Optional[Mapping[str, Any]] = None,
        query: Optional[Mapping[str, Any]] = None,
        body: Any = None,
        public: bool = False,
        mutates: bool = False,
        idempotent: bool = False,
        idempotency_key: Optional[str] = None,
        dry_run: bool = False,
        options: Optional[RequestOptions] = None,
        cast_to: Any = None,
        unwrap: bool = True,
        paged: bool = False,
        page_param: Optional[str] = None,
        accept: Optional[str] = None,
    ) -> Any:
        req = self._prepare(method, path, path_params, query, body, public, mutates, idempotent, idempotency_key, dry_run, options, accept)
        response = await self._send(req)
        if not paged:
            return self._parse(response, cast_to, unwrap, accept)
        page = self._parse(response, cast_to, False, accept)
        page._bind(
            lambda next_query: self._request(
                method,
                path,
                path_params=path_params,
                query=next_query,
                public=public,
                options=options,
                cast_to=cast_to,
                paged=True,
                page_param=page_param,
            ),
            req.query,
            page_param,
        )
        return page

    async def _send(self, req: _Prepared) -> httpx.Response:
        kwargs: Dict[str, Any] = {} if isinstance(req.body, NotGiven) else {"json": req.body}
        attempt = 0
        while True:
            can_retry = req.retry_safe and attempt < req.max_retries
            try:
                response = await self._http.request(
                    req.method, req.url, params=req.params, headers=req.headers, timeout=req.timeout, **kwargs
                )
            except httpx.TransportError as exc:
                if can_retry:
                    await asyncio.sleep(_retry_delay(attempt, None))
                    attempt += 1
                    continue
                if isinstance(exc, httpx.TimeoutException):
                    raise APITimeoutError(f"{req.method} {req.url} timed out") from exc
                raise APIConnectionError(f"{req.method} {req.url} failed: {exc}") from exc
            if response.status_code < 400:
                return response
            if can_retry and _retryable_status(response.status_code):
                await asyncio.sleep(_retry_delay(attempt, response))
                attempt += 1
                continue
            raise error_from_response(response)


__all__ = ["AsyncClickAmbassador", "ClickAmbassador", "ClickAmbassadorError"]
