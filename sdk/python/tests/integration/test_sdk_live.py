from __future__ import annotations

import asyncio
import os
import uuid

import pytest
from openai import AsyncOpenAI, OpenAI

from modelcompass import (
    AsyncModelCompassClient,
    AsyncModelConfigProvider,
    ModelCompassClient,
    ModelConfigProvider,
    NotFoundError,
    RevisionConflictError,
)

LIVE_ENABLED = os.getenv("MODELCOMPASS_LIVE_TEST") == "1"
LIVE_BASE = os.getenv(
    "MODELCOMPASS_LIVE_API_BASE_URL", "http://127.0.0.1:8000/model-compass/api/v1"
)

pytestmark = pytest.mark.skipif(
    not LIVE_ENABLED, reason="Set MODELCOMPASS_LIVE_TEST=1 to run against a running server"
)


def test_live_management_provider_and_health_end_to_end() -> None:
    suffix = uuid.uuid4().hex[:8]
    created_ids: list[str] = []

    payload = {
        "name": f"SDK live integration {suffix}",
        "model": "sdk-live-chat",
        "model_type": "llm",
        "protocol": "openai.chat_completions",
        "connection": {
            "provider": "sdk-live",
            # Reachable TCP port from inside the app container (itself), no external network needed.
            "base_url": "http://127.0.0.1:8000",
            "api_key": f"sk-live-{suffix}",
            "auth_type": "bearer",
            "headers": {},
            "timeout_seconds": 30,
            "max_retries": 1,
        },
        "default_params": {"temperature": 0.3},
        "capabilities": {"streaming": True},
        "metadata": {"purpose": "sdk-live-test"},
        "enabled": True,
    }

    with ModelCompassClient(LIVE_BASE, max_retries=2) as client:
        try:
            server_health = client.get_server_health()
            assert server_health.status == "ok"
            assert server_health.database == "up"

            # Idempotent create with explicit key
            key = f"sdk-live-{suffix}"
            profile = client.profiles.create(payload, idempotency_key=key)
            created_ids.append(profile.id)
            replay = client.profiles.create(payload, idempotency_key=key)
            assert replay.id == profile.id

            listed = client.profiles.list(keyword=suffix)
            assert listed.total == 1 and listed.items[0].id == profile.id
            assert listed.items[0].health.status == "unknown"
            assert any(item.id == profile.id for item in client.profiles.iter_all(keyword=suffix))

            runtime = client.profiles.get_runtime_config(profile.id)
            assert runtime.config is not None and runtime.config.revision == 1
            assert runtime.etag == '"1"'
            not_modified = client.profiles.get_runtime_config(
                profile.id, if_none_match=runtime.etag
            )
            assert not_modified.not_modified is True

            # Runtime provider fetch, cache, and OpenAI adapter
            with ModelConfigProvider(LIVE_BASE, cache_ttl=60) as provider:
                provider.prefetch([profile.id])
                cfg = provider.get(profile.id)
                assert cfg.id == profile.id
                assert cfg.connection.api_key == f"sk-live-{suffix}"
                assert "sk-live-" not in repr(cfg)
                oclient = cfg.openai_client()
                assert isinstance(oclient, OpenAI)
                aclient = cfg.async_openai_client()
                assert isinstance(aclient, AsyncOpenAI)
                kwargs = cfg.chat_kwargs(max_tokens=16)
                assert kwargs["model"] == "sdk-live-chat" and kwargs["temperature"] == 0.3

            # Optimistic concurrency check on profile revision
            updated = client.profiles.update(
                profile.id, {"default_params": {"temperature": 0.9}}, expected_revision=1
            )
            assert updated.revision == 2
            with pytest.raises(RevisionConflictError) as conflict_info:
                client.profiles.update(profile.id, {"description": "x"}, expected_revision=1)
            assert conflict_info.value.current_revision == 2

            # Health endpoints: draft connectivity probe and saved connectivity check
            draft_probe = client.health.test_draft(payload, mode="connectivity", timeout_seconds=5)
            assert draft_probe.status == "healthy"

            before_health = client.health.get(profile.id)
            saved_check = client.health.check(profile.id, mode="connectivity")
            assert saved_check.status == "healthy" and saved_check.mode == "connectivity"

            after_health = client.health.get(profile.id)
            # Connectivity check only records history; status/revision remain unchanged
            assert after_health.status == before_health.status == "unknown"
            assert after_health.health_revision == before_health.health_revision
            assert client.profiles.get(profile.id).revision == 2

            policy_updated = client.health.update_monitor(
                profile.id,
                {"interval_seconds": 120, "failure_threshold": 3},
                expected_health_revision=after_health.health_revision,
            )
            assert policy_updated.interval_seconds == 120
            assert policy_updated.health_revision == after_health.health_revision + 1

            history = client.health.list_checks(profile.id)
            assert history.total == 1 and history.items[0].mode == "connectivity"
            overview = client.health.overview()
            assert overview.total >= 1

            # Live async client and async provider
            async def run_async() -> None:
                async with AsyncModelCompassClient(LIVE_BASE) as aclient_mc:
                    assert (await aclient_mc.get_server_health()).status == "ok"
                    ap = await aclient_mc.profiles.get(profile.id)
                    assert ap.revision == 2
                    h = await aclient_mc.health.get(profile.id)
                    assert h.interval_seconds == 120

                async with AsyncModelConfigProvider(LIVE_BASE, cache_ttl=10) as aprovider:
                    acfg = await aprovider.get(profile.id)
                    assert acfg.revision == 2
                    assert acfg.default_params["temperature"] == 0.9

            asyncio.run(run_async())
        finally:
            for pid in created_ids:
                try:
                    current = client.profiles.get(pid)
                    client.profiles.delete(pid, expected_revision=current.revision)
                except NotFoundError:
                    pass

            # Cleanup verified
            for pid in created_ids:
                with pytest.raises(NotFoundError):
                    client.profiles.get(pid)
