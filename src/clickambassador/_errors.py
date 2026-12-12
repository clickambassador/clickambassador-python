"""Typed errors. Every failure the API answers is an :class:`APIError` subclass chosen by ``error.code``."""

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Type

import httpx


class ClickAmbassadorError(Exception):
    """Base class of everything this package raises."""


class MissingAPIKeyError(ClickAmbassadorError):
    """The operation needs a token and the client has none."""


class APIConnectionError(ClickAmbassadorError):
    """The request never got an answer (DNS, connection, TLS)."""


class APITimeoutError(APIConnectionError):
    """The request timed out."""


class APIResponseValidationError(ClickAmbassadorError):
    """The API answered 2xx with a body that does not match the API document this package was generated from."""


@dataclass(frozen=True)
class ErrorDetail:
    """One invalid field of an ``invalid`` (422) answer."""

    path: str
    message: str


class APIError(ClickAmbassadorError):
    """The API answered with ``{"error": {"code", "message", "details"?}}``."""

    def __init__(
        self,
        message: str,
        *,
        status: int,
        code: str,
        details: Optional[List[ErrorDetail]] = None,
        request_id: Optional[str] = None,
        response: Optional[httpx.Response] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code
        self.details: List[ErrorDetail] = details or []
        self.request_id = request_id
        self.response = response

    def __str__(self) -> str:
        text = f"{self.code} ({self.status}): {self.message}"
        if self.details:
            text += " [" + "; ".join(f"{d.path}: {d.message}" for d in self.details) + "]"
        if self.request_id:
            text += f" (request {self.request_id})"
        return text


class UnauthorizedError(APIError):
    """401 ``unauthorized``: no token, or one that is unknown, revoked or expired."""


class ForbiddenError(APIError):
    """403 ``forbidden``: missing scope, wrong audience, role too low, or the daily spending cap is reached."""


class NotFoundError(APIError):
    """404 ``not_found``: no such thing, or it belongs to another organization or creator."""


class InvalidRequestError(APIError):
    """422 ``invalid``: the input fails its schema (see ``details``) or the domain rejects it."""


class ConflictError(APIError):
    """409 ``conflict``: the state machine refuses, or an Idempotency-Key was reused for a different request."""


class RateLimitedError(APIError):
    """429 ``rate_limited``. ``retry_after`` is the number of seconds the API asked to wait, when it said."""

    retry_after: Optional[float] = None


class UnsupportedError(APIError):
    """501 ``unsupported``: the platform cannot do this."""


class InternalServerError(APIError):
    """5xx ``internal``: a fault on the API's side."""


_BY_CODE: Dict[str, Type[APIError]] = {
    "unauthorized": UnauthorizedError,
    "forbidden": ForbiddenError,
    "not_found": NotFoundError,
    "invalid": InvalidRequestError,
    "conflict": ConflictError,
    "rate_limited": RateLimitedError,
    "unsupported": UnsupportedError,
    "internal": InternalServerError,
}
_CODE_BY_STATUS = {
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    409: "conflict",
    422: "invalid",
    429: "rate_limited",
    501: "unsupported",
}


def parse_retry_after(response: httpx.Response) -> Optional[float]:
    try:
        return max(0.0, float(response.headers["retry-after"]))
    except (KeyError, ValueError):
        return None


def error_from_response(response: httpx.Response) -> APIError:
    """Builds the typed error for a 4xx/5xx answer, whether or not its body is the API's error envelope."""
    error: Any = None
    try:
        body = response.json()
        error = body.get("error") if isinstance(body, dict) else None
    except ValueError:
        pass
    if not isinstance(error, dict):
        error = {}
    status = response.status_code
    code = error.get("code")
    if not isinstance(code, str):
        code = _CODE_BY_STATUS.get(status, "internal" if status >= 500 else "error")
    message = error.get("message")
    if not isinstance(message, str):
        message = response.text[:500] or response.reason_phrase or f"HTTP {status}"
    raw_details = error.get("details")
    details = [
        ErrorDetail(path=str(d.get("path", "")), message=str(d.get("message", "")))
        for d in (raw_details if isinstance(raw_details, list) else [])
        if isinstance(d, dict)
    ]
    # The API sends no request id of its own today; its edge sends CF-Ray.
    request_id = response.headers.get("x-request-id") or response.headers.get("request-id") or response.headers.get("cf-ray")
    exc = _BY_CODE.get(code, APIError)(message, status=status, code=code, details=details, request_id=request_id, response=response)
    if isinstance(exc, RateLimitedError):
        exc.retry_after = parse_retry_after(response)
    return exc
