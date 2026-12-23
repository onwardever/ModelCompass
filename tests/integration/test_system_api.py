from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.core.database import get_db


def test_health_check(client: TestClient) -> None:
    response = client.get("/model-compass/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "up"}


def test_health_check_database_unavailable(client: TestClient) -> None:
    from app.main import app

    class BrokenSession:
        def execute(self, _statement: object) -> None:
            raise OperationalError("SELECT 1", {}, Exception("down"))

    def broken_db() -> BrokenSession:
        return BrokenSession()

    app.dependency_overrides[get_db] = broken_db
    try:
        response = client.get("/model-compass/healthz")
        assert response.status_code == 503
        assert response.json() == {"status": "degraded", "database": "down"}
    finally:
        app.dependency_overrides.clear()
