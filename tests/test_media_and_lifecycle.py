import time

import cv2
import numpy as np
import pytest
from conftest import add_zone, make_camera
from test_api import module_body

from ai_monitoring.core.types import Track
from ai_monitoring.db import Event, EvidenceClip, ModuleConfig
from ai_monitoring.video import Frame, Source, demo_frame


@pytest.fixture
def video_file(tmp_path):
    path = tmp_path / "recorded.avi"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10, (160, 96))
    assert writer.isOpened()
    for i in range(10):
        writer.write(np.full((96, 160, 3), i * 20, dtype=np.uint8))
    writer.release()
    return path


def wait_until(predicate, timeout=3):
    deadline = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < deadline, "Video source did not reach expected state"
        time.sleep(0.01)


def test_camera_disable_delete_keeps_evidence_and_rejects_old_writes(admin, app):
    make_camera(admin)
    add_zone(admin)
    admin.put("/api/cameras/demo-01/modules/intrusion", json=module_body())
    app.state.runtime.tick()
    event = admin.get("/api/events?is_test=true").json()["items"][0]
    camera = admin.get("/api/cameras/demo-01").json()
    url = "/api/cameras/demo-01/enabled"
    assert admin.patch(url, json={"enabled": False, "expected_version": 1}).status_code == 409
    disabled = admin.patch(url, json={"enabled": False, "expected_version": camera["version"]}).json()
    assert not disabled["enabled"] and disabled["runtime"]["source"] == "disabled"
    assert admin.get("/api/cameras/demo-01/snapshot").status_code == 409
    assert admin.post("/api/cameras/demo-01/probe").status_code == 409
    assert admin.get("/api/events/" + event["id"]).json()["end"] is not None
    repeated = admin.patch(url, json={"enabled": False, "expected_version": disabled["version"]}).json()
    assert repeated["version"] == disabled["version"]
    assert admin.delete("/api/cameras/demo-01?expected_version=1").status_code == 409
    assert admin.delete("/api/cameras/demo-01?expected_version=" + str(disabled["version"])).status_code == 200
    assert admin.get("/api/cameras/demo-01").status_code == 404
    assert admin.get(event["image_url"]).status_code == 200
    assert admin.get("/api/events?is_test=true").json()["total"] == 1
    exported = admin.post("/api/reports/exports", json={"is_test": True}).json()
    app.state.runtime.run_export()
    assert event["id"] in admin.get("/api/reports/exports/" + exported["id"] + "/download").text
    assert (
        admin.post("/api/cameras", json={"id": "demo-01", "name": "Reused", "source_kind": "demo"}).status_code == 409
    )
    with app.state.db.session() as db:
        assert db.get(ModuleConfig, ("demo-01", "intrusion")) is None


def test_import_upload_file_camera_and_controls(admin, app, video_file):
    response = admin.post("/api/video-files/import", json={"path": str(video_file)})
    assert response.status_code == 201, response.text
    asset = response.json()
    assert asset["duration"] == pytest.approx(1) and "path" not in asset
    response = admin.post(
        "/api/cameras",
        json={"id": "file-01", "name": "Video thử", "source_kind": "file", "video_id": asset["id"], "file_loop": True},
    )
    assert response.status_code == 201, response.text
    camera = response.json()
    assert camera["file_loop"] and str(video_file) not in response.text
    wait_until(lambda: admin.get("/api/cameras/file-01/snapshot").status_code == 200)
    assert admin.post("/api/cameras/file-01/playback", json={"action": "pause"}).json()["state"] == "paused"
    for data in ({"action": "seek"}, {"action": "seek", "position": 1}, {"action": "seek", "position": -1}):
        assert admin.post("/api/cameras/file-01/playback", json=data).status_code == 422
    assert admin.post("/api/cameras/file-01/playback", json={"action": "seek", "position": 0.6}).status_code == 200
    hub = app.state.runtime.hub
    wait_until(lambda: hub.playback("file-01")["position"] == pytest.approx(0.6))
    assert hub.playback("file-01")["state"] == "paused"
    assert hub.sources["file-01:analysis"].frame.image.mean() == pytest.approx(120, abs=2)
    assert admin.post("/api/cameras/file-01/playback", json={"action": "resume"}).json()["state"] == "playing"
    assert admin.post("/api/cameras/file-01/playback", json={"action": "restart"}).status_code == 200
    add_zone(admin, "file-01")
    assert admin.put("/api/cameras/file-01/modules/intrusion", json=module_body(test_mode=False)).status_code == 200
    app.state.runtime.tick()
    assert app.state.runtime.status["file-01"]["modules"]["intrusion"]["state"] == "error"
    uploaded = admin.post(
        "/api/video-files/upload?name=clip.avi",
        content=video_file.read_bytes(),
        headers={"content-type": "application/octet-stream"},
    )
    assert uploaded.status_code == 201 and uploaded.json()["uploaded"]
    assert len(admin.get("/api/video-files").json()) == 2
    disabled = admin.patch(
        "/api/cameras/file-01/enabled", json={"enabled": False, "expected_version": camera["version"] + 1}
    )
    assert disabled.status_code == 200
    assert "file-01:analysis" not in app.state.runtime.hub.sources
    assert admin.post("/api/cameras/file-01/playback", json={"action": "restart"}).status_code == 409


def test_video_source_uses_clock_pauses_ends_and_restarts(video_file):
    source = Source(str(video_file), "file")
    try:
        wait_until(lambda: source.frame is not None)
        source.paused = True
        time.sleep(0.15)  # Allow an already scheduled read to finish.
        sequence = source.frame.sequence
        time.sleep(0.15)
        assert source.frame.sequence == sequence
        source.paused = False
        wait_until(lambda: source.ended)
        assert source.frame.sequence == 10 and source.frame.position == pytest.approx(0.9)
        source.restart.set()
        wait_until(lambda: source.generation == 1 and source.frame is not None)
        assert not source.ended and source.frame.position < 0.5
        source.loop = True
        wait_until(lambda: source.generation >= 2)
    finally:
        source.stop.set()
        source.thread.join(timeout=3)
        assert not source.thread.is_alive()


def test_invalid_video_input_is_rejected_and_upload_cleaned(admin, app):
    for path in ["relative.mp4", "https://example.com/clip.mp4", "\\\\server\\share\\clip.mp4"]:
        assert admin.post("/api/video-files/import", json={"path": path}).status_code == 422
    assert admin.post("/api/video-files/upload?name=bad.mp4", content=b"not a video").status_code == 422
    assert not list((app.state.settings.data_dir / "videos").iterdir())


def test_file_frames_pass_through_rules_and_preserve_video_position(admin, app, video_file):
    asset = admin.post("/api/video-files/import", json={"path": str(video_file)}).json()
    admin.post(
        "/api/cameras",
        json={"id": "file-01", "name": "Recorded", "source_kind": "file", "video_id": asset["id"], "file_loop": True},
    )
    add_zone(admin, "file-01")
    admin.put("/api/cameras/file-01/modules/intrusion", json=module_body(test_mode=False))

    # Stub detector tests frame routing and rule lifecycle; this does not measure AI accuracy.
    class Detector:
        def detect(self, image):
            assert image.shape == (96, 160, 3)
            return [Track("", "person", (0.2, 0.2, 0.5, 0.8))]

    runtime = app.state.runtime
    runtime.detector, runtime.models_attempted = Detector(), True
    wait_until(lambda: admin.get("/api/cameras/file-01/snapshot").status_code == 200)
    runtime.status["file-01"] = {"source": "connecting", "error": "Waiting for source"}
    runtime.tick()
    events = admin.get("/api/events?is_test=false").json()
    assert events["total"] == 1
    # A skipped inference interval must keep the last known source status visible.
    runtime.next_at["file-01"] = time.monotonic() + 10
    runtime.tick()
    status = admin.get("/api/system").json()["cameras"]["file-01"]
    assert status["source"] == "online" and not status["error"]
    runtime.next_at["file-01"] = 0
    details = events["items"][0]["details"]
    assert details["source"] == "file" and details["video_position"] >= 0
    assert admin.get("/api/events").json()["total"] == 1
    assert admin.get("/api/telegram/deliveries").json() == []
    source = runtime.hub.sources["file-01:analysis"]
    wait_until(lambda: source.frame is not None and source.frame.generation > 0)
    runtime.tick()
    assert admin.get("/api/events/" + events["items"][0]["id"]).json()["end"] is not None
    assert admin.get("/api/events?is_test=false").json()["total"] == 2
    admin.post("/api/cameras/file-01/playback", json={"action": "pause"})
    assert all(e["end"] is not None for e in admin.get("/api/events?is_test=false").json()["items"])


@pytest.mark.parametrize("interval", [0.5, 1.0])
def test_real_h264_clip_generation_and_authenticated_range_download(admin, app, interval):
    make_camera(admin)
    now = time.time()
    with app.state.db.session() as db:
        event = Event(
            dedup_key="clip-test",
            camera_id="demo-01",
            camera_name="Demo",
            module="intrusion",
            event_type="intrusion",
            start=now,
            is_test=True,
            config_version=1,
        )
        db.add(event)
        db.flush()
        event_id = event.id
    recorder = app.state.runtime.clips
    for i in range(int(3 / interval) + 1):
        recorder.observe("demo-01", demo_frame(now - 3 + i * interval)[0])
    recorder.request(event_id, "demo-01", now)
    for i in range(1, int(5 / interval) + 1):
        recorder.observe("demo-01", demo_frame(now + i * interval)[0])
    recorder.flush(now + 6)

    def ready():
        with app.state.db.session() as db:
            return db.get(Event, event_id).clip_status == "ready"

    wait_until(ready, timeout=10)
    detail = admin.get("/api/events/" + event_id).json()
    assert detail["clip"]["partial"] is (interval == 1)
    assert detail["clip"]["seconds"] == 8.5  # Sparse AI samples retain elapsed time.
    response = admin.get(detail["video_url"], headers={"Range": "bytes=0-99"})
    assert response.status_code == 206 and response.content[4:8] == b"ftyp"
    with app.state.db.session() as db:
        clip = db.get(EvidenceClip, event_id)
        path = app.state.settings.data_dir / "evidence" / clip.path
        cap = cv2.VideoCapture(str(path))
        assert cap.read()[0]
        assert cap.get(cv2.CAP_PROP_FPS) == 2
        cap.release()
        clip.path = "../secret.key"
    assert admin.get(detail["video_url"]).status_code == 410


def test_source_clip_encodes_distinct_samples_and_excludes_seek_frames(app):
    recorder = app.state.runtime.clips
    with app.state.db.session() as db:
        event = Event(
            dedup_key="clip-source",
            camera_id="a",
            camera_name="File",
            module="intrusion",
            event_type="intrusion",
            start=10,
            config_version=1,
        )
        db.add(event)
        db.flush()
        event_id = event.id
    for i in range(65):
        frame = Frame(np.full((72, 128, 3), 3 * i, dtype=np.uint8), 7 + i / 8, i, source_id="first")
        recorder.observe("a", frame)
        if i == 24:
            recorder.request(event_id, "a", 10, frame)
    recorder.observe("a", Frame(np.zeros((72, 128, 3), dtype=np.uint8), 14, 100, generation=1, source_id="first"))
    recorder.flush(16)
    wait_until(lambda: recorder.jobs == 0, timeout=10)
    with app.state.db.session() as db:
        saved = db.get(Event, event_id)
        assert saved.clip_status == "ready" and saved.details["clip_unique_samples"] == 65
        assert saved.details["clip_started_at"] == 7 and saved.details["clip_observed_until"] == 15
        cap = cv2.VideoCapture(str(recorder.directory / db.get(EvidenceClip, event_id).path))
        try:
            assert cap.get(cv2.CAP_PROP_FPS) == 8
            colors = []
            while (read := cap.read())[0]:
                colors.append(read[1].mean())
            assert len(colors) == 65 and colors[-1] - colors[0] > 175
        finally:
            cap.release()


def test_alert_burst_shares_one_real_clip_per_camera(admin, app):
    make_camera(admin)
    recorder, now, ids = app.state.runtime.clips, time.time(), []
    for camera in ("a", "b"):
        for i in range(7):
            recorder.observe(camera, demo_frame(now - 3 + i * 0.5)[0])
        with app.state.db.session() as db:
            for i in range(20):
                event = Event(
                    dedup_key=f"{camera}-{i}",
                    camera_id=camera,
                    camera_name=camera,
                    module="intrusion",
                    event_type="intrusion",
                    start=now,
                    config_version=1,
                )
                db.add(event)
                db.flush()
                ids.append(event.id)
        for event_id in ids[-20:]:
            recorder.request(event_id, camera, now)
        for i in range(1, 11):
            recorder.observe(camera, demo_frame(now + i * 0.5)[0])
    recorder.flush(now + 6)

    def all_ready():
        with app.state.db.session() as db:
            return all(db.get(Event, event_id).clip_status == "ready" for event_id in ids)

    wait_until(all_ready, timeout=15)
    with app.state.db.session() as db:
        clips = [db.get(EvidenceClip, event_id) for event_id in ids]
        assert len({c.path for c in clips}) == 2
        assert all(not c.partial and c.seconds == 8.5 for c in clips)
        assert all(db.get(Event, event_id).details["clip_shared_events"] == 20 for event_id in ids)
