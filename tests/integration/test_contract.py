from pathlib import Path

import yaml
from fastapi.testclient import TestClient

from tests.conftest import create_profile

ROOT = Path(__file__).resolve().parents[2]


def test_openapi_contract_matches_design(client: TestClient) -> None:
    runtime = client.get("/model-compass/openapi.json").json()
    design = yaml.safe_load((ROOT / "docs" / "openapi.yaml").read_text(encoding="utf-8"))
    assert runtime["info"]["title"] == design["info"]["title"]
    assert set(runtime["paths"]) == set(design["paths"])


def test_namespaced_docs_and_health(client: TestClient) -> None:
    assert client.get("/model-compass/docs").status_code == 200
    assert client.get("/model-compass/healthz").json()["status"] == "ok"
    assert client.get("/").status_code == 200


def test_legacy_api_is_deprecated_but_compatible(client: TestClient) -> None:
    profile = create_profile(client)
    response = client.get("/api/v1/model-cards")
    assert response.status_code == 200
    assert response.headers["Deprecation"] == "true"
    assert "successor-version" in response.headers["Link"]

    config = client.get(f"/api/v1/model-cards/{profile['id']}/config")
    assert config.status_code == 200
    assert config.headers["Deprecation"] == "true"
    assert config.json()["id"] == profile["id"]


def test_timestamps_are_utc(client: TestClient) -> None:
    profile = create_profile(client)
    assert profile["created_at"].endswith("Z")
    assert profile["updated_at"].endswith("Z")
