from fastapi.testclient import TestClient

from app.main import app


def test_safe_initial_status():
    with TestClient(app) as client:
        response = client.get("/api/v1/status")
        assert response.status_code == 200
        assert response.json() == {
            "status": "ok",
            "network": "testnet",
            "trading_enabled": False,
        }
