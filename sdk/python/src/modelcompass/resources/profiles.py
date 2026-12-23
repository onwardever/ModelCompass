from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Iterator
from typing import Any

from .._client import AsyncTransport, SyncTransport, parse_model, payload_dict
from ..models import (
    ModelConfig,
    ModelProfile,
    ModelProfileList,
    ModelProfileSummary,
    RuntimeConfigResult,
)
from ..params import ModelProfileCreateParams, ModelProfilePatchParams


def _list_params(
    page: int,
    page_size: int,
    keyword: str | None,
    enabled: bool | None,
    model_type: str | None,
    protocol: str | None,
) -> dict[str, Any]:
    params: dict[str, Any] = {"page": page, "page_size": page_size}
    if keyword is not None:
        params["keyword"] = keyword
    if enabled is not None:
        params["enabled"] = enabled
    if model_type is not None:
        params["model_type"] = model_type
    if protocol is not None:
        params["protocol"] = protocol
    return params


def _if_match_headers(expected_revision: int | None) -> dict[str, str] | None:
    if expected_revision is None:
        return None
    return {"If-Match": f'"{expected_revision}"'}


def _runtime_result(
    data: Any, headers: dict[str, str], not_modified: bool, request_id: str | None
) -> RuntimeConfigResult:
    etag = headers.get("etag")
    if not_modified or data is None:
        return RuntimeConfigResult(config=None, not_modified=not_modified, etag=etag, revision=None)
    config = parse_model(ModelConfig, data, request_id)
    return RuntimeConfigResult(
        config=config, not_modified=False, etag=etag, revision=config.revision
    )


class ProfilesResource:
    def __init__(self, transport: SyncTransport) -> None:
        self._transport = transport

    def list(
        self,
        *,
        page: int = 1,
        page_size: int = 20,
        keyword: str | None = None,
        enabled: bool | None = None,
        model_type: str | None = None,
        protocol: str | None = None,
        timeout: float | None = None,
    ) -> ModelProfileList:
        raw = self._transport.request(
            "GET",
            "model-profiles",
            params=_list_params(page, page_size, keyword, enabled, model_type, protocol),
            timeout=timeout,
        )
        return parse_model(ModelProfileList, raw.data, raw.request_id)

    def iter_all(
        self,
        *,
        page_size: int = 50,
        keyword: str | None = None,
        enabled: bool | None = None,
        model_type: str | None = None,
        protocol: str | None = None,
    ) -> Iterator[ModelProfileSummary]:
        page = 1
        yielded = 0
        while True:
            result = self.list(
                page=page,
                page_size=page_size,
                keyword=keyword,
                enabled=enabled,
                model_type=model_type,
                protocol=protocol,
            )
            if not result.items:
                return
            for item in result.items:
                yield item
                yielded += 1
            if yielded >= result.total or len(result.items) < page_size:
                return
            page += 1

    def create(
        self,
        payload: ModelProfileCreateParams | dict[str, Any],
        *,
        idempotency_key: str | None = None,
        timeout: float | None = None,
    ) -> ModelProfile:
        key = idempotency_key or str(uuid.uuid4())
        raw = self._transport.request(
            "POST",
            "model-profiles",
            json=payload_dict(payload),
            headers={"Idempotency-Key": key},
            timeout=timeout,
        )
        return parse_model(ModelProfile, raw.data, raw.request_id)

    def get(self, profile_id: str, *, timeout: float | None = None) -> ModelProfile:
        raw = self._transport.request("GET", f"model-profiles/{profile_id}", timeout=timeout)
        return parse_model(ModelProfile, raw.data, raw.request_id)

    def update(
        self,
        profile_id: str,
        payload: ModelProfilePatchParams | dict[str, Any],
        *,
        expected_revision: int | None = None,
        timeout: float | None = None,
    ) -> ModelProfile:
        raw = self._transport.request(
            "PATCH",
            f"model-profiles/{profile_id}",
            json=payload_dict(payload),
            headers=_if_match_headers(expected_revision),
            timeout=timeout,
        )
        return parse_model(ModelProfile, raw.data, raw.request_id)

    def delete(
        self,
        profile_id: str,
        *,
        expected_revision: int | None = None,
        timeout: float | None = None,
    ) -> None:
        self._transport.request(
            "DELETE",
            f"model-profiles/{profile_id}",
            headers=_if_match_headers(expected_revision),
            timeout=timeout,
        )

    def get_runtime_config(
        self,
        profile_id: str,
        *,
        if_none_match: str | None = None,
        timeout: float | None = None,
    ) -> RuntimeConfigResult:
        headers = {"If-None-Match": if_none_match} if if_none_match else None
        raw = self._transport.request(
            "GET",
            f"model-profiles/{profile_id}/runtime-config",
            headers=headers,
            timeout=timeout,
            allow_not_modified=True,
        )
        return _runtime_result(raw.data, raw.headers, raw.status_code == 304, raw.request_id)


class AsyncProfilesResource:
    def __init__(self, transport: AsyncTransport) -> None:
        self._transport = transport

    async def list(
        self,
        *,
        page: int = 1,
        page_size: int = 20,
        keyword: str | None = None,
        enabled: bool | None = None,
        model_type: str | None = None,
        protocol: str | None = None,
        timeout: float | None = None,
    ) -> ModelProfileList:
        raw = await self._transport.request(
            "GET",
            "model-profiles",
            params=_list_params(page, page_size, keyword, enabled, model_type, protocol),
            timeout=timeout,
        )
        return parse_model(ModelProfileList, raw.data, raw.request_id)

    async def iter_all(
        self,
        *,
        page_size: int = 50,
        keyword: str | None = None,
        enabled: bool | None = None,
        model_type: str | None = None,
        protocol: str | None = None,
    ) -> AsyncIterator[ModelProfileSummary]:
        page = 1
        yielded = 0
        while True:
            result = await self.list(
                page=page,
                page_size=page_size,
                keyword=keyword,
                enabled=enabled,
                model_type=model_type,
                protocol=protocol,
            )
            if not result.items:
                return
            for item in result.items:
                yield item
                yielded += 1
            if yielded >= result.total or len(result.items) < page_size:
                return
            page += 1

    async def create(
        self,
        payload: ModelProfileCreateParams | dict[str, Any],
        *,
        idempotency_key: str | None = None,
        timeout: float | None = None,
    ) -> ModelProfile:
        key = idempotency_key or str(uuid.uuid4())
        raw = await self._transport.request(
            "POST",
            "model-profiles",
            json=payload_dict(payload),
            headers={"Idempotency-Key": key},
            timeout=timeout,
        )
        return parse_model(ModelProfile, raw.data, raw.request_id)

    async def get(self, profile_id: str, *, timeout: float | None = None) -> ModelProfile:
        raw = await self._transport.request("GET", f"model-profiles/{profile_id}", timeout=timeout)
        return parse_model(ModelProfile, raw.data, raw.request_id)

    async def update(
        self,
        profile_id: str,
        payload: ModelProfilePatchParams | dict[str, Any],
        *,
        expected_revision: int | None = None,
        timeout: float | None = None,
    ) -> ModelProfile:
        raw = await self._transport.request(
            "PATCH",
            f"model-profiles/{profile_id}",
            json=payload_dict(payload),
            headers=_if_match_headers(expected_revision),
            timeout=timeout,
        )
        return parse_model(ModelProfile, raw.data, raw.request_id)

    async def delete(
        self,
        profile_id: str,
        *,
        expected_revision: int | None = None,
        timeout: float | None = None,
    ) -> None:
        await self._transport.request(
            "DELETE",
            f"model-profiles/{profile_id}",
            headers=_if_match_headers(expected_revision),
            timeout=timeout,
        )

    async def get_runtime_config(
        self,
        profile_id: str,
        *,
        if_none_match: str | None = None,
        timeout: float | None = None,
    ) -> RuntimeConfigResult:
        headers = {"If-None-Match": if_none_match} if if_none_match else None
        raw = await self._transport.request(
            "GET",
            f"model-profiles/{profile_id}/runtime-config",
            headers=headers,
            timeout=timeout,
            allow_not_modified=True,
        )
        return _runtime_result(raw.data, raw.headers, raw.status_code == 304, raw.request_id)
