import pytest
from fastapi.testclient import TestClient

from backend.app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        yield test_client


def test_health_and_seeded_status(client):
    assert client.get("/health").json()["status"] == "ok"
    status = client.get("/api/battery/status").json()
    assert status["reading"]["simulated"] is True
    assert status["decision"]["status"] in {"NORMAL", "ATTENTION REQUIRED", "ANOMALY DETECTED"}


def test_normal_and_abnormal_sensor_readings(client):
    normal = {"voltage": 360, "current": 12, "temperature": 28, "soc": 70, "soh": 96, "simulated": True}
    result = client.post("/api/sensors/readings", json=normal)
    assert result.status_code == 200
    assert result.json()["decision"]["status"] == "NORMAL"

    abnormal = {**normal, "temperature": 72}
    result = client.post("/api/sensors/readings", json=abnormal)
    assert result.json()["decision"]["status"] == "ANOMALY DETECTED"


def test_prediction_api_discloses_demo_training_data(client):
    reading = {"voltage": 360, "current": 12, "temperature": 28, "soc": 70, "soh": 96}
    result = client.post("/api/predict/soh", json=reading)
    assert result.status_code == 200
    assert result.json()["validated_for_real_batteries"] is False
    assert 0 <= result.json()["soh_estimate"] <= 100


def test_rag_unknown_and_reports(client):
    unknown = client.post("/api/rag/query", json={"question": "What is the maintenance interval?"})
    assert unknown.status_code == 200
    assert unknown.json()["grounded"] is False
    report = client.post("/api/reports/generate", json={"title": "Demo report"})
    assert report.status_code == 200
    assert report.json()["notification_delivery"] == "not_requested"


def test_text_upload_and_grounded_rag_answer(client):
    response = client.post(
        "/api/documents/upload",
        files={"file": ("battery-manual.txt", b"Inspect the cooling inlet monthly. Keep the battery enclosure dry.", "text/plain")},
    )
    assert response.status_code == 200
    result = client.post("/api/rag/query", json={"question": "How often should I inspect the cooling inlet?"})
    assert result.status_code == 200
    assert result.json()["grounded"] is True
    assert result.json()["sources"][0]["filename"] == "battery-manual.txt"
    assert result.json()["sources"][0]["page"] == 1


def test_registration_and_login(client):
    email = "operator@neurovolt.local"
    registration = client.post(
        "/api/auth/register",
        json={"email": email, "password": "secure-demo-password"},
    )
    assert registration.status_code in {200, 409}
    login = client.post(
        "/api/auth/login",
        json={"email": email, "password": "secure-demo-password"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    authenticated = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert authenticated.status_code == 200


def test_api_rate_limit(client):
    results = [client.get("/api/documents") for _ in range(125)]
    limited = next((response for response in results if response.status_code == 429), None)
    assert limited is not None
    assert limited.headers["retry-after"] == "60"
