"""Device login (RFC 8628): get a token for a person without handling their password.

    from clickambassador import device

    code = device.start("My agent", audience="creator", scopes=["campaigns:read"])
    print("Open", code.verification_uri_complete)
    token = device.wait(code)          # blocks until the person approves at clickambassador.com/device
    client = ClickAmbassador(token.access_token)

The token is in the first successful answer and never again: store it somewhere safe, never in logs.
"""

import os
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Optional, Sequence

import httpx
from typing_extensions import Literal

from ._client import DEFAULT_BASE_URL, USER_AGENT
from ._errors import ClickAmbassadorError

_GRANT = "urn:ietf:params:oauth:grant-type:device_code"


class DeviceLoginError(ClickAmbassadorError):
    """The device flow failed. ``code`` is OAuth's: ``access_denied``, ``expired_token``, ``invalid_grant``, ``invalid_request`` ..."""

    def __init__(self, code: str, description: str) -> None:
        super().__init__(f"{code}: {description}")
        self.code = code
        self.description = description


@dataclass(frozen=True)
class DeviceCode:
    """What :func:`start` returns: show ``user_code`` and ``verification_uri`` (or the complete link) to the person."""

    device_code: str = field(repr=False)
    user_code: str
    verification_uri: str
    verification_uri_complete: str
    expires_in: int
    interval: int


@dataclass(frozen=True)
class DeviceToken:
    """What :func:`wait` returns. ``access_token`` is the API token (``ca_org_...`` or ``ca_cre_...``)."""

    access_token: str = field(repr=False)
    audience: str
    scope: str
    expires_in: Optional[int]
    token: Dict[str, Any]


def _post(path: str, body: Dict[str, Any], base_url: Optional[str], http_client: Optional[httpx.Client]) -> httpx.Response:
    url = (base_url or os.environ.get("CLICKAMBASSADOR_BASE_URL") or DEFAULT_BASE_URL).rstrip("/") + path
    send = (http_client or httpx).post
    try:
        return send(url, json=body, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}, timeout=30.0)
    except httpx.TransportError as exc:
        raise ClickAmbassadorError(f"POST {url} failed: {exc}") from exc


def _oauth_error(response: httpx.Response) -> DeviceLoginError:
    try:
        body = response.json()
    except ValueError:
        body = {}
    error = body.get("error") if isinstance(body, dict) else None
    if isinstance(error, dict):  # the API's own envelope, e.g. an invalid scope
        return DeviceLoginError(str(error.get("code", "invalid_request")), str(error.get("message", "")))
    return DeviceLoginError(
        str(error or f"http_{response.status_code}"), str(body.get("error_description", "") if isinstance(body, dict) else "")
    )


def start(
    client_name: str,
    *,
    audience: Literal["business", "creator"],
    scopes: Sequence[str],
    base_url: Optional[str] = None,
    http_client: Optional[httpx.Client] = None,
) -> DeviceCode:
    """Asks for a token. Needs no credentials. The person then approves (and may narrow) the scopes in the browser."""
    response = _post(
        "/api/v1/auth/device/code", {"client_name": client_name, "audience": audience, "scopes": list(scopes)}, base_url, http_client
    )
    if response.status_code >= 400:
        raise _oauth_error(response)
    body = response.json()
    return DeviceCode(
        device_code=body["device_code"],
        user_code=body["user_code"],
        verification_uri=body["verification_uri"],
        verification_uri_complete=body.get("verification_uri_complete", body["verification_uri"]),
        expires_in=int(body["expires_in"]),
        interval=int(body.get("interval", 5)),
    )


def poll(device_code: str, *, base_url: Optional[str] = None, http_client: Optional[httpx.Client] = None) -> Optional[DeviceToken]:
    """One poll: the token once the person approved, ``None`` while they have not. Raises when denied or expired."""
    response = _post("/api/v1/auth/device/token", {"grant_type": _GRANT, "device_code": device_code}, base_url, http_client)
    if response.status_code >= 400:
        error = _oauth_error(response)
        if error.code in ("authorization_pending", "slow_down"):
            return None
        raise error
    body = response.json()
    return DeviceToken(
        access_token=body["access_token"],
        audience=body.get("audience", ""),
        scope=body.get("scope", ""),
        expires_in=body.get("expires_in"),
        token=body.get("token") or {},
    )


def wait(
    code: DeviceCode,
    *,
    base_url: Optional[str] = None,
    http_client: Optional[httpx.Client] = None,
    sleep: Callable[[float], None] = time.sleep,
) -> DeviceToken:
    """Polls at the interval the API asked for until the person answers or the code expires."""
    deadline = time.monotonic() + code.expires_in
    while time.monotonic() < deadline:
        sleep(code.interval + 0.5)  # a poll sooner than the interval is answered slow_down
        token = poll(code.device_code, base_url=base_url, http_client=http_client)
        if token is not None:
            return token
    raise DeviceLoginError("expired_token", "The device code expired; start again")
