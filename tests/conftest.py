import pytest
from fastapi.testclient import TestClient

from ai_monitoring.app import create_app
from ai_monitoring.settings import Settings


@pytest.fixture
def app(tmp_path):
    return create_app(Settings(data_dir=tmp_path, start_worker=False, detector_config="", detector_model=""))


@pytest.fixture
def client(app):
    with TestClient(app) as client:
        yield client


@pytest.fixture
def admin(client):
    response = client.post("/api/auth/setup", json={"username": "test-admin", "password": "test-password-123"})
    assert response.status_code == 201, response.text
    client.headers["x-csrf-token"] = response.json()["csrf"]
    return client


def make_camera(client, camera_id="demo-01", kind="demo"):
    data = {"id": camera_id, "name": "Cổng chính", "source_kind": kind}
    if kind == "rtsp":
        data["main_url"] = "rtsp://admin:private-password@127.0.0.1:65500/stream?token=private-token"
    response = client.post("/api/cameras", json=data)
    assert response.status_code == 201, response.text
    return response.json()


def add_zone(client, camera_id="demo-01", kind="polygon"):
    camera = client.get("/api/cameras/" + camera_id).json()
    zone = {
        "id": "zone-1",
        "name": "Vùng thử",
        "kind": kind,
        "points": [[0, 0], [1, 0], [1, 1], [0, 1]],
        "direction": [[0.1, 0.5], [0.9, 0.5]] if kind == "lane" else [],
    }
    response = client.put(
        "/api/cameras/" + camera_id + "/zones", json={"expected_version": camera["version"], "zones": [zone]}
    )
    assert response.status_code == 200, response.text
    return zone
