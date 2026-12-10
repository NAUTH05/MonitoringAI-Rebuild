from conftest import add_zone, make_camera
from sqlalchemy import select
from test_api import module_body

from ai_monitoring.db import Camera, User
from ai_monitoring.services import event_query


def test_formatted_plate_search_and_original_are_preserved(admin, app):
    make_camera(admin)
    add_zone(admin)
    admin.put("/api/cameras/demo-01/modules/lpr", json=module_body(params={"consensus": 1}))
    app.state.runtime.tick()
    rows = admin.get("/api/events?is_test=true&plate=30a-123.45").json()
    assert rows["total"] == 1
    event_id = rows["items"][0]["id"]
    for value in ["30A99999", "30A88888"]:
        response = admin.patch("/api/events/" + event_id, json={"plate": value})
        assert response.json()["original_plate"] == "30A12345"
    assert admin.get("/api/events?is_test=true&plate=%25_").json()["total"] == 0


def test_export_snapshot_does_not_expand_after_new_grants(admin, app):
    for camera_id in ("demo-01", "demo-02"):
        make_camera(admin, camera_id)
        add_zone(admin, camera_id)
        admin.put("/api/cameras/" + camera_id + "/modules/intrusion", json=module_body())
    app.state.runtime.tick()
    with app.state.db.session() as session:
        user = session.scalar(select(User).where(User.role == "admin"))
        query = event_query(user, {"is_test": True, "_camera_scope": ["demo-01"]})
        assert {e.camera_id for e in session.scalars(query)} == {"demo-01"}


def test_observation_gap_does_not_extend_open_event(admin, app):
    make_camera(admin)
    add_zone(admin)
    admin.put("/api/cameras/demo-01/modules/intrusion", json=module_body())
    runtime = app.state.runtime
    runtime.tick()
    initial = admin.get("/api/events?is_test=true").json()["items"][0]
    with app.state.db.session() as session:
        camera = session.get(Camera, "demo-01")
        camera.enabled = False
        camera.version += 1
    runtime.next_at.clear()
    runtime.tick()
    ended = admin.get("/api/events/" + initial["id"]).json()
    assert ended["end"] == initial["details"]["observed_at"]


def test_mark_read_is_idempotent(admin, app):
    make_camera(admin)
    add_zone(admin)
    admin.put("/api/cameras/demo-01/modules/intrusion", json=module_body())
    app.state.runtime.tick()
    event_id = admin.get("/api/events?is_test=true").json()["items"][0]["id"]
    for _ in range(3):
        assert admin.post("/api/events/" + event_id + "/read").status_code == 200
    assert admin.get("/api/reports/summary?is_test=true").json()["unread"] == 0
