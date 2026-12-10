from conftest import add_zone, make_camera
from fastapi.testclient import TestClient

from ai_monitoring.db import Camera


def module_body(**patch):
    return {
        "enabled": True,
        "test_mode": True,
        "zone_ids": ["zone-1"],
        "params": {"duration": 0},
        "expected_version": 1,
        **patch,
    }


def test_first_setup_and_no_default_account(client):
    assert client.get("/api/auth/status").json() == {"setup_required": True}
    assert client.get("/api/cameras").status_code == 401
    assert client.post("/api/auth/login", json={"username": "admin", "password": "admin"}).status_code == 401


def test_setup_once_csrf_and_cross_origin(admin):
    assert admin.post("/api/auth/setup", json={"username": "another", "password": "password-123"}).status_code == 409
    token = admin.headers.pop("x-csrf-token")
    assert admin.post("/api/cameras", json={"id": "demo-01", "name": "Demo", "source_kind": "demo"}).status_code == 403
    admin.headers["x-csrf-token"] = token
    assert (
        admin.post(
            "/api/cameras", headers={"Origin": "https://untrusted.invalid"}, json={"id": "demo-01", "name": "Demo"}
        ).status_code
        == 403
    )


def test_secrets_encrypted_and_never_returned(admin, app):
    camera = make_camera(admin, kind="rtsp")
    assert "private-password" not in str(camera) and "private-token" not in str(camera)
    with app.state.db.session() as db:
        stored = db.get(Camera, camera["id"])
        assert "private-password" not in stored.main_secret
        assert "private-password" in app.state.vault.decrypt(stored.main_secret)
    bad = admin.post("/api/cameras", json={"id": "bad", "name": "Bad", "main_url": "bad://private-password"})
    assert bad.status_code == 422 and "private-password" not in bad.text


def test_all_cameras_are_returned_not_truncated(admin):
    for i in range(19):
        make_camera(admin, "demo-" + str(i))
    assert len(admin.get("/api/cameras").json()) == 19


def test_module_requires_zone_and_demo_cannot_produce_real_events(admin):
    make_camera(admin)
    assert admin.put("/api/cameras/demo-01/modules/intrusion", json=module_body()).status_code == 422
    add_zone(admin)
    assert admin.put("/api/cameras/demo-01/modules/intrusion", json=module_body(test_mode=False)).status_code == 422


def test_saved_is_not_applied_and_versions_conflict(admin, app):
    make_camera(admin)
    add_zone(admin)
    response = admin.put("/api/cameras/demo-01/modules/intrusion", json=module_body())
    assert response.status_code == 200
    assert response.json()["version"] == 2
    assert response.json()["runtime"] is None
    assert admin.put("/api/cameras/demo-01/modules/intrusion", json=module_body()).status_code == 409
    app.state.runtime.tick()
    current = admin.get("/api/cameras/demo-01/modules").json()
    intrusion = next(c for c in current if c["module"] == "intrusion")
    assert intrusion["runtime"]["applied_version"] == 2


def test_cannot_delete_used_zone(admin):
    make_camera(admin)
    add_zone(admin)
    admin.put("/api/cameras/demo-01/modules/intrusion", json=module_body())
    camera = admin.get("/api/cameras/demo-01").json()
    assert (
        admin.put("/api/cameras/demo-01/zones", json={"expected_version": camera["version"], "zones": []}).status_code
        == 409
    )


def test_missing_detector_has_no_fake_ack(admin, app):
    make_camera(admin, kind="rtsp")
    add_zone(admin)
    admin.put("/api/cameras/demo-01/modules/intrusion", json=module_body())
    app.state.runtime.tick()
    state = app.state.runtime.status["demo-01"]["modules"]["intrusion"]
    assert state["state"] == "error" and state["applied_version"] == 0


def test_demo_event_isolation_review_and_durable_unread(admin, app):
    make_camera(admin)
    add_zone(admin)
    admin.put("/api/cameras/demo-01/modules/intrusion", json=module_body())
    app.state.runtime.tick()
    assert admin.get("/api/events").json()["total"] == 0
    data = admin.get("/api/events?is_test=true").json()
    assert data["total"] == 1
    event = data["items"][0]
    assert event["is_test"] and event["image_url"]
    assert admin.get(event["image_url"]).headers["content-type"] == "image/jpeg"
    assert admin.get("/api/reports/summary?is_test=true").json()["unread"] == 1
    admin.post("/api/events/" + event["id"] + "/read")
    assert admin.get("/api/reports/summary?is_test=true").json()["unread"] == 0
    reviewed = admin.patch(
        "/api/events/" + event["id"], json={"review": "false_positive", "plate": "30A-123.45", "note": "Kiểm tra"}
    )
    assert reviewed.json()["plate"] == "30A12345"
    assert admin.get("/api/reports/summary?is_test=true").json()["false_positive_rate"] == 1


def test_empty_selected_scope_grants_nothing(admin, app):
    make_camera(admin)
    admin.post(
        "/api/users",
        json={
            "username": "limited",
            "password": "password-123",
            "role": "viewer",
            "scope": "selected",
            "camera_ids": [],
        },
    )
    with TestClient(app) as limited:
        login = limited.post("/api/auth/login", json={"username": "limited", "password": "password-123"}).json()
        limited.headers["x-csrf-token"] = login["csrf"]
        assert limited.get("/api/cameras").json() == []
        assert limited.get("/api/cameras/demo-01/snapshot").status_code == 403
        assert limited.get("/api/events").json()["total"] == 0
        assert limited.post("/api/reports/exports", json={}).status_code == 403


def test_export_job_and_csv_formula_safety(admin, app):
    make_camera(admin)
    add_zone(admin)
    admin.put("/api/cameras/demo-01/modules/intrusion", json=module_body())
    app.state.runtime.tick()
    event_id = admin.get("/api/events?is_test=true").json()["items"][0]["id"]
    admin.patch("/api/events/" + event_id, json={"note": "=HYPERLINK(1)"})
    job = admin.post("/api/reports/exports", json={"is_test": True})
    assert job.status_code == 202
    app.state.runtime.run_export()
    response = admin.get("/api/reports/exports/" + job.json()["id"] + "/download")
    assert response.status_code == 200 and "'=HYPERLINK" in response.text


def test_reconnect_persists_configuration_and_no_auto_production_seed(admin, app):
    make_camera(admin)
    app.state.runtime.tick()
    assert admin.get("/api/events").json()["total"] == 0
    token = admin.post("/api/auth/logout").status_code
    assert token == 200 and admin.get("/api/cameras").status_code == 401
    login = admin.post("/api/auth/login", json={"username": "test-admin", "password": "test-password-123"})
    assert login.status_code == 200
    assert admin.get("/api/cameras").json()[0]["id"] == "demo-01"
