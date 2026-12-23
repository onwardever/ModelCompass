from __future__ import annotations

import asyncio
from typing import Any

import httpx
import pytest
import respx

from modelcompass import (
    AsyncModelConfigProvider,
    ModelCompassConnectionError,
    ModelCompassError,
    ProfileUnavailableError,
)
from tests.conftest import BASE, runtime_dict


async def wait_async(predicate: Any, timeout: float = 3.0) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        if predicate():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("Async condition not met before timeout")


def test_async_provider_cache_background_and_304(mock_api: respx.MockRouter, clock: Any) -> None:
    updates: list[int] = []
    errors: list[Exception] = []
    state = {"rev": 1, "fail": False}

    def handler(request: httpx.Request) -> httpx.Response:
        if state["fail"]:
            return httpx.Response(503, json={"code": "INTERNAL_ERROR", "message": "down"})
        rev = state["rev"]
        if request.headers.get("If-None-Match") == f'"{rev}"':
            return httpx.Response(304, headers={"ETag": f'"{rev}"'})
        return httpx.Response(200, json=runtime_dict("p1", rev), headers={"ETag": f'"{rev}"'})

    route = mock_api.get(f"{BASE}/model-profiles/p1/runtime-config").mock(side_effect=handler)

    async def run() -> None:
        async with AsyncModelConfigProvider(
            BASE,
            cache_ttl=30,
            max_retries=0,
            on_update=lambda pid, cfg: updates.append(cfg.revision),
            on_error=lambda pid, exc: errors.append(exc),
        ) as provider:
            assert (await provider.get("p1")).revision == 1
            # fresh hit no network
            assert (await provider.get("p1")).revision == 1
            assert route.call_count == 1

            # Expire -> stale-while-revalidate fetches rev2 in background
            state["rev"] = 2
            clock.advance(31)
            assert (await provider.get("p1")).revision == 1
            await wait_async(
                lambda: (
                    provider._entries.get("p1") is not None
                    and provider._entries["p1"].config.revision == 2
                    and not provider._entries["p1"].refreshing
                )
            )
            assert updates == [2]

            # expire again -> 304 revalidate path keeps config and does not emit update
            clock.advance(31)
            assert (await provider.get("p1")).revision == 2
            await wait_async(
                lambda: route.call_count >= 3 and not provider._entries["p1"].refreshing
            )
            assert updates == [2]
            info = await provider.get_cache_info("p1")
            assert info is not None and info.is_stale is False and info.last_success_at is not None

            # 503 -> stale cached returned & background marks stale
            state["fail"] = True
            clock.advance(31)
            assert (await provider.get("p1")).revision == 2
            await wait_async(lambda: len(errors) >= 1 and not provider._entries["p1"].refreshing)
            info2 = await provider.get_cache_info("p1")
            assert info2 is not None and info2.is_stale is True

            # recover and manual refresh()
            state["fail"] = False
            state["rev"] = 3
            refreshed = await provider.refresh("p1")
            assert refreshed.revision == 3

            # invalidate one / all
            await provider.invalidate("p1")
            assert await provider.get_cache_info("p1") is None
            await provider.invalidate()
            assert provider._entries == {}

    asyncio.run(run())


def test_async_provider_zero_ttl_fallback_and_disabled(mock_api: respx.MockRouter) -> None:
    state = {"mode": "ok"}

    def handler(request: httpx.Request) -> httpx.Response:
        if state["mode"] == "404":
            return httpx.Response(404, json={"code": "NOT_FOUND", "message": "disabled"})
        if state["mode"] == "err":
            return httpx.Response(500, json={"code": "INTERNAL_ERROR", "message": "down"})
        return httpx.Response(200, json=runtime_dict("p1", 1))

    route = mock_api.get(f"{BASE}/model-profiles/p1/runtime-config").mock(side_effect=handler)
    fb = {
        "model": "fb-model",
        "model_type": "llm",
        "protocol": "openai.chat_completions",
        "connection": {"base_url": "http://fb/v1"},
    }

    async def run() -> None:
        async with AsyncModelConfigProvider(
            BASE, cache_ttl=0, max_retries=0, fallbacks={"p1": fb}
        ) as provider:
            assert (await provider.get("p1")).id == "p1"
            state["mode"] = "err"
            # 500 with cached + stale_if_error returns stale
            assert (await provider.get("p1")).model == "deepseek-chat"

            # cold 404 after invalidating cache -> returns configured fallback
            await provider.invalidate("p1")
            state["mode"] = "404"
            assert (await provider.get("p1")).model == "fb-model"

        state["mode"] = "ok"
        async with AsyncModelConfigProvider(
            BASE, cache_ttl=60, max_retries=0, serve_stale_on_disabled=True
        ) as p_keep:
            assert (await p_keep.get("p1")).revision == 1
            state["mode"] = "404"
            assert (await p_keep.get("p1", force_refresh=True)).revision == 1
            info = await p_keep.get_cache_info("p1")
            assert info is not None and info.is_stale is True

        # 404 without cache & with fallback -> returns fallback
        async with AsyncModelConfigProvider(
            BASE, cache_ttl=0, max_retries=0, fallbacks={"p1": fb}
        ) as p_fb:
            assert (await p_fb.get("p1")).model == "fb-model"

        # 404 without cache & without fallback -> raises ProfileUnavailableError
        async with AsyncModelConfigProvider(BASE, cache_ttl=0, max_retries=0) as p_none:
            with pytest.raises(ProfileUnavailableError):
                await p_none.get("p1")

        # connection error cold without fallback -> raises ModelCompassConnectionError
        async def conn_err(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("refused")

        route.mock(side_effect=conn_err)
        async with AsyncModelConfigProvider(BASE, cache_ttl=0, max_retries=0) as p_conn:
            with pytest.raises(ModelCompassConnectionError):
                await p_conn.get("p1")

    asyncio.run(run())


def test_async_provider_prefetch_offline_and_close(mock_api: respx.MockRouter) -> None:
    mock_api.get(f"{BASE}/model-profiles/a/runtime-config").mock(
        return_value=httpx.Response(200, json=runtime_dict("a", 1))
    )
    mock_api.get(f"{BASE}/model-profiles/b/runtime-config").mock(
        return_value=httpx.Response(503, json={"code": "INTERNAL_ERROR", "message": "x"})
    )

    async def run() -> None:
        async with AsyncModelConfigProvider(BASE, cache_ttl=0, max_retries=0) as provider:
            assert await provider.prefetch([]) == {}
            loaded = await provider.prefetch(["a", "b"])
            assert list(loaded) == ["a"]
            with pytest.raises(ModelCompassError):
                await provider.prefetch(["b"], raise_on_error=True)
            # 422 non-transient cold error propagates
            mock_api.get(f"{BASE}/model-profiles/c422/runtime-config").mock(
                return_value=httpx.Response(
                    422, json={"code": "VALIDATION_ERROR", "message": "bad"}
                )
            )
            with pytest.raises(ModelCompassError):
                await provider.get("c422")

        closed = AsyncModelConfigProvider(BASE)
        await closed.close()
        with pytest.raises(ModelCompassError):
            await closed.get("a")
        with pytest.raises(ModelCompassError):
            await closed.refresh("a")

        # offline async provider
        fb = {
            "model": "m",
            "model_type": "llm",
            "protocol": "openai.chat_completions",
            "connection": {"base_url": "http://x/v1"},
        }
        async with AsyncModelConfigProvider(BASE, offline=True, fallbacks={"a": fb}) as offline:
            assert (await offline.get("a")).model == "m"
            assert (await offline.get("a", force_refresh=True)).model == "m"
            assert (await offline.prefetch(["a"]))["a"].model == "m"
            with pytest.raises(ModelCompassConnectionError):
                await offline.get("missing")

    asyncio.run(run())


def test_async_provider_cancel_during_background_refresh(
    mock_api: respx.MockRouter, clock: Any
) -> None:
    async def slow_handler(request: httpx.Request) -> httpx.Response:
        if request.headers.get("If-None-Match"):
            await asyncio.sleep(5)
        return httpx.Response(200, json=runtime_dict("p1", 1))

    mock_api.get(f"{BASE}/model-profiles/p1/runtime-config").mock(side_effect=slow_handler)

    async def run() -> None:
        provider = AsyncModelConfigProvider(BASE, cache_ttl=1, max_retries=0)
        await provider.get("p1")
        clock.advance(5)
        await provider.get("p1")  # schedules background task
        await asyncio.sleep(0.05)  # let background task start awaiting slow request
        await provider.close()  # cancels background tasks
        await provider.close()  # idempotent

    asyncio.run(run())
