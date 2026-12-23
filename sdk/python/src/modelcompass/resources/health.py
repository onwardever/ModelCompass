from __future__ import annotations

from typing import Any

from .._client import AsyncTransport, SyncTransport, parse_model, payload_dict
from ..models import (
    HealthCheckList,
    HealthCheckRead,
    HealthOverview,
    HealthProbeResult,
    HealthSummary,
)
from ..params import HealthMonitorPatchParams

PROBE_HTTP_TIMEOUT_FLOOR = 15.0
SAVED_CHECK_HTTP_TIMEOUT_FLOOR = 35.0


class HealthResource:
    def __init__(self, transport: SyncTransport) -> None:
        self._transport = transport

    def test_draft(
        self,
        config: dict[str, Any],
        *,
        mode: str = "model",
        timeout_seconds: int | None = None,
    ) -> HealthProbeResult:
        body: dict[str, Any] = {"config": payload_dict(config), "mode": mode}
        if timeout_seconds is not None:
            body["timeout_seconds"] = timeout_seconds
        probe_timeout = float(timeout_seconds or 10)
        http_timeout = max(PROBE_HTTP_TIMEOUT_FLOOR, probe_timeout + 5.0)
        raw = self._transport.request(
            "POST",
            "model-profiles/health-checks",
            json=body,
            timeout=http_timeout,
            retryable=True,
        )
        return parse_model(HealthProbeResult, raw.data, raw.request_id)

    def overview(self) -> HealthOverview:
        raw = self._transport.request("GET", "model-profiles/health-summary")
        return parse_model(HealthOverview, raw.data, raw.request_id)

    def get(self, profile_id: str) -> HealthSummary:
        raw = self._transport.request("GET", f"model-profiles/{profile_id}/health")
        return parse_model(HealthSummary, raw.data, raw.request_id)

    def update_monitor(
        self,
        profile_id: str,
        patch: HealthMonitorPatchParams | dict[str, Any],
        *,
        expected_health_revision: int | None = None,
    ) -> HealthSummary:
        headers = (
            {"If-Match": f'"{expected_health_revision}"'}
            if expected_health_revision is not None
            else None
        )
        raw = self._transport.request(
            "PATCH",
            f"model-profiles/{profile_id}/health-monitor",
            json=payload_dict(patch),
            headers=headers,
        )
        return parse_model(HealthSummary, raw.data, raw.request_id)

    def check(self, profile_id: str, *, mode: str = "model") -> HealthCheckRead:
        raw = self._transport.request(
            "POST",
            f"model-profiles/{profile_id}/health-checks",
            json={"mode": mode},
            timeout=SAVED_CHECK_HTTP_TIMEOUT_FLOOR,
        )
        return parse_model(HealthCheckRead, raw.data, raw.request_id)

    def list_checks(
        self,
        profile_id: str,
        *,
        page: int = 1,
        page_size: int = 20,
        status: str | None = None,
    ) -> HealthCheckList:
        params: dict[str, Any] = {"page": page, "page_size": page_size}
        if status is not None:
            params["status"] = status
        raw = self._transport.request(
            "GET", f"model-profiles/{profile_id}/health-checks", params=params
        )
        return parse_model(HealthCheckList, raw.data, raw.request_id)


class AsyncHealthResource:
    def __init__(self, transport: AsyncTransport) -> None:
        self._transport = transport

    async def test_draft(
        self,
        config: dict[str, Any],
        *,
        mode: str = "model",
        timeout_seconds: int | None = None,
    ) -> HealthProbeResult:
        body: dict[str, Any] = {"config": payload_dict(config), "mode": mode}
        if timeout_seconds is not None:
            body["timeout_seconds"] = timeout_seconds
        probe_timeout = float(timeout_seconds or 10)
        http_timeout = max(PROBE_HTTP_TIMEOUT_FLOOR, probe_timeout + 5.0)
        raw = await self._transport.request(
            "POST",
            "model-profiles/health-checks",
            json=body,
            timeout=http_timeout,
            retryable=True,
        )
        return parse_model(HealthProbeResult, raw.data, raw.request_id)

    async def overview(self) -> HealthOverview:
        raw = await self._transport.request("GET", "model-profiles/health-summary")
        return parse_model(HealthOverview, raw.data, raw.request_id)

    async def get(self, profile_id: str) -> HealthSummary:
        raw = await self._transport.request("GET", f"model-profiles/{profile_id}/health")
        return parse_model(HealthSummary, raw.data, raw.request_id)

    async def update_monitor(
        self,
        profile_id: str,
        patch: HealthMonitorPatchParams | dict[str, Any],
        *,
        expected_health_revision: int | None = None,
    ) -> HealthSummary:
        headers = (
            {"If-Match": f'"{expected_health_revision}"'}
            if expected_health_revision is not None
            else None
        )
        raw = await self._transport.request(
            "PATCH",
            f"model-profiles/{profile_id}/health-monitor",
            json=payload_dict(patch),
            headers=headers,
        )
        return parse_model(HealthSummary, raw.data, raw.request_id)

    async def check(self, profile_id: str, *, mode: str = "model") -> HealthCheckRead:
        raw = await self._transport.request(
            "POST",
            f"model-profiles/{profile_id}/health-checks",
            json={"mode": mode},
            timeout=SAVED_CHECK_HTTP_TIMEOUT_FLOOR,
        )
        return parse_model(HealthCheckRead, raw.data, raw.request_id)

    async def list_checks(
        self,
        profile_id: str,
        *,
        page: int = 1,
        page_size: int = 20,
        status: str | None = None,
    ) -> HealthCheckList:
        params: dict[str, Any] = {"page": page, "page_size": page_size}
        if status is not None:
            params["status"] = status
        raw = await self._transport.request(
            "GET", f"model-profiles/{profile_id}/health-checks", params=params
        )
        return parse_model(HealthCheckList, raw.data, raw.request_id)
