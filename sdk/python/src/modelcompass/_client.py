from __future__ import annotations

import asyncio
import os
import random
import time
import uuid
from dataclasses import dataclass
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel
from pydantic import ValidationError as PydanticValidationError

from ._version import __version__
from .exceptions import (
    ModelCompassAPIError,
    ModelCompassConnectionError,
    ModelCompassTimeoutError,
    error_from_response,
)

DEFAULT_API_BASE_URL = "http://127.0.0.1:8000/model-compass/api/v1"
RETRYABLE_STATUS_CODES = frozenset({408, 429, 500, 502, 503, 504})
MAX_RETRY_AFTER_SECONDS = 30.0

TModel = TypeVar("TModel", bound=BaseModel)


def resolve_base_url(base_url: str | None) -> str:
    raw = (base_url or os.environ.get("MODELCOMPASS_API_BASE_URL") or DEFAULT_API_BASE_URL).strip()
    if not raw.startswith(("http://", "https://")):
        raise ValueError(f"base_url must start with http:// or https://, got {raw!r}")
    return raw.rstrip("/") + "/"


def server_health_url(api_base_url: str) -> str:
    root = api_base_url.rstrip("/")
    if root.endswith("/api/v1"):
        root = root[: -len("/api/v1")]
    return f"{root}/healthz"


def payload_dict(payload: Any) -> dict[str, Any]:
    if isinstance(payload, BaseModel):
        return payload.model_dump(mode="json", exclude_unset=True)
    return dict(payload)


def parse_model(model_cls: type[TModel], payload: Any, request_id: str | None) -> TModel:
    try:
        return model_cls.model_validate(payload)
    except PydanticValidationError as exc:
        raise ModelCompassAPIError(
            "Response from ModelCompass did not match expected schema.",
            status_code=200,
            code="INVALID_RESPONSE",
            details={"errors": exc.errors()},
            request_id=request_id,
        ) from exc


@dataclass
class RawResult:
    status_code: int
    data: Any
    headers: dict[str, str]
    request_id: str | None


def _retry_delay(response_or_exc: httpx.Response | None, retry_index: int) -> float:
    if response_or_exc is not None:
        retry_after_ms = response_or_exc.headers.get("retry-after-ms")
        if retry_after_ms is not None:
            try:
                value = float(retry_after_ms) / 1000.0
                if 0 <= value <= MAX_RETRY_AFTER_SECONDS:
                    return value
            except ValueError:
                pass
        retry_after = response_or_exc.headers.get("retry-after")
        if retry_after is not None:
            try:
                value = float(retry_after)
                if 0 <= value <= MAX_RETRY_AFTER_SECONDS:
                    return value
            except ValueError:
                pass
    base: float = float(min(5.0, 0.5 * (2**retry_index)))
    return float(base * random.uniform(0.5, 1.5))


def _decode_success(response: httpx.Response, request_id: str) -> RawResult:
    headers = {str(k): str(v) for k, v in response.headers.items()}
    if response.status_code == 204:
        return RawResult(204, None, headers, request_id)
    try:
        data = response.json()
    except ValueError as exc:
        raise ModelCompassAPIError(
            "ModelCompass returned a non-JSON response body.",
            status_code=response.status_code,
            code="INVALID_RESPONSE",
            request_id=request_id,
        ) from exc
    return RawResult(response.status_code, data, headers, request_id)


class SyncTransport:
    def __init__(
        self,
        base_url: str,
        *,
        token: str | None = None,
        timeout: float = 10.0,
        max_retries: int = 2,
        default_headers: dict[str, str] | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url
        self.timeout = float(timeout)
        self.max_retries = max(0, int(max_retries))
        self._owns_client = http_client is None
        headers = {
            "Accept": "application/json",
            "User-Agent": f"modelcompass-python/{__version__}",
        }
        if default_headers:
            headers.update(default_headers)
        if token is None:
            token = os.environ.get("MODELCOMPASS_TOKEN")
        if token and not any(key.lower() == "authorization" for key in headers):
            headers["Authorization"] = f"Bearer {token}"
        self._client = http_client or httpx.Client(
            base_url=base_url, headers=headers, follow_redirects=False
        )
        if http_client is not None and (token or default_headers):
            self._client.headers.update(headers)

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def request(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        timeout: float | None = None,
        retryable: bool | None = None,
        allow_not_modified: bool = False,
    ) -> RawResult:
        if retryable is None:
            retryable = method.upper() == "GET"
        can_retry = retryable or (
            method.upper() == "POST" and (headers or {}).get("Idempotency-Key") is not None
        )
        request_id = str(uuid.uuid4())
        req_headers = {"X-Client-Request-Id": request_id}
        if headers:
            req_headers.update(headers)
        effective_timeout = self.timeout if timeout is None else float(timeout)

        for attempt in range(self.max_retries + 1):
            response: httpx.Response | None = None
            try:
                url = path if path.startswith(("http://", "https://")) else self.base_url + path
                response = self._client.request(
                    method,
                    url,
                    json=json,
                    params=params,
                    headers=req_headers,
                    timeout=effective_timeout,
                )
            except httpx.TimeoutException as exc:
                if can_retry and attempt < self.max_retries:
                    time.sleep(_retry_delay(None, attempt))
                    continue
                raise ModelCompassTimeoutError(
                    "ModelCompass request timed out after "
                    + f"{effective_timeout:.1f}s: {method} {path}",
                    request_id=request_id,
                ) from exc
            except httpx.TransportError as exc:
                if can_retry and attempt < self.max_retries:
                    time.sleep(_retry_delay(None, attempt))
                    continue
                raise ModelCompassConnectionError(
                    f"Could not connect to ModelCompass: {type(exc).__name__}: {method} {path}",
                    request_id=request_id,
                ) from exc

            if response.status_code == 304 and allow_not_modified:
                resp_headers = {str(k): str(v) for k, v in response.headers.items()}
                return RawResult(304, None, resp_headers, request_id)

            if response.status_code >= 400:
                if (
                    can_retry
                    and response.status_code in RETRYABLE_STATUS_CODES
                    and attempt < self.max_retries
                ):
                    time.sleep(_retry_delay(response, attempt))
                    continue
                body: Any = None
                try:
                    body = response.json()
                except ValueError:
                    body = {"message": response.text[:500]}
                resp_headers = {str(k): str(v) for k, v in response.headers.items()}
                raise error_from_response(response.status_code, body, resp_headers, request_id)

            return _decode_success(response, request_id)

        raise ModelCompassConnectionError(
            "Retry loop exhausted unexpectedly", request_id=request_id
        )


class AsyncTransport:
    def __init__(
        self,
        base_url: str,
        *,
        token: str | None = None,
        timeout: float = 10.0,
        max_retries: int = 2,
        default_headers: dict[str, str] | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.base_url = base_url
        self.timeout = float(timeout)
        self.max_retries = max(0, int(max_retries))
        self._owns_client = http_client is None
        headers = {
            "Accept": "application/json",
            "User-Agent": f"modelcompass-python/{__version__}",
        }
        if default_headers:
            headers.update(default_headers)
        if token is None:
            token = os.environ.get("MODELCOMPASS_TOKEN")
        if token and not any(key.lower() == "authorization" for key in headers):
            headers["Authorization"] = f"Bearer {token}"
        self._client = http_client or httpx.AsyncClient(
            base_url=base_url, headers=headers, follow_redirects=False
        )
        if http_client is not None and (token or default_headers):
            self._client.headers.update(headers)

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def request(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        timeout: float | None = None,
        retryable: bool | None = None,
        allow_not_modified: bool = False,
    ) -> RawResult:
        if retryable is None:
            retryable = method.upper() == "GET"
        can_retry = retryable or (
            method.upper() == "POST" and (headers or {}).get("Idempotency-Key") is not None
        )
        request_id = str(uuid.uuid4())
        req_headers = {"X-Client-Request-Id": request_id}
        if headers:
            req_headers.update(headers)
        effective_timeout = self.timeout if timeout is None else float(timeout)

        for attempt in range(self.max_retries + 1):
            response: httpx.Response | None = None
            try:
                url = path if path.startswith(("http://", "https://")) else self.base_url + path
                response = await self._client.request(
                    method,
                    url,
                    json=json,
                    params=params,
                    headers=req_headers,
                    timeout=effective_timeout,
                )
            except httpx.TimeoutException as exc:
                if can_retry and attempt < self.max_retries:
                    await asyncio.sleep(_retry_delay(None, attempt))
                    continue
                raise ModelCompassTimeoutError(
                    "ModelCompass request timed out after "
                    + f"{effective_timeout:.1f}s: {method} {path}",
                    request_id=request_id,
                ) from exc
            except httpx.TransportError as exc:
                if can_retry and attempt < self.max_retries:
                    await asyncio.sleep(_retry_delay(None, attempt))
                    continue
                raise ModelCompassConnectionError(
                    f"Could not connect to ModelCompass: {type(exc).__name__}: {method} {path}",
                    request_id=request_id,
                ) from exc

            if response.status_code == 304 and allow_not_modified:
                resp_headers = {str(k): str(v) for k, v in response.headers.items()}
                return RawResult(304, None, resp_headers, request_id)

            if response.status_code >= 400:
                if (
                    can_retry
                    and response.status_code in RETRYABLE_STATUS_CODES
                    and attempt < self.max_retries
                ):
                    await asyncio.sleep(_retry_delay(response, attempt))
                    continue
                body: Any = None
                try:
                    body = response.json()
                except ValueError:
                    body = {"message": response.text[:500]}
                resp_headers = {str(k): str(v) for k, v in response.headers.items()}
                raise error_from_response(response.status_code, body, resp_headers, request_id)

            return _decode_success(response, request_id)

        raise ModelCompassConnectionError(
            "Retry loop exhausted unexpectedly", request_id=request_id
        )
