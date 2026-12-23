from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from tests.conftest import API, create_profile


def profile_payload(name: str = "Idempotent profile") -> dict:
    return {
        "name": name,
        "model": "example-chat",
        "model_type": "llm",
        "protocol": "openai.chat_completions",
        "connection": {
            "provider": "example",
            "base_url": "https://api.example.com/v1",
            "api_key": "sk-test",
        },
    }


def test_summary_and_full_detail(client: TestClient) -> None:
    profile = create_profile(client)
    summary = client.get(API).json()["items"][0]
    assert summary["id"] == profile["id"]
    assert summary["provider"] == "example"
    assert "connection" not in summary
    assert "default_params" not in summary
    detail = client.get(f"{API}/{profile['id']}")
    assert detail.json()["connection"]["api_key"] == "sk-test"


def test_idempotency(client: TestClient) -> None:
    headers = {"Idempotency-Key": "deploy:profile-001"}
    first = client.post(API, json=profile_payload(), headers=headers)
    assert first.status_code == 201
    assert first.headers["Location"] == f"{API}/{first.json()['id']}"
    assert first.headers["Idempotency-Replayed"] == "false"
    replay = client.post(API, json=profile_payload(), headers=headers)
    assert replay.json()["id"] == first.json()["id"]
    assert replay.headers["Idempotency-Replayed"] == "true"
    assert client.post(API, json=profile_payload("Different"), headers=headers).status_code == 409


def test_if_match_and_conditional_delete(client: TestClient) -> None:
    profile = create_profile(client)
    updated = client.patch(
        f"{API}/{profile['id']}", json={"name": "Updated"}, headers={"If-Match": '"1"'}
    )
    assert updated.status_code == 200 and updated.headers["ETag"] == '"2"'
    stale = client.patch(
        f"{API}/{profile['id']}", json={"name": "Stale"}, headers={"If-Match": '"1"'}
    )
    assert stale.status_code == 412
    assert client.delete(f"{API}/{profile['id']}", headers={"If-Match": '"1"'}).status_code == 412
    assert client.delete(f"{API}/{profile['id']}", headers={"If-Match": '"2"'}).status_code == 204


def test_runtime_conditional_get(client: TestClient) -> None:
    profile = create_profile(client)
    unchanged = client.get(
        f"{API}/{profile['id']}/runtime-config", headers={"If-None-Match": '"1"'}
    )
    assert unchanged.status_code == 304 and not unchanged.content
    assert unchanged.headers["ETag"] == '"1"'
    assert client.patch(f"{API}/{profile['id']}", json={"name": "Changed"}).status_code == 200
    changed = client.get(f"{API}/{profile['id']}/runtime-config", headers={"If-None-Match": '"1"'})
    assert changed.status_code == 200 and changed.headers["ETag"] == '"2"'


def test_invalid_etag_and_concurrent_revision(client: TestClient) -> None:
    profile = create_profile(client)
    assert (
        client.patch(
            f"{API}/{profile['id']}", json={"name": "Invalid"}, headers={"If-Match": "bad value"}
        ).status_code
        == 400
    )

    def update(index: int) -> int:
        return client.patch(
            f"{API}/{profile['id']}",
            json={"name": f"Concurrent {index}"},
            headers={"If-Match": '"1"'},
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        statuses = list(executor.map(update, range(2)))
    assert sorted(statuses) == [200, 412]
