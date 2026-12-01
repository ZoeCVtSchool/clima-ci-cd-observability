import pytest
from fastapi.testclient import TestClient

from app import main
from app import users


@pytest.fixture
def client(tmp_path, monkeypatch):
    database_path = tmp_path / "weather.db"
    monkeypatch.setattr(main, "DATABASE_PATH", database_path)
    monkeypatch.setattr(users, "DATABASE_PATH", database_path)
    with TestClient(main.app) as test_client:
        yield test_client


def test_health_endpoint(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_weather_endpoint_reads_from_sqlite(client):
    response = client.get("/api/weather/queretaro")

    assert response.status_code == 200
    assert response.json() == {
        "city": "Querétaro",
        "temperature_c": 25,
        "condition": "Soleado",
        "humidity_pct": 45,
    }


def test_unknown_city_returns_not_found(client):
    response = client.get("/api/weather/unknown")

    assert response.status_code == 404
    assert response.json()["detail"] == "Ciudad no encontrada"


def test_simulated_error_endpoint_is_observable(client):
    response = client.get("/api/error")

    assert response.status_code == 500
