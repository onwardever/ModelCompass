from fastapi.testclient import TestClient

from app.core.database import get_engine
from tests.conftest import API, create_profile


def test_runtime_config_and_disabled_profile(client: TestClient) -> None:
    profile = create_profile(client)
    response = client.get(f"{API}/{profile['id']}/runtime-config")
    assert response.status_code == 200
    config = response.json()
    assert config["id"] == profile["id"]
    assert config["connection"]["api_key"] == "sk-test"
    assert "enabled" not in config

    assert client.patch(f"{API}/{profile['id']}", json={"enabled": False}).status_code == 200
    assert client.get(f"{API}/{profile['id']}/runtime-config").status_code == 404
    assert client.get(f"{API}/{profile['id']}").status_code == 200
    assert client.get(API, params={"enabled": True}).json()["total"] == 0


def test_config_updates_revision_and_survives_engine_recreation(client: TestClient) -> None:
    profile = create_profile(client)
    assert (
        client.patch(
            f"{API}/{profile['id']}", json={"default_params": {"temperature": 0.8}}
        ).status_code
        == 200
    )

    get_engine().dispose()
    from app.main import app

    with TestClient(app) as fresh_client:
        response = fresh_client.get(f"{API}/{profile['id']}/runtime-config")
        assert response.status_code == 200
        config = response.json()
        assert config["revision"] == 2
        assert config["default_params"] == {"temperature": 0.8}
