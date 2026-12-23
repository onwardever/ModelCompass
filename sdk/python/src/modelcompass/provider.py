from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from types import TracebackType
from typing import Any

import httpx

from .client import AsyncModelCompassClient, ModelCompassClient
from .exceptions import (
    ModelCompassAPIError,
    ModelCompassConnectionError,
    ModelCompassError,
    NotFoundError,
    ProfileUnavailableError,
)
from .models import ModelConfig

logger = logging.getLogger("modelcompass.provider")


def _monotonic() -> float:
    return time.monotonic()


_PROTOCOL_ENDPOINTS: dict[str, str] = {
    "openai.chat_completions": "/chat/completions",
    "openai.responses": "/responses",
    "openai.embeddings": "/embeddings",
    "jina.rerank": "/rerank",
    "openai.audio_transcriptions": "/audio/transcriptions",
    "openai.audio_speech": "/audio/speech",
}


@dataclass(frozen=True)
class ProviderCacheInfo:
    profile_id: str
    config: ModelConfig
    is_stale: bool
    last_success_at: datetime | None
    last_error: str | None


@dataclass
class _CacheEntry:
    config: ModelConfig
    etag: str
    expires_at: float
    last_success_ts: float
    is_stale: bool = False
    last_error: Exception | None = None
    refreshing: bool = False


def _coerce_fallback(profile_id: str, value: Mapping[str, Any] | ModelConfig) -> ModelConfig:
    if isinstance(value, ModelConfig):
        return value
    now = datetime.now(timezone.utc).isoformat()
    protocol = str(value.get("protocol", "openai.chat_completions"))
    merged: dict[str, Any] = {
        "id": profile_id,
        "name": profile_id,
        "description": None,
        "endpoint": _PROTOCOL_ENDPOINTS.get(protocol, ""),
        "default_params": {},
        "capabilities": {},
        "metadata": {},
        "revision": 0,
        "created_at": now,
        "updated_at": now,
        **dict(value),
    }
    merged["id"] = value.get("id", profile_id)
    conn = dict(merged.get("connection") or {})
    conn.setdefault("provider", "fallback")
    merged["connection"] = conn
    return ModelConfig.model_validate(merged)


def _coerce_fallbacks(
    values: Mapping[str, Mapping[str, Any] | ModelConfig] | None,
) -> dict[str, ModelConfig]:
    if not values:
        return {}
    return {pid: _coerce_fallback(pid, val) for pid, val in values.items()}


def _load_fallback_file(path: str | Path) -> dict[str, ModelConfig]:
    import json

    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("fallback_file must contain a JSON object mapping profile_id to config")
    return _coerce_fallbacks(raw)


def _is_transient_error(exc: Exception) -> bool:
    if isinstance(exc, ModelCompassConnectionError):
        return True
    if isinstance(exc, ModelCompassAPIError):
        return exc.status_code == 429 or exc.status_code >= 500
    return False


def _as_profile_unavailable(exc: NotFoundError) -> ProfileUnavailableError:
    return ProfileUnavailableError(
        exc.message,
        status_code=exc.status_code,
        code=exc.code,
        details=exc.details,
        body=exc.body,
        headers=exc.headers,
        request_id=exc.request_id,
    )


def _info_from_entry(profile_id: str, entry: _CacheEntry) -> ProviderCacheInfo:
    return ProviderCacheInfo(
        profile_id=profile_id,
        config=entry.config.model_copy(deep=True),
        is_stale=entry.is_stale,
        last_success_at=datetime.fromtimestamp(entry.last_success_ts, tz=timezone.utc),
        last_error=(str(entry.last_error) if entry.last_error else None),
    )


class _ProviderSettings:
    def __init__(
        self,
        cache_ttl: float,
        stale_if_error: bool,
        serve_stale_on_disabled: bool,
        offline: bool,
        fallbacks: Mapping[str, Mapping[str, Any] | ModelConfig] | None,
        fallback_file: str | Path | None,
        on_update: Callable[[str, ModelConfig], None] | None,
        on_error: Callable[[str, Exception], None] | None,
    ) -> None:
        if cache_ttl < 0:
            raise ValueError("cache_ttl must be >= 0")
        self.cache_ttl = float(cache_ttl)
        self.stale_if_error = stale_if_error
        self.serve_stale_on_disabled = serve_stale_on_disabled
        self.offline = offline
        self.fallbacks = _coerce_fallbacks(fallbacks)
        if fallback_file is not None:
            self.fallbacks.update(_load_fallback_file(fallback_file))
        self.on_update = on_update
        self.on_error = on_error

    def fallback_for(
        self, profile_id: str, override: Mapping[str, Any] | ModelConfig | None
    ) -> ModelConfig | None:
        if override is not None:
            return _coerce_fallback(profile_id, override)
        fb = self.fallbacks.get(profile_id)
        return fb.model_copy(deep=True) if fb is not None else None

    def notify_update(self, profile_id: str, config: ModelConfig) -> None:
        if self.on_update is not None:
            try:
                self.on_update(profile_id, config.model_copy(deep=True))
            except Exception as exc:
                logger.warning("on_update callback raised for %s: %s", profile_id, exc)

    def notify_error(self, profile_id: str, exc: Exception) -> None:
        logger.warning("ModelCompass config fetch failed for %s: %s", profile_id, exc)
        if self.on_error is not None:
            try:
                self.on_error(profile_id, exc)
            except Exception as cb_exc:
                logger.warning("on_error callback raised for %s: %s", profile_id, cb_exc)


class ModelConfigProvider:
    def __init__(
        self,
        base_url: str | None = None,
        *,
        token: str | None = None,
        cache_ttl: float = 60.0,
        timeout: float = 5.0,
        max_retries: int = 2,
        stale_if_error: bool = True,
        serve_stale_on_disabled: bool = False,
        offline: bool = False,
        fallbacks: Mapping[str, Mapping[str, Any] | ModelConfig] | None = None,
        fallback_file: str | Path | None = None,
        on_update: Callable[[str, ModelConfig], None] | None = None,
        on_error: Callable[[str, Exception], None] | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._settings = _ProviderSettings(
            cache_ttl,
            stale_if_error,
            serve_stale_on_disabled,
            offline,
            fallbacks,
            fallback_file,
            on_update,
            on_error,
        )
        self._client = ModelCompassClient(
            base_url, token=token, timeout=timeout, max_retries=max_retries, http_client=http_client
        )
        self._timeout = timeout
        self._lock = threading.RLock()
        self._entries: dict[str, _CacheEntry] = {}
        self._executor: ThreadPoolExecutor | None = None
        self._closed = False

    def _ensure_executor(self) -> ThreadPoolExecutor:
        with self._lock:
            if self._closed:
                raise ModelCompassError("ModelConfigProvider is closed.")
            if self._executor is None:
                self._executor = ThreadPoolExecutor(
                    max_workers=4, thread_name_prefix="modelcompass-refresh"
                )
            return self._executor

    def start(self) -> None:
        self._ensure_executor()

    def _fetch_and_store(self, profile_id: str) -> ModelConfig:
        result = self._client.profiles.get_runtime_config(profile_id, timeout=self._timeout)
        if result.config is None:
            raise ModelCompassError(f"Unexpected empty runtime config for {profile_id}")
        config = result.config
        now = _monotonic()
        with self._lock:
            previous = self._entries.get(profile_id)
            self._entries[profile_id] = _CacheEntry(
                config=config,
                etag=result.etag or f'"{config.revision}"',
                expires_at=now + self._settings.cache_ttl,
                last_success_ts=time.time(),
            )
        if previous is not None and previous.config.revision != config.revision:
            self._settings.notify_update(profile_id, config)
        return config.model_copy(deep=True)

    def get(
        self,
        profile_id: str,
        *,
        fallback: Mapping[str, Any] | ModelConfig | None = None,
        force_refresh: bool = False,
    ) -> ModelConfig:
        if self._settings.offline:
            offline_cfg = self._settings.fallback_for(profile_id, fallback)
            if offline_cfg is None:
                raise ModelCompassConnectionError(
                    f"Offline mode enabled but no config provided for profile {profile_id}.",
                    request_id=None,
                )
            return offline_cfg.model_copy(deep=True)

        ttl = self._settings.cache_ttl
        snapshot: ModelConfig | None = None
        with self._lock:
            if self._closed:
                raise ModelCompassError("ModelConfigProvider is closed.")
            entry = self._entries.get(profile_id)
            if not force_refresh and ttl > 0 and entry is not None:
                if not entry.is_stale and _monotonic() < entry.expires_at:
                    return entry.config.model_copy(deep=True)
                snapshot = entry.config

        if snapshot is not None:
            fresh_copy = snapshot.model_copy(deep=True)
            self._schedule_refresh(profile_id)
            return fresh_copy

        return self._fetch_sync(profile_id, fallback)

    def _fetch_sync(
        self, profile_id: str, fallback: Mapping[str, Any] | ModelConfig | None
    ) -> ModelConfig:
        try:
            return self._fetch_and_store(profile_id)
        except NotFoundError as exc:
            err = _as_profile_unavailable(exc)
            self._settings.notify_error(profile_id, err)
            fb = self._settings.fallback_for(profile_id, fallback)
            with self._lock:
                entry = self._entries.get(profile_id)
                if self._settings.serve_stale_on_disabled and entry is not None:
                    entry.is_stale = True
                    entry.last_error = err
                    entry.expires_at = _monotonic() + max(self._settings.cache_ttl, 5.0)
                    return entry.config.model_copy(deep=True)
                self._entries.pop(profile_id, None)
            if fb is not None:
                return fb.model_copy(deep=True)
            raise err from exc
        except Exception as exc:
            if not _is_transient_error(exc):
                raise
            self._settings.notify_error(profile_id, exc)
            fb = self._settings.fallback_for(profile_id, fallback)
            with self._lock:
                entry = self._entries.get(profile_id)
                if entry is not None and self._settings.stale_if_error:
                    entry.is_stale = True
                    entry.last_error = exc
                    entry.expires_at = _monotonic() + min(max(self._settings.cache_ttl, 5.0), 10.0)
                    return entry.config.model_copy(deep=True)
            if fb is not None:
                return fb.model_copy(deep=True)
            raise

    def _schedule_refresh(self, profile_id: str) -> None:
        with self._lock:
            if self._closed:
                return
            entry = self._entries.get(profile_id)
            if entry is None or entry.refreshing:
                return
            entry.refreshing = True
            executor = self._ensure_executor()
        try:
            executor.submit(self._background_refresh, profile_id)
        except RuntimeError:
            with self._lock:
                if profile_id in self._entries:
                    self._entries[profile_id].refreshing = False

    def _background_refresh(self, profile_id: str) -> None:
        with self._lock:
            entry = self._entries.get(profile_id)
            if entry is None:
                return
            etag = entry.etag
        try:
            result = self._client.profiles.get_runtime_config(
                profile_id, if_none_match=etag, timeout=self._timeout
            )
            updated: ModelConfig | None = None
            with self._lock:
                current = self._entries.get(profile_id)
                if current is not None and current.refreshing:
                    current.refreshing = False
                    current.expires_at = _monotonic() + self._settings.cache_ttl
                    current.last_success_ts = time.time()
                    current.is_stale = False
                    current.last_error = None
                    if not result.not_modified and result.config is not None:
                        if result.config.revision != current.config.revision:
                            updated = result.config
                        current.config = result.config
                        current.etag = result.etag or f'"{result.config.revision}"'
            if updated is not None:
                self._settings.notify_update(profile_id, updated)
        except NotFoundError as exc:
            err = _as_profile_unavailable(exc)
            with self._lock:
                current = self._entries.get(profile_id)
                if current is not None:
                    current.refreshing = False
                    if self._settings.serve_stale_on_disabled:
                        current.is_stale = True
                        current.last_error = err
                        current.expires_at = _monotonic() + max(self._settings.cache_ttl, 5.0)
                    else:
                        self._entries.pop(profile_id, None)
            self._settings.notify_error(profile_id, err)
        except Exception as exc:
            with self._lock:
                current = self._entries.get(profile_id)
                if current is not None:
                    current.refreshing = False
                    if _is_transient_error(exc):
                        current.is_stale = True
                        current.last_error = exc
                        current.expires_at = _monotonic() + min(
                            max(self._settings.cache_ttl, 5.0), 10.0
                        )
                    else:
                        current.expires_at = _monotonic() + max(self._settings.cache_ttl, 10.0)
            self._settings.notify_error(profile_id, exc)

    def prefetch(
        self, profile_ids: Iterable[str], *, raise_on_error: bool = False
    ) -> dict[str, ModelConfig]:
        ids = list(dict.fromkeys(profile_ids))
        if self._settings.offline:
            offline_loaded: dict[str, ModelConfig] = {}
            for pid in ids:
                try:
                    offline_loaded[pid] = self.get(pid)
                except Exception:
                    if raise_on_error:
                        raise
            return offline_loaded
        if not ids:
            return {}

        executor = self._ensure_executor()
        futures = {pid: executor.submit(self.get, pid, force_refresh=True) for pid in ids}
        loaded: dict[str, ModelConfig] = {}
        for pid, future in futures.items():
            try:
                loaded[pid] = future.result()
            except Exception:
                if raise_on_error:
                    raise
        return loaded

    def refresh(self, profile_id: str) -> ModelConfig:
        if self._settings.offline:
            return self.get(profile_id)
        with self._lock:
            if self._closed:
                raise ModelCompassError("ModelConfigProvider is closed.")
            self._entries.pop(profile_id, None)
        return self.get(profile_id, force_refresh=True)

    def invalidate(self, profile_id: str | None = None) -> None:
        with self._lock:
            if profile_id is None:
                self._entries.clear()
            else:
                self._entries.pop(profile_id, None)

    def get_cache_info(self, profile_id: str) -> ProviderCacheInfo | None:
        with self._lock:
            entry = self._entries.get(profile_id)
            return _info_from_entry(profile_id, entry) if entry is not None else None

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            executor = self._executor
            self._executor = None
        if executor is not None:
            executor.shutdown(wait=True, cancel_futures=True)
        self._client.close()

    def __enter__(self) -> ModelConfigProvider:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()


class AsyncModelConfigProvider:
    def __init__(
        self,
        base_url: str | None = None,
        *,
        token: str | None = None,
        cache_ttl: float = 60.0,
        timeout: float = 5.0,
        max_retries: int = 2,
        stale_if_error: bool = True,
        serve_stale_on_disabled: bool = False,
        offline: bool = False,
        fallbacks: Mapping[str, Mapping[str, Any] | ModelConfig] | None = None,
        fallback_file: str | Path | None = None,
        on_update: Callable[[str, ModelConfig], None] | None = None,
        on_error: Callable[[str, Exception], None] | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = _ProviderSettings(
            cache_ttl,
            stale_if_error,
            serve_stale_on_disabled,
            offline,
            fallbacks,
            fallback_file,
            on_update,
            on_error,
        )
        self._client = AsyncModelCompassClient(
            base_url, token=token, timeout=timeout, max_retries=max_retries, http_client=http_client
        )
        self._timeout = timeout
        self._lock = asyncio.Lock()
        self._entries: dict[str, _CacheEntry] = {}
        self._tasks: set[asyncio.Task[None]] = set()
        self._closed = False

    async def _fetch_and_store(self, profile_id: str) -> ModelConfig:
        result = await self._client.profiles.get_runtime_config(profile_id, timeout=self._timeout)
        if result.config is None:
            raise ModelCompassError(f"Unexpected empty runtime config for {profile_id}")
        config = result.config
        async with self._lock:
            previous = self._entries.get(profile_id)
            self._entries[profile_id] = _CacheEntry(
                config=config,
                etag=result.etag or f'"{config.revision}"',
                expires_at=_monotonic() + self._settings.cache_ttl,
                last_success_ts=time.time(),
            )
        if previous is not None and previous.config.revision != config.revision:
            self._settings.notify_update(profile_id, config)
        return config.model_copy(deep=True)

    async def get(
        self,
        profile_id: str,
        *,
        fallback: Mapping[str, Any] | ModelConfig | None = None,
        force_refresh: bool = False,
    ) -> ModelConfig:
        if self._settings.offline:
            offline_cfg = self._settings.fallback_for(profile_id, fallback)
            if offline_cfg is None:
                raise ModelCompassConnectionError(
                    f"Offline mode enabled but no config provided for profile {profile_id}."
                )
            return offline_cfg.model_copy(deep=True)

        ttl = self._settings.cache_ttl
        snapshot: ModelConfig | None = None
        async with self._lock:
            if self._closed:
                raise ModelCompassError("AsyncModelConfigProvider is closed.")
            entry = self._entries.get(profile_id)
            if not force_refresh and ttl > 0 and entry is not None:
                if not entry.is_stale and _monotonic() < entry.expires_at:
                    return entry.config.model_copy(deep=True)
                snapshot = entry.config

        if snapshot is not None:
            fresh_copy = snapshot.model_copy(deep=True)
            self._schedule_refresh(profile_id)
            return fresh_copy

        return await self._fetch_sync(profile_id, fallback)

    async def _fetch_sync(
        self, profile_id: str, fallback: Mapping[str, Any] | ModelConfig | None
    ) -> ModelConfig:
        try:
            return await self._fetch_and_store(profile_id)
        except NotFoundError as exc:
            err = _as_profile_unavailable(exc)
            self._settings.notify_error(profile_id, err)
            fb = self._settings.fallback_for(profile_id, fallback)
            async with self._lock:
                entry = self._entries.get(profile_id)
                if self._settings.serve_stale_on_disabled and entry is not None:
                    entry.is_stale = True
                    entry.last_error = err
                    entry.expires_at = _monotonic() + max(self._settings.cache_ttl, 5.0)
                    return entry.config.model_copy(deep=True)
                self._entries.pop(profile_id, None)
            if fb is not None:
                return fb.model_copy(deep=True)
            raise err from exc
        except Exception as exc:
            if not _is_transient_error(exc):
                raise
            self._settings.notify_error(profile_id, exc)
            fb = self._settings.fallback_for(profile_id, fallback)
            async with self._lock:
                entry = self._entries.get(profile_id)
                if entry is not None and self._settings.stale_if_error:
                    entry.is_stale = True
                    entry.last_error = exc
                    entry.expires_at = _monotonic() + min(max(self._settings.cache_ttl, 5.0), 10.0)
                    return entry.config.model_copy(deep=True)
            if fb is not None:
                return fb.model_copy(deep=True)
            raise

    def _schedule_refresh(self, profile_id: str) -> None:
        if self._closed:
            return
        entry = self._entries.get(profile_id)
        if entry is None or entry.refreshing:
            return
        entry.refreshing = True
        task = asyncio.create_task(self._background_refresh(profile_id))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _background_refresh(self, profile_id: str) -> None:
        async with self._lock:
            entry = self._entries.get(profile_id)
            if entry is None:
                return
            etag = entry.etag
        try:
            result = await self._client.profiles.get_runtime_config(
                profile_id, if_none_match=etag, timeout=self._timeout
            )
            updated: ModelConfig | None = None
            async with self._lock:
                current = self._entries.get(profile_id)
                if current is not None and current.refreshing:
                    current.refreshing = False
                    current.expires_at = _monotonic() + self._settings.cache_ttl
                    current.last_success_ts = time.time()
                    current.is_stale = False
                    current.last_error = None
                    if not result.not_modified and result.config is not None:
                        if result.config.revision != current.config.revision:
                            updated = result.config
                        current.config = result.config
                        current.etag = result.etag or f'"{result.config.revision}"'
            if updated is not None:
                self._settings.notify_update(profile_id, updated)
        except asyncio.CancelledError:
            async with self._lock:
                current = self._entries.get(profile_id)
                if current is not None:
                    current.refreshing = False
            raise
        except NotFoundError as exc:
            err = _as_profile_unavailable(exc)
            async with self._lock:
                current = self._entries.get(profile_id)
                if current is not None:
                    current.refreshing = False
                    if self._settings.serve_stale_on_disabled:
                        current.is_stale = True
                        current.last_error = err
                        current.expires_at = _monotonic() + max(self._settings.cache_ttl, 5.0)
                    else:
                        self._entries.pop(profile_id, None)
            self._settings.notify_error(profile_id, err)
        except Exception as exc:
            async with self._lock:
                current = self._entries.get(profile_id)
                if current is not None:
                    current.refreshing = False
                    if _is_transient_error(exc):
                        current.is_stale = True
                        current.last_error = exc
                        current.expires_at = _monotonic() + min(
                            max(self._settings.cache_ttl, 5.0), 10.0
                        )
                    else:
                        current.expires_at = _monotonic() + max(self._settings.cache_ttl, 10.0)
            self._settings.notify_error(profile_id, exc)

    async def prefetch(
        self, profile_ids: Iterable[str], *, raise_on_error: bool = False
    ) -> dict[str, ModelConfig]:
        ids = list(dict.fromkeys(profile_ids))
        if not ids:
            return {}
        results = await asyncio.gather(
            *(self.get(pid, force_refresh=True) for pid in ids), return_exceptions=True
        )
        loaded: dict[str, ModelConfig] = {}
        for pid, item in zip(ids, results, strict=True):
            if isinstance(item, ModelConfig):
                loaded[pid] = item
            elif isinstance(item, Exception) and raise_on_error:
                raise item
        return loaded

    async def refresh(self, profile_id: str) -> ModelConfig:
        if self._settings.offline:
            return await self.get(profile_id)
        async with self._lock:
            if self._closed:
                raise ModelCompassError("AsyncModelConfigProvider is closed.")
            self._entries.pop(profile_id, None)
        return await self.get(profile_id, force_refresh=True)

    async def invalidate(self, profile_id: str | None = None) -> None:
        async with self._lock:
            if profile_id is None:
                self._entries.clear()
            else:
                self._entries.pop(profile_id, None)

    async def get_cache_info(self, profile_id: str) -> ProviderCacheInfo | None:
        async with self._lock:
            entry = self._entries.get(profile_id)
            return _info_from_entry(profile_id, entry) if entry is not None else None

    async def close(self) -> None:
        async with self._lock:
            if self._closed:
                return
            self._closed = True
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        await self._client.close()

    async def __aenter__(self) -> AsyncModelConfigProvider:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.close()
