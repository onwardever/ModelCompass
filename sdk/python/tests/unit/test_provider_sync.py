from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from modelcompass import (
    ModelCompassConnectionError,
    ModelCompassError,
    ModelConfigProvider,
    ProfileUnavailableError,
)
from tests.conftest import BASE, runtime_dict


def wait_until(predicate: Any, timeout: float = 3.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.02)
    raise AssertionError("Condition was not met before timeout")


def test_fresh_cache_and_copy_isolation(mock_api: respx.MockRouter) -> None:
    route = mock_api.get(f"{BASE}/model-profiles/p1/runtime-config").mock(
        return_value=httpx.Response(200, json=runtime_dict("p1", 1), headers={"ETag": '"1"'})
    )
    with ModelConfigProvider(BASE, cache_ttl=60, max_retries=0) as provider:
        c1 = provider.get("p1")
        c2 = provider.get("p1")
        assert c1.revision == 1 and c2.revision == 1
        assert c1 is not c2
        c1.default_params["polluted"] = True
        assert "polluted" not in provider.get("p1").default_params
        assert route.call_count == 1

        # Prefetch with 1 item and force refresh + invalidate
        provider.prefetch(["p1"])
        assert route.call_count == 2
        provider.invalidate("p1")
        provider.get("p1")
        assert route.call_count == 3
        provider.invalidate()
        assert provider.get_cache_info("p1") is None


def test_ttl_expiry_stale_while_revalidate_and_304(mock_api: respx.MockRouter, clock: Any) -> None:
    updates: list[tuple[str, int]] = []
    state = {"rev": 1}

    def handler(request: httpx.Request) -> httpx.Response:
        inm = request.headers.get("If-None-Match")
        rev = int(state["rev"])
        if inm == f'"{rev}"':
            return httpx.Response(304, headers={"ETag": f'"{rev}"'})
        return httpx.Response(200, json=runtime_dict("p1", rev), headers={"ETag": f'"{rev}"'})

    route = mock_api.get(f"{BASE}/model-profiles/p1/runtime-config").mock(side_effect=handler)
    with ModelConfigProvider(
        BASE,
        cache_ttl=60,
        max_retries=0,
        on_update=lambda pid, cfg: updates.append((pid, cfg.revision)),
    ) as provider:
        assert provider.get("p1").revision == 1
        state["rev"] = 2
        clock.advance(61)

        # First stale-while-revalidate: returns rev1 immediately, background fetches rev2
        stale_immediate = provider.get("p1")
        assert stale_immediate.revision == 1

        def is_rev2() -> bool:
            info = provider.get_cache_info("p1")
            return info is not None and info.config.revision == 2

        wait_until(is_rev2)
        assert updates == [("p1", 2)]
        assert route.call_count == 2

        # Fresh now -> no HTTP call
        assert provider.get("p1").revision == 2
        assert route.call_count == 2

        # Expire again, server has no change (304) -> object kept, TTL extended, no on_update
        clock.advance(61)
        assert provider.get("p1").revision == 2
        wait_until(lambda: route.call_count >= 3)
        clock.advance(30)
        assert provider.get("p1").revision == 2
        assert route.call_count == 3
        assert updates == [("p1", 2)]
        info = provider.get_cache_info("p1")
        assert (
            info is not None
            and info.is_stale is False
            and info.last_error is None
            and info.last_success_at is not None
        )


def test_singleflight_background_refresh(mock_api: respx.MockRouter, clock: Any) -> None:
    from threading import Event

    release = Event()
    state = {"rev": 1}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.headers.get("If-None-Match"):
            release.wait(timeout=2.0)
        return httpx.Response(
            200, json=runtime_dict("p1", state["rev"]), headers={"ETag": f'"{state["rev"]}"'}
        )

    route = mock_api.get(f"{BASE}/model-profiles/p1/runtime-config").mock(side_effect=handler)
    with ModelConfigProvider(BASE, cache_ttl=10, max_retries=0) as provider:
        assert provider.get("p1").revision == 1
        state["rev"] = 2
        clock.advance(11)
        assert provider.get("p1").revision == 1
        time.sleep(0.05)
        # Multiple gets while refresh in flight still trigger only one background request
        provider.get("p1")
        provider.get("p1")
        release.set()
        wait_until(lambda: route.call_count >= 2)
        time.sleep(0.1)
        assert route.call_count == 2


def test_stale_if_error_recovery_and_retry_backoff(mock_api: respx.MockRouter, clock: Any) -> None:
    errors: list[Exception] = []
    state = {"fail": False, "rev": 1}

    def handler(request: httpx.Request) -> httpx.Response:
        if state["fail"]:
            return httpx.Response(503, json={"code": "INTERNAL_ERROR", "message": "down"})
        return httpx.Response(
            200, json=runtime_dict("p1", state["rev"]), headers={"ETag": f'"{state["rev"]}"'}
        )

    mock_api.get(f"{BASE}/model-profiles/p1/runtime-config").mock(side_effect=handler)
    with ModelConfigProvider(
        BASE, cache_ttl=30, max_retries=0, on_error=lambda pid, exc: errors.append(exc)
    ) as provider:
        provider.get("p1")
        clock.advance(31)
        state["fail"] = True
        # Expired hit returns stale immediately and schedules background refresh
        assert provider.get("p1").revision == 1
        wait_until(lambda: len(errors) >= 1)
        info = provider.get_cache_info("p1")
        assert info is not None and info.is_stale is True and info.last_error is not None

        # Server recovers with new rev2; advance past short retry window
        state["fail"] = False
        state["rev"] = 2
        clock.advance(11)
        provider.get("p1")

        def is_fresh() -> bool:
            info = provider.get_cache_info("p1")
            return info is not None and not info.is_stale

        wait_until(is_fresh)
        assert provider.get("p1").revision == 2


def test_cache_ttl_zero_and_stale_on_transient_error(mock_api: respx.MockRouter) -> None:
    state = {"fail": False}

    def handler(request: httpx.Request) -> httpx.Response:
        if state["fail"]:
            return httpx.Response(500, json={"code": "INTERNAL_ERROR", "message": "x"})
        return httpx.Response(200, json=runtime_dict("p1", 1))

    route = mock_api.get(f"{BASE}/model-profiles/p1/runtime-config").mock(side_effect=handler)
    with ModelConfigProvider(BASE, cache_ttl=0, max_retries=0) as provider:
        assert provider.get("p1").revision == 1
        state["fail"] = True
        # Always fetches; on 5xx falls back to stale cached config in memory
        assert provider.get("p1").revision == 1
        assert route.call_count == 2
        state["fail"] = False
        provider.get("p1")
        assert route.call_count == 3


def test_cold_failures_fallbacks_and_fallback_file(
    mock_api: respx.MockRouter, tmp_path: Path
) -> None:
    route = mock_api.get(f"{BASE}/model-profiles/p1/runtime-config").mock(
        side_effect=httpx.ConnectError("unreachable")
    )
    # No fallback -> raises
    with (
        ModelConfigProvider(BASE, cache_ttl=0, max_retries=0) as provider,
        pytest.raises(ModelCompassConnectionError),
    ):
        provider.get("p1")

    # Fallback via per-call dict (minimal fields auto-filled) and preconfigured fallbacks
    fb_data = {
        "model": "local-llm",
        "model_type": "llm",
        "protocol": "openai.chat_completions",
        "connection": {"base_url": "http://local.test/v1", "api_key": "local-key"},
    }
    fallback_file = tmp_path / "fallbacks.json"
    fallback_file.write_text(json.dumps({"p2": fb_data}), encoding="utf-8")
    with ModelConfigProvider(
        BASE, cache_ttl=60, max_retries=0, fallbacks={"p1": fb_data}, fallback_file=fallback_file
    ) as provider:
        cfg = provider.get("p1")
        assert cfg.id == "p1" and cfg.model == "local-llm"
        assert cfg.endpoint == "/chat/completions"
        assert cfg.connection.api_key == "local-key"
        # Cold 404 fallback for p1 works too
        route.mock(return_value=httpx.Response(404, json={"code": "NOT_FOUND", "message": "gone"}))
        assert provider.get("p1", force_refresh=True).model == "local-llm"
        # Preconfigured p2 from file used when network fails:
        mock_api.get(f"{BASE}/model-profiles/p2/runtime-config").mock(
            return_value=httpx.Response(503, json={"code": "INTERNAL_ERROR", "message": "down"})
        )
        assert provider.get("p2", fallback=fb_data).model == "local-llm"
        p2_cfg = provider.get("p2")
        assert p2_cfg.model == "local-llm" and p2_cfg.id == "p2"

    bad_file = tmp_path / "bad.json"
    bad_file.write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(ValueError):
        ModelConfigProvider(BASE, fallback_file=bad_file)


def test_404_disabled_profile_semantics(mock_api: respx.MockRouter) -> None:
    route = mock_api.get(f"{BASE}/model-profiles/p1/runtime-config").mock(
        return_value=httpx.Response(200, json=runtime_dict("p1", 1))
    )
    with ModelConfigProvider(BASE, cache_ttl=0, max_retries=0) as provider:
        provider.get("p1")
        route.mock(
            return_value=httpx.Response(404, json={"code": "NOT_FOUND", "message": "disabled"})
        )
        with pytest.raises(ProfileUnavailableError):
            provider.get("p1")
        assert provider.get_cache_info("p1") is None

    # With serve_stale_on_disabled=True keeps cached config
    route.mock(return_value=httpx.Response(200, json=runtime_dict("p1", 1)))
    with ModelConfigProvider(
        BASE, cache_ttl=60, serve_stale_on_disabled=True, max_retries=0
    ) as provider:
        provider.get("p1")
        route.mock(
            return_value=httpx.Response(404, json={"code": "NOT_FOUND", "message": "disabled"})
        )
        assert provider.get("p1", force_refresh=True).revision == 1
        assert provider.get_cache_info("p1").is_stale is True  # type: ignore[union-attr]


def test_offline_mode_prefetch_and_closed_errors(mock_api: respx.MockRouter) -> None:
    fb = {
        "model": "m",
        "model_type": "llm",
        "protocol": "openai.chat_completions",
        "connection": {"base_url": "http://x/v1", "api_key": "k"},
    }
    offline = ModelConfigProvider(BASE, offline=True, fallbacks={"a": fb, "b": fb})
    assert offline.get("a").model == "m"
    loaded = offline.prefetch(["a", "b", "c"], raise_on_error=False)
    assert loaded["a"].model == "m"  # c has no fallback -> omitted
    assert "c" not in loaded
    with pytest.raises(ModelCompassConnectionError):
        offline.get("c")
    with pytest.raises(ModelCompassConnectionError):
        offline.refresh("c")
    assert offline.get("a", force_refresh=True).revision == 0
    offline.close()

    online = ModelConfigProvider(BASE, cache_ttl=10)
    online.start()
    online.start()
    online.close()
    online.close()
    with pytest.raises(ModelCompassError):
        online.get("a")
    with pytest.raises(ModelCompassError):
        online.start()

    with pytest.raises(ValueError):
        ModelConfigProvider(BASE, cache_ttl=-1)


def test_prefetch_parallel_and_raise_on_error(mock_api: respx.MockRouter) -> None:
    mock_api.get(f"{BASE}/model-profiles/a/runtime-config").mock(
        return_value=httpx.Response(200, json=runtime_dict("a", 1))
    )
    mock_api.get(f"{BASE}/model-profiles/b/runtime-config").mock(
        return_value=httpx.Response(503, json={"code": "INTERNAL_ERROR", "message": "x"})
    )
    with ModelConfigProvider(BASE, max_retries=0) as provider:
        loaded = provider.prefetch(["a", "b"])
        assert set(loaded.keys()) == {"a"}
        with pytest.raises(ModelCompassError):
            provider.prefetch(["b"], raise_on_error=True)
        provider.refresh("a")

    # refresh on closed provider raises
    closed = ModelConfigProvider(BASE)
    closed.close()
    with pytest.raises(ModelCompassError):
        closed.refresh("a")


def test_refresh_pop_and_non_transient_422_propagates(mock_api: respx.MockRouter) -> None:
    route = mock_api.get(f"{BASE}/model-profiles/p1/runtime-config").mock(
        return_value=httpx.Response(422, json={"code": "VALIDATION_ERROR", "message": "bad"})
    )
    with ModelConfigProvider(BASE, max_retries=0) as provider:
        with pytest.raises(ModelCompassError):
            provider.get("p1")
        assert route.call_count == 1
