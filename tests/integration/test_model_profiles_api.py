import pytest
from fastapi.testclient import TestClient

from tests.conftest import API, create_profile

SIX_MODEL_TYPES = [
    ("llm", "openai.responses", "/responses", "example-llm"),
    ("multimodal_llm", "openai.chat_completions", "/chat/completions", "example-vl"),
    ("embedding", "openai.embeddings", "/embeddings", "example-embedding"),
    ("rerank", "jina.rerank", "/rerank", "example-rerank"),
    ("asr", "openai.audio_transcriptions", "/audio/transcriptions", "example-asr"),
    ("tts", "openai.audio_speech", "/audio/speech", "example-tts"),
]


@pytest.mark.integration
@pytest.mark.parametrize(("model_type", "protocol", "endpoint", "model"), SIX_MODEL_TYPES)
def test_create_all_profile_types(
    client: TestClient, model_type: str, protocol: str, endpoint: str, model: str
) -> None:
    profile = create_profile(client, model_type=model_type, protocol=protocol, model=model)
    assert profile["endpoint"] == endpoint
    assert profile["model_type"] == model_type
    assert profile["protocol"] == protocol
    assert profile["connection"]["provider"] == "example"
    assert profile["revision"] == 1


def test_profile_crud_filters_and_revision(client: TestClient) -> None:
    first = create_profile(client, name="Alpha")
    second = create_profile(
        client,
        name="Beta",
        model="example-embedding",
        model_type="embedding",
        protocol="openai.embeddings",
        enabled=False,
        connection={
            "provider": "other",
            "base_url": "https://other.example.com/v1",
            "api_key": "sk-other",
        },
    )
    assert client.get(API, params={"keyword": "other"}).json()["total"] == 1
    assert client.get(API, params={"enabled": False}).json()["total"] == 1
    assert client.get(API, params={"model_type": "embedding"}).json()["total"] == 1
    assert client.get(API, params={"protocol": "openai.chat_completions"}).json()["total"] == 1

    response = client.patch(
        f"{API}/{first['id']}",
        json={
            "protocol": "openai.responses",
            "connection": {"base_url": "https://new.example.com/v1", "api_key": "sk-new"},
        },
    )
    assert response.status_code == 200
    updated = response.json()
    assert updated["id"] == first["id"]
    assert updated["endpoint"] == "/responses"
    assert updated["connection"]["base_url"] == "https://new.example.com/v1"
    assert updated["connection"]["timeout_seconds"] == 60
    assert updated["revision"] == 2
    assert client.patch(f"{API}/{first['id']}", json={"enabled": False}).json()["revision"] == 3
    assert client.get(f"{API}/{first['id']}").status_code == 200
    assert client.delete(f"{API}/{first['id']}").status_code == 204
    assert client.get(f"{API}/{first['id']}").status_code == 404
    assert second["revision"] == 1


def test_pagination_and_same_model_can_have_multiple_profiles(client: TestClient) -> None:
    for index in range(3):
        create_profile(client, name=f"Profile {index}")
    response = client.get(API, params={"page": 2, "page_size": 2})
    assert response.json()["total"] == 3
    assert len(response.json()["items"]) == 1


def test_profile_validation(client: TestClient) -> None:
    profile = create_profile(client)
    assert client.patch(f"{API}/{profile['id']}", json={}).status_code == 422
    assert client.patch(f"{API}/{profile['id']}", json={"connection": {}}).status_code == 422
    response = client.post(
        API,
        json={
            "name": "Invalid",
            "model": "invalid",
            "model_type": "embedding",
            "protocol": "openai.responses",
            "connection": {"provider": "example", "base_url": "https://example.com/v1"},
        },
    )
    assert response.status_code == 422
    response = client.patch(
        f"{API}/{profile['id']}",
        json={"connection": {"auth_type": "bearer", "api_key": ""}},
    )
    assert response.status_code == 422


def test_none_auth_allows_empty_key(client: TestClient) -> None:
    profile = create_profile(
        client,
        connection={
            "provider": "local",
            "base_url": "http://host.docker.internal:11434/v1",
            "auth_type": "none",
            "api_key": "",
        },
    )
    assert profile["connection"]["auth_type"] == "none"
    assert profile["connection"]["api_key"] == ""
