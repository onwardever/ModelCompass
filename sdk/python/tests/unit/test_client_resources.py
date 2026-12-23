from __future__ import annotations

import asyncio
from typing import Any

import httpx
import pytest
import respx

from modelcompass import (
    AsyncModelCompassClient,
    BadRequestError,
    HealthCheckInProgressError,
    HealthRevisionConflictError,
    IdempotencyConflictError,
    ModelCompassAPIError,
    ModelCompassClient,
    ModelCompassTimeoutError,
    NotFoundError,
    RevisionConflictError,
    ValidationError,
)
from tests.conftest import (
    BASE,
    health_check_dict,
    health_probe_dict,
    health_summary_dict,
    profile_dict,
    runtime_dict,
    summary_dict,
)


def test_server_health_and_profiles_crud(mock_api: respx.MockRouter) -> None:
    mock_api.get("http://mc.test/model-compass/healthz").mock(
        return_value=httpx.Response(200, json={"status": "ok", "database": "up"})
    )
    mock_api.get(f"{BASE}/model-profiles").mock(
        return_value=httpx.Response(
            200,
            json={
                "items": [summary_dict("a"), summary_dict("b")],
                "total": 2,
                "page": 1,
                "page_size": 2,
            },
        )
    )
    mock_api.post(f"{BASE}/model-profiles").mock(
        return_value=httpx.Response(201, json=profile_dict("new-id", 1))
    )
    mock_api.get(f"{BASE}/model-profiles/new-id").mock(
        return_value=httpx.Response(200, json=profile_dict("new-id", 1))
    )
    mock_api.patch(f"{BASE}/model-profiles/new-id").mock(
        return_value=httpx.Response(200, json=profile_dict("new-id", 2))
    )
    mock_api.delete(f"{BASE}/model-profiles/new-id").mock(return_value=httpx.Response(204))

    with ModelCompassClient(BASE, token="mc-token") as client:
        health = client.get_server_health()
        assert health.status == "ok" and health.database == "up"

        page = client.profiles.list(
            keyword="Profile",
            enabled=True,
            model_type="llm",
            protocol="openai.chat_completions",
            page_size=2,
        )
        assert page.total == 2 and page.items[0].health.status == "healthy"

        created = client.profiles.create({"name": "n", "model": "m"}, idempotency_key="fixed-key")
        assert created.id == "new-id" and created.enabled is True

        got = client.profiles.get("new-id")
        assert got.id == "new-id"

        updated = client.profiles.update("new-id", {"description": "x"}, expected_revision=1)
        assert updated.revision == 2

        client.profiles.delete("new-id", expected_revision=2)


def test_create_headers_and_idempotent_retry(
    mock_api: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    route = mock_api.post(f"{BASE}/model-profiles").mock(
        side_effect=[
            httpx.Response(503, json={"code": "INTERNAL_ERROR", "message": "busy"}),
            httpx.Response(201, json=profile_dict("p-ok", 1)),
        ]
    )
    client = ModelCompassClient(BASE, max_retries=2)
    created = client.profiles.create({"name": "n"}, idempotency_key="idem-42")
    assert created.id == "p-ok"
    assert route.call_count == 2
    assert route.calls[0].request.headers["Idempotency-Key"] == "idem-42"
    assert route.calls[1].request.headers["Idempotency-Key"] == "idem-42"
    assert route.calls[0].request.headers["X-Client-Request-Id"]
    assert "mc-token" not in route.calls[0].request.headers.get("Authorization", "")
    client.close()


def test_retries_on_get_and_no_retry_on_patch(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    with respx.mock(assert_all_called=False) as router:
        get_route = router.get(f"{BASE}/model-profiles/conn-p1").mock(
            side_effect=[
                httpx.ConnectError("conn failed"),
                httpx.ReadTimeout("read timeout"),
                httpx.Response(200, json=profile_dict("conn-p1")),
            ]
        )
        client = ModelCompassClient(BASE, max_retries=3)
        assert client.profiles.get("conn-p1").id == "conn-p1"
        assert get_route.call_count == 3
        client.close()

        patch_route = router.patch(f"{BASE}/model-profiles/patch-p1").mock(
            return_value=httpx.Response(500, json={"code": "INTERNAL_ERROR", "message": "err"})
        )
        client2 = ModelCompassClient(BASE, max_retries=3)
        with pytest.raises(ModelCompassAPIError) as exc_info:
            client2.profiles.update("patch-p1", {"name": "x"})
        assert exc_info.value.status_code == 500
        assert patch_route.call_count == 1
        client2.close()

        def raise_timeout(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("too slow")

        timeout_route = router.get(f"{BASE}/model-profiles/timeout-p1").mock(
            side_effect=raise_timeout
        )
        client3 = ModelCompassClient(BASE, max_retries=1)
        with pytest.raises(ModelCompassTimeoutError):
            client3.profiles.get("timeout-p1")
        assert timeout_route.call_count == 2
        client3.close()


def test_iter_all_paginates(mock_api: respx.MockRouter) -> None:
    pages = [
        {"items": [summary_dict("a"), summary_dict("b")], "total": 5, "page": 1, "page_size": 2},
        {"items": [summary_dict("c"), summary_dict("d")], "total": 5, "page": 2, "page_size": 2},
        {"items": [summary_dict("e")], "total": 5, "page": 3, "page_size": 2},
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        idx = int(dict(request.url.params)["page"]) - 1
        return httpx.Response(200, json=pages[idx])

    route = mock_api.get(f"{BASE}/model-profiles").mock(side_effect=handler)
    client = ModelCompassClient(BASE)
    items = list(client.profiles.iter_all(page_size=2))
    assert [i.id for i in items] == ["a", "b", "c", "d", "e"]
    assert route.call_count == 3

    # Empty first page stops immediately.
    route.mock(
        return_value=httpx.Response(200, json={"items": [], "total": 0, "page": 1, "page_size": 50})
    )
    before = route.call_count
    assert list(client.profiles.iter_all()) == []
    assert route.call_count - before == 1


def test_error_mapping(mock_api: respx.MockRouter) -> None:
    cases = [
        (400, {"code": "INVALID_ETAG", "message": "bad etag"}, BadRequestError),
        (404, {"code": "NOT_FOUND", "message": "missing"}, NotFoundError),
        (409, {"code": "IDEMPOTENCY_CONFLICT", "message": "key"}, IdempotencyConflictError),
        (409, {"code": "HEALTH_CHECK_IN_PROGRESS", "message": "busy"}, HealthCheckInProgressError),
    ]
    client = ModelCompassClient(BASE, max_retries=0)
    for status, body, expected in cases:
        route = mock_api.get(f"{BASE}/model-profiles/x").mock(
            return_value=httpx.Response(status, json=body)
        )
        with pytest.raises(expected):
            client.profiles.get("x")
        route.reset()

    mock_api.patch(f"{BASE}/model-profiles/rev412").mock(
        return_value=httpx.Response(
            412,
            json={
                "code": "REVISION_CONFLICT",
                "message": "rev",
                "details": {"current_revision": 9},
            },
        )
    )
    with pytest.raises(RevisionConflictError) as exc_info:
        client.profiles.update("rev412", {"name": "n"}, expected_revision=1)
    assert exc_info.value.current_revision == 9

    mock_api.patch(f"{BASE}/model-profiles/hm/health-monitor").mock(
        return_value=httpx.Response(
            412,
            json={
                "code": "HEALTH_REVISION_CONFLICT",
                "message": "h",
                "details": {"current_health_revision": 5},
            },
        )
    )
    with pytest.raises(HealthRevisionConflictError) as h_exc:
        client.health.update_monitor("hm", {"interval_seconds": 60}, expected_health_revision=2)
    assert h_exc.value.current_health_revision == 5

    mock_api.post(f"{BASE}/model-profiles").mock(
        return_value=httpx.Response(
            422,
            json={
                "code": "VALIDATION_ERROR",
                "message": "bad",
                "details": {"errors": [{"loc": ["name"], "msg": "missing"}]},
            },
        )
    )
    with pytest.raises(ValidationError) as v_exc:
        client.profiles.create({"name": "a"})
    assert v_exc.value.errors == [{"loc": ["name"], "msg": "missing"}]

    # Non-JSON error body
    mock_api.get(f"{BASE}/model-profiles/badjson").mock(
        return_value=httpx.Response(502, text="Bad Gateway")
    )
    with pytest.raises(ModelCompassAPIError) as j_exc:
        client.profiles.get("badjson")
    assert j_exc.value.code == "HTTP_502"

    # Non-JSON 200 body and schema-mismatch 200 body
    mock_api.get(f"{BASE}/model-profiles/html").mock(
        return_value=httpx.Response(200, text="<html></html>")
    )
    with pytest.raises(ModelCompassAPIError) as h2:
        client.profiles.get("html")
    assert h2.value.code == "INVALID_RESPONSE"

    mock_api.get(f"{BASE}/model-profiles/empty").mock(
        return_value=httpx.Response(200, json={"wrong": 1})
    )
    with pytest.raises(ModelCompassAPIError) as h3:
        client.profiles.get("empty")
    assert h3.value.code == "INVALID_RESPONSE"


def test_runtime_config_conditional_get(mock_api: respx.MockRouter) -> None:
    route = mock_api.get(f"{BASE}/model-profiles/p1/runtime-config").mock(
        side_effect=[
            httpx.Response(200, json=runtime_dict("p1", 2), headers={"ETag": '"2"'}),
            httpx.Response(304, headers={"ETag": '"2"'}),
        ]
    )
    client = ModelCompassClient(BASE)
    first = client.profiles.get_runtime_config("p1")
    assert first.not_modified is False and first.etag == '"2"' and first.revision == 2
    assert first.config is not None

    second = client.profiles.get_runtime_config("p1", if_none_match='"2"')
    assert second.not_modified is True and second.config is None
    assert route.calls[1].request.headers["If-None-Match"] == '"2"'


def test_health_endpoints_and_probe_timeout() -> None:
    seen_timeouts: list[Any] = []

    def handler(request: httpx.Request) -> httpx.Response:
        timeout_ext = request.extensions.get("timeout") or {}
        seen_timeouts.append(timeout_ext.get("read"))
        path = request.url.path
        if (
            path.endswith("/health-checks")
            and request.method == "POST"
            and path.endswith("model-profiles/health-checks")
        ):
            return httpx.Response(200, json=health_probe_dict())
        if path.endswith("/health-summary"):
            return httpx.Response(
                200, json={"total": 1, "healthy": 1, "degraded": 0, "unhealthy": 0, "unknown": 0}
            )
        if path.endswith("/health") and request.method == "GET":
            return httpx.Response(200, json=health_summary_dict("p1"))
        if path.endswith("/health-monitor") and request.method == "PATCH":
            return httpx.Response(200, json=health_summary_dict("p1"))
        if path.endswith("/health-checks") and request.method == "GET":
            return httpx.Response(
                200,
                json={"items": [health_check_dict("p1")], "total": 1, "page": 1, "page_size": 10},
            )
        if path.endswith("/health-checks") and request.method == "POST":
            import json as _json

            body = _json.loads(request.content.decode())
            data = health_check_dict("p1")
            data["mode"] = body.get("mode", "model")
            return httpx.Response(200, json=data)
        raise AssertionError(f"unexpected path {path}")

    custom_http = httpx.Client(transport=httpx.MockTransport(handler))
    client = ModelCompassClient(BASE, http_client=custom_http)
    probe = client.health.test_draft({"model": "x"}, mode="model", timeout_seconds=25)
    assert probe.status == "healthy"
    assert seen_timeouts[0] == 30.0

    assert client.health.overview().healthy == 1
    summary = client.health.get("p1")
    assert summary.health_revision == 2
    updated = client.health.update_monitor(
        "p1", {"interval_seconds": 120}, expected_health_revision=2
    )
    assert updated.profile_id == "p1"
    chk = client.health.check("p1", mode="connectivity")
    assert chk.mode == "connectivity"
    assert seen_timeouts[-1] == 35.0
    history = client.health.list_checks("p1", status="healthy", page_size=10)
    assert history.total == 1

    client.close()
    assert not custom_http.is_closed
    custom_http.close()


def test_custom_http_client_without_base_url_and_token_headers(mock_api: respx.MockRouter) -> None:
    route = mock_api.get("http://custom.test/v1/model-profiles/p1").mock(
        return_value=httpx.Response(200, json=profile_dict("p1"))
    )
    custom = httpx.Client()
    client = ModelCompassClient(
        "http://custom.test/v1",
        token="secret-tok",
        http_client=custom,
        default_headers={"X-Team": "ai"},
    )
    client.profiles.get("p1")
    sent = route.calls[0].request.headers
    assert sent["Authorization"] == "Bearer secret-tok"
    assert sent["X-Team"] == "ai"
    assert sent["User-Agent"].startswith("modelcompass-python/")
    client.close()
    assert not custom.is_closed
    custom.close()


def test_async_client_full_surface(mock_api: respx.MockRouter) -> None:
    mock_api.get("http://mc.test/model-compass/healthz").mock(
        return_value=httpx.Response(200, json={"status": "ok", "database": "up"})
    )

    def list_handler(request: httpx.Request) -> httpx.Response:
        page = int(dict(request.url.params).get("page", "1"))
        item_id = "b" if page == 2 else "a"
        return httpx.Response(
            200, json={"items": [summary_dict(item_id)], "total": 2, "page": page, "page_size": 1}
        )

    mock_api.get(f"{BASE}/model-profiles").mock(side_effect=list_handler)
    mock_api.post(f"{BASE}/model-profiles").mock(
        return_value=httpx.Response(201, json=profile_dict("a"))
    )
    mock_api.get(f"{BASE}/model-profiles/a").mock(
        return_value=httpx.Response(200, json=profile_dict("a"))
    )
    mock_api.patch(f"{BASE}/model-profiles/a").mock(
        return_value=httpx.Response(200, json=profile_dict("a", 2))
    )
    mock_api.delete(f"{BASE}/model-profiles/a").mock(return_value=httpx.Response(204))
    mock_api.get(f"{BASE}/model-profiles/a/runtime-config").mock(
        side_effect=[
            httpx.Response(200, json=runtime_dict("a", 1), headers={"ETag": '"1"'}),
            httpx.Response(304, headers={"ETag": '"1"'}),
        ]
    )
    mock_api.post(f"{BASE}/model-profiles/health-checks").mock(
        return_value=httpx.Response(200, json=health_probe_dict())
    )
    mock_api.get(f"{BASE}/model-profiles/health-summary").mock(
        return_value=httpx.Response(
            200, json={"total": 1, "healthy": 1, "degraded": 0, "unhealthy": 0, "unknown": 0}
        )
    )
    mock_api.get(f"{BASE}/model-profiles/a/health").mock(
        return_value=httpx.Response(200, json=health_summary_dict("a"))
    )
    mock_api.patch(f"{BASE}/model-profiles/a/health-monitor").mock(
        return_value=httpx.Response(200, json=health_summary_dict("a"))
    )
    mock_api.post(f"{BASE}/model-profiles/a/health-checks").mock(
        return_value=httpx.Response(200, json=health_check_dict("a"))
    )
    mock_api.get(f"{BASE}/model-profiles/a/health-checks").mock(
        return_value=httpx.Response(
            200, json={"items": [health_check_dict("a")], "total": 1, "page": 1, "page_size": 5}
        )
    )

    async def run() -> None:
        async with AsyncModelCompassClient(BASE, token="tok") as client:
            assert (await client.get_server_health()).status == "ok"
            items = [item.id async for item in client.profiles.iter_all(page_size=1)]
            assert items == ["a", "b"]

            # list explicit
            assert (await client.profiles.list(page=1, page_size=1)).total == 2

            # create with auto idempotency key
            created = await client.profiles.create({"name": "x", "model": "m"})
            assert created.id == "a"
            assert (await client.profiles.get("a")).id == "a"
            assert (
                await client.profiles.update("a", {"name": "y"}, expected_revision=1)
            ).revision == 2
            await client.profiles.delete("a", expected_revision=2)

            # extra list page empty stop branch
            first = await client.profiles.get_runtime_config("a")
            assert first.revision == 1
            second = await client.profiles.get_runtime_config("a", if_none_match='"1"')
            assert second.not_modified is True

            assert (
                await client.health.test_draft({"model": "m"}, timeout_seconds=2)
            ).latency_ms == 20
            assert (await client.health.overview()).total == 1
            assert (await client.health.get("a")).health_revision == 2
            assert (
                await client.health.update_monitor(
                    "a", {"interval_seconds": 60}, expected_health_revision=1
                )
            ).profile_id == "a"
            assert (await client.health.check("a")).id == "chk-1"
            assert (await client.health.list_checks("a", page_size=5)).total == 1

    asyncio.run(run())
