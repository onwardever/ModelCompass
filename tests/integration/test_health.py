import json
import threading
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.database import get_session_factory
from app.health.scheduler import HealthScheduler
from app.health.service import execute_profile_probe
from app.schemas.health_common import ProbeMode
from tests.conftest import API, create_profile

RECEIVED_REQUESTS: list[dict[str, Any]] = []


class FakeModelHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        return

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        content_type = self.headers.get("Content-Type", "")
        body: dict[str, Any] = {}
        if "application/json" in content_type:
            body = json.loads(raw.decode("utf-8")) if raw else {}
        RECEIVED_REQUESTS.append(
            {
                "path": self.path,
                "body": body,
                "content_type": content_type,
                "authorization": self.headers.get("Authorization"),
            }
        )
        model = str(body.get("model", ""))
        if "rate-limit" in model:
            self._json(429, {"error": "rate limit"})
            return
        if "auth-error" in model:
            self._json(401, {"error": "invalid key"})
            return
        if "not-found" in model:
            self._json(404, {"error": "model missing"})
            return
        if "bad-request" in model:
            self._json(400, {"error": "bad request"})
            return
        if "fail-500" in model:
            self._json(503, {"error": "unavailable"})
            return
        if "bad-shape" in model:
            self._json(200, {"unexpected": True})
            return

        if self.path.endswith("/chat/completions"):
            self._json(200, {"choices": [{"message": {"role": "assistant", "content": "pong"}}]})
        elif self.path.endswith("/responses"):
            self._json(200, {"output_text": "pong", "output": []})
        elif self.path.endswith("/embeddings"):
            self._json(200, {"data": [{"embedding": [0.1, 0.2], "index": 0}]})
        elif self.path.endswith("/rerank"):
            self._json(200, {"results": [{"index": 0, "relevance_score": 0.9}]})
        elif self.path.endswith("/audio/transcriptions"):
            self._json(200, {"text": "ok"})
        elif self.path.endswith("/audio/speech"):
            payload = b"ID3\x04\x00\x00\x00\x00\x00\x00audio-bytes"
            self.send_response(200)
            self.send_header("Content-Type", "audio/mpeg")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        else:
            self._json(404, {"error": "unknown path"})

    def _json(self, status: int, payload: dict[str, Any]) -> None:
        data = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture(scope="module")
def fake_upstream() -> Generator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeModelHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1"
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()


def profile_payload(base_url: str, model: str = "demo-model", **overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "name": "Health test profile",
        "model": model,
        "model_type": "llm",
        "protocol": "openai.chat_completions",
        "connection": {
            "provider": "local-fake",
            "base_url": base_url,
            "api_key": "sk-health-secret",
            "auth_type": "bearer",
            "headers": {},
            "timeout_seconds": 60,
            "max_retries": 2,
        },
        "default_params": {"temperature": 0.2},
        "capabilities": {},
        "metadata": {},
        "enabled": True,
    }
    payload.update(overrides)
    return payload


@pytest.mark.parametrize(
    ("model_type", "protocol", "model"),
    [
        ("llm", "openai.chat_completions", "chat-ok"),
        ("llm", "openai.responses", "resp-ok"),
        ("embedding", "openai.embeddings", "emb-ok"),
        ("rerank", "jina.rerank", "rerank-ok"),
        ("asr", "openai.audio_transcriptions", "asr-ok"),
        ("tts", "openai.audio_speech", "tts-ok"),
    ],
)
def test_draft_probe_supports_all_protocols(
    client: TestClient, fake_upstream: str, model_type: str, protocol: str, model: str
) -> None:
    payload = profile_payload(
        fake_upstream,
        model=model,
        model_type=model_type,
        protocol=protocol,
        default_params={"voice": "nova"} if model_type == "tts" else {},
    )
    RECEIVED_REQUESTS.clear()
    response = client.post(f"{API}/health-checks", json={"config": payload, "mode": "model"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "healthy"
    assert body["error_code"] is None
    assert body["http_status"] == 200
    assert client.get(API).json()["total"] == 0
    if model_type == "tts":
        assert RECEIVED_REQUESTS[-1]["body"]["voice"] == "nova"
    if model_type == "asr":
        assert "multipart/form-data" in RECEIVED_REQUESTS[-1]["content_type"]
    else:
        assert RECEIVED_REQUESTS[-1]["authorization"] == "Bearer sk-health-secret"


def test_draft_probe_connectivity_and_overrides(client: TestClient, fake_upstream: str) -> None:
    RECEIVED_REQUESTS.clear()
    payload = profile_payload(fake_upstream, "override-model")
    response = client.post(
        f"{API}/health-checks",
        json={"config": payload, "mode": "connectivity", "timeout_seconds": 3},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"
    assert RECEIVED_REQUESTS == []

    model_check = client.post(
        f"{API}/health-checks",
        json={
            "config": payload,
            "mode": "model",
        },
    )
    assert model_check.status_code == 200
    assert model_check.json()["status"] == "healthy"

    closed_port_payload = profile_payload("http://127.0.0.1:9/v1")
    failed = client.post(
        f"{API}/health-checks",
        json={"config": closed_port_payload, "mode": "connectivity", "timeout_seconds": 2},
    )
    assert failed.status_code == 200
    assert failed.json()["status"] == "unhealthy"
    assert failed.json()["error_code"] == "CONNECTIVITY_FAILED"


def test_unsafe_target_rejected(client: TestClient) -> None:
    payload = profile_payload("http://169.254.169.254/v1")
    response = client.post(f"{API}/health-checks", json={"config": payload, "mode": "model"})
    assert response.status_code == 200
    assert response.json()["status"] == "unhealthy"
    assert response.json()["error_code"] == "UNSAFE_TARGET"


def test_saved_profile_health_lifecycle_and_state_machine(
    client: TestClient, fake_upstream: str
) -> None:
    profile = create_profile(
        client,
        model="good-model",
        connection={
            "provider": "local-fake",
            "base_url": fake_upstream,
            "api_key": "sk-health-secret",
            "auth_type": "bearer",
            "headers": {},
            "timeout_seconds": 60,
            "max_retries": 2,
        },
    )
    pid = profile["id"]
    listed = client.get(API).json()["items"]
    assert len(listed) == 1
    assert listed[0]["health"]["status"] == "unknown"
    assert listed[0]["health"]["monitor_enabled"] is True

    initial = client.get(f"{API}/{pid}/health")
    assert initial.status_code == 200
    etag = initial.headers["etag"]
    assert initial.json()["health_revision"] == 1
    assert initial.json()["stale"] is True

    first = client.post(f"{API}/{pid}/health-checks", json={"mode": "model"})
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "healthy"
    assert first.json()["trigger_type"] == "manual_profile"

    after = client.get(f"{API}/{pid}").json()
    listed = client.get(API).json()["items"][0]
    assert after["revision"] == profile["revision"]
    assert after["enabled"] is True
    assert listed["health"]["status"] == "healthy"
    assert listed["health"]["revision_outdated"] is False

    # Rate limit -> degraded without counting toward hard failure threshold.
    rate_limited = client.patch(
        f"{API}/{pid}",
        json={"model": "rate-limit-model"},
        headers={"If-Match": '"1"'},
    )
    assert rate_limited.status_code == 200
    assert client.get(API).json()["items"][0]["health"]["revision_outdated"] is True
    r = client.post(f"{API}/{pid}/health-checks", json={})
    assert r.json()["status"] == "degraded"
    summary = client.get(f"{API}/{pid}/health").json()
    assert summary["status"] == "degraded"
    assert summary["consecutive_failures"] == 0

    # Auth failure is a hard failure -> immediate unhealthy.
    client.patch(f"{API}/{pid}", json={"model": "auth-error-model"}, headers={"If-Match": '"2"'})
    r = client.post(f"{API}/{pid}/health-checks")
    assert r.json()["status"] == "unhealthy"
    assert r.json()["error_code"] == "AUTH_FAILED"
    assert "sk-health-secret" not in json.dumps(r.json())

    # Recovery requires 2 consecutive successes.
    client.patch(f"{API}/{pid}", json={"model": "good-model"}, headers={"If-Match": '"3"'})
    r1 = client.post(f"{API}/{pid}/health-checks")
    assert r1.json()["status"] == "degraded"
    assert client.get(f"{API}/{pid}/health").json()["status"] == "degraded"
    r2 = client.post(f"{API}/{pid}/health-checks")
    assert r2.json()["status"] == "healthy"
    assert client.get(f"{API}/{pid}/health").json()["status"] == "healthy"

    # Soft failure threshold = 2.
    client.patch(f"{API}/{pid}", json={"model": "fail-500-model"}, headers={"If-Match": '"4"'})
    s1 = client.post(f"{API}/{pid}/health-checks")
    s2 = client.post(f"{API}/{pid}/health-checks")
    assert s1.json()["status"] == "degraded"
    assert s2.json()["status"] == "unhealthy"

    # Connectivity check on saved profile only records history, does not change summary status.
    conn = client.post(f"{API}/{pid}/health-checks", json={"mode": "connectivity"})
    assert conn.json()["status"] == "healthy"
    assert client.get(f"{API}/{pid}/health").json()["status"] == "unhealthy"

    history = client.get(f"{API}/{pid}/health-checks", params={"page": 1, "page_size": 5}).json()
    assert history["total"] == 8
    assert len(history["items"]) == 5
    filtered = client.get(f"{API}/{pid}/health-checks", params={"status": "unhealthy"}).json()
    assert all(item["status"] == "unhealthy" for item in filtered["items"])

    overview = client.get(f"{API}/health-summary")
    assert overview.status_code == 200
    assert overview.json()["unhealthy"] == 1
    assert overview.json()["total"] == 1

    # Monitor policy update with independent ETag and forbidden override validation.
    conflict = client.patch(
        f"{API}/{pid}/health-monitor",
        json={"interval_seconds": 60},
        headers={"If-Match": '"999"'},
    )
    assert conflict.status_code == 412
    invalid = client.patch(
        f"{API}/{pid}/health-monitor",
        json={"params_override": {"model": "hijack"}},
        headers={"If-Match": etag},
    )
    assert invalid.status_code == 422

    updated = client.patch(
        f"{API}/{pid}/health-monitor",
        json={"monitor_enabled": False, "interval_seconds": 60, "timeout_seconds": 5},
        headers={"If-Match": etag},
    )
    assert updated.status_code == 200, updated.text
    assert updated.headers["etag"] == '"2"'
    assert updated.json()["monitor_enabled"] is False
    assert updated.json()["interval_seconds"] == 60

    # Deleting profile cascades health records.
    deleted = client.delete(f"{API}/{pid}", headers={"If-Match": '"5"'})
    assert deleted.status_code in (200, 204)
    with get_session_factory()() as session:
        remaining = session.execute(
            text("SELECT COUNT(*) FROM model_profile_health_checks WHERE profile_id = :pid"),
            {"pid": pid},
        ).scalar()
        assert remaining == 0


def test_scheduler_lease_and_metrics(client: TestClient, fake_upstream: str) -> None:
    profile = create_profile(
        client,
        model="scheduled-model",
        connection={
            "provider": "local-fake",
            "base_url": fake_upstream,
            "api_key": "sk-test",
            "auth_type": "bearer",
            "headers": {},
            "timeout_seconds": 60,
            "max_retries": 2,
        },
    )
    pid = profile["id"]
    with get_session_factory()() as session:
        session.execute(
            text("UPDATE model_profile_health SET next_check_at = :now WHERE profile_id = :pid"),
            {"now": datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=10), "pid": pid},
        )
        session.commit()

    scheduler = HealthScheduler()
    try:
        submitted = scheduler.run_due_once()
        assert submitted == 1
        deadline = datetime.now(UTC) + timedelta(seconds=10)
        while datetime.now(UTC) < deadline:
            summary = client.get(f"{API}/{pid}/health").json()
            if summary["status"] == "healthy":
                break
            threading.Event().wait(0.1)
        assert summary["status"] == "healthy"

        # Hold an active lease -> manual probe returns 409 and scheduler skips.
        future = datetime.now(UTC).replace(tzinfo=None) + timedelta(minutes=5)
        with get_session_factory()() as session:
            session.execute(
                text(
                    "UPDATE model_profile_health SET lease_owner = 'other', lease_until = :until "
                    "WHERE profile_id = :pid"
                ),
                {"until": future, "pid": pid},
            )
            session.commit()
        busy = client.post(f"{API}/{pid}/health-checks")
        assert busy.status_code == 409
        assert busy.json()["code"] == "HEALTH_CHECK_IN_PROGRESS"
        assert execute_profile_probe(pid, "scheduled", ProbeMode.MODEL, raise_if_busy=False) is None

        with get_session_factory()() as session:
            session.execute(
                text(
                    "UPDATE model_profile_health SET lease_owner = NULL, lease_until = NULL "
                    "WHERE profile_id = :pid"
                ),
                {"pid": pid},
            )
            old_time = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=30)
            session.execute(
                text(
                    "INSERT INTO model_profile_health_checks "
                    "(id, profile_id, trigger_type, mode, profile_revision, status, started_at, "
                    "finished_at, latency_ms) VALUES (:id, :pid, :trigger, 'model', 1, 'healthy', "
                    ":old, :old, 10)"
                ),
                {
                    "id": "old-check-id",
                    "pid": pid,
                    "trigger": "manual_profile",
                    "old": old_time,
                },
            )
            session.commit()
        from app.health.service import cleanup_old_history

        cleanup_old_history(days=14)
        with get_session_factory()() as session:
            assert (
                session.execute(
                    text(
                        "SELECT COUNT(*) FROM model_profile_health_checks WHERE id = 'old-check-id'"
                    )
                ).scalar()
                == 0
            )
        started = HealthScheduler()
        started.start()
        started.stop()
    finally:
        scheduler.stop()

    metrics = client.get("/model-compass/metrics")
    assert metrics.status_code == 200
    assert "modelcompass_profile_up{" in metrics.text
    assert "modelcompass_profile_health_status{" in metrics.text
    assert "modelcompass_profile_health_latency_seconds{" in metrics.text
    assert "sk-test" not in metrics.text
    assert client.get("/model-compass/healthz").json()["status"] == "ok"


def test_override_applies_temperature(client: TestClient, fake_upstream: str) -> None:
    pid = create_profile(
        client,
        model="temp-model",
        connection={
            "provider": "local-fake",
            "base_url": fake_upstream,
            "api_key": "sk-test",
            "auth_type": "bearer",
            "headers": {},
            "timeout_seconds": 60,
            "max_retries": 2,
        },
    )["id"]
    current = client.get(f"{API}/{pid}/health").json()
    RECEIVED_REQUESTS.clear()
    response = client.patch(
        f"{API}/{pid}/health-monitor",
        json={"params_override": {"temperature": 0, "max_tokens": 8}},
        headers={"If-Match": f'"{current["health_revision"]}"'},
    )
    assert response.status_code == 200
    assert client.post(f"{API}/{pid}/health-checks").status_code == 200
    sent = RECEIVED_REQUESTS[-1]["body"]
    assert sent["temperature"] == 0
    assert sent["max_tokens"] == 8
    assert sent["model"] == "temp-model"
