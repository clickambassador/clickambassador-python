"""Official Python SDK for the Click Ambassador API (https://clickambassador.com/developers).

from clickambassador import ClickAmbassador

client = ClickAmbassador()            # token from CLICKAMBASSADOR_API_KEY
for campaign in client.campaigns.list(status="active"):
    print(campaign.name, campaign.budget_cents)
"""

from . import device, tools, types
from ._client import DEFAULT_BASE_URL, DEFAULT_MAX_RETRIES, DEFAULT_TIMEOUT, AsyncClickAmbassador, ClickAmbassador
from ._errors import (
    APIConnectionError,
    APIError,
    APIResponseValidationError,
    APITimeoutError,
    ClickAmbassadorError,
    ConflictError,
    ErrorDetail,
    ForbiddenError,
    InternalServerError,
    InvalidRequestError,
    MissingAPIKeyError,
    NotFoundError,
    RateLimitedError,
    UnauthorizedError,
    UnsupportedError,
)
from ._generated import API_DOCUMENT_SHA256, API_VERSION
from ._operations import Operation, operations
from ._pagination import AsyncPage, PageInfo, SyncPage
from ._types import NOT_GIVEN, NotGiven, RequestOptions
from ._version import __version__

__all__ = [
    "API_DOCUMENT_SHA256",
    "API_VERSION",
    "DEFAULT_BASE_URL",
    "DEFAULT_MAX_RETRIES",
    "DEFAULT_TIMEOUT",
    "NOT_GIVEN",
    "APIConnectionError",
    "APIError",
    "APIResponseValidationError",
    "APITimeoutError",
    "AsyncClickAmbassador",
    "AsyncPage",
    "ClickAmbassador",
    "ClickAmbassadorError",
    "ConflictError",
    "ErrorDetail",
    "ForbiddenError",
    "InternalServerError",
    "InvalidRequestError",
    "MissingAPIKeyError",
    "NotFoundError",
    "NotGiven",
    "Operation",
    "PageInfo",
    "RateLimitedError",
    "RequestOptions",
    "SyncPage",
    "UnauthorizedError",
    "UnsupportedError",
    "__version__",
    "device",
    "operations",
    "tools",
    "types",
]
