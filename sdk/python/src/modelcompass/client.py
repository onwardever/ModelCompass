from __future__ import annotations

from types import TracebackType

import httpx

from ._client import (
    AsyncTransport,
    SyncTransport,
    parse_model,
    resolve_base_url,
    server_health_url,
)
from .models import ServerHealth
from .resources.health import AsyncHealthResource, HealthResource
from .resources.profiles import AsyncProfilesResource, ProfilesResource


class ModelCompassClient:
    def __init__(
        self,
        base_url: str | None = None,
        *,
        token: str | None = None,
        timeout: float = 10.0,
        max_retries: int = 2,
        default_headers: dict[str, str] | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        resolved = resolve_base_url(base_url)
        self._transport = SyncTransport(
            resolved,
            token=token,
            timeout=timeout,
            max_retries=max_retries,
            default_headers=default_headers,
            http_client=http_client,
        )
        self.base_url = resolved
        self.profiles = ProfilesResource(self._transport)
        self.health = HealthResource(self._transport)
        self._healthz_url = server_health_url(resolved)

    def get_server_health(self) -> ServerHealth:
        raw = self._transport.request("GET", self._healthz_url, timeout=self._transport.timeout)
        return parse_model(ServerHealth, raw.data, raw.request_id)

    def close(self) -> None:
        self._transport.close()

    def __enter__(self) -> ModelCompassClient:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()


class AsyncModelCompassClient:
    def __init__(
        self,
        base_url: str | None = None,
        *,
        token: str | None = None,
        timeout: float = 10.0,
        max_retries: int = 2,
        default_headers: dict[str, str] | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        resolved = resolve_base_url(base_url)
        self._transport = AsyncTransport(
            resolved,
            token=token,
            timeout=timeout,
            max_retries=max_retries,
            default_headers=default_headers,
            http_client=http_client,
        )
        self.base_url = resolved
        self.profiles = AsyncProfilesResource(self._transport)
        self.health = AsyncHealthResource(self._transport)
        self._healthz_url = server_health_url(resolved)

    async def get_server_health(self) -> ServerHealth:
        raw = await self._transport.request(
            "GET", self._healthz_url, timeout=self._transport.timeout
        )
        return parse_model(ServerHealth, raw.data, raw.request_id)

    async def close(self) -> None:
        await self._transport.close()

    async def __aenter__(self) -> AsyncModelCompassClient:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.close()
