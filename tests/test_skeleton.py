from fastapi.testclient import TestClient

from app.web.skeleton import app


def test_health_only_skeleton():
    with TestClient(app) as client:
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json()["mode"] == "skeleton"
        assert client.get("/console").status_code == 404
