import json
import struct
import threading
import time

import pytest
from conftest import add_zone, make_camera
from starlette.websockets import WebSocketDisconnect
from test_api import module_body
from test_media_and_lifecycle import video_file as preview_video_fixture

from ai_monitoring.db import LoginSession, User
from ai_monitoring.preview import PreviewCache
from ai_monitoring.video import demo_frame

video_file = preview_video_fixture


def unpack(packet):
    size = struct.unpack("!I", packet[:4])[0]
    return json.loads(packet[4 : 4 + size]), packet[4 + size :]


def file_camera(admin, video_file):
    asset = admin.post("/api/video-files/import", json={"path": str(video_file)}).json()
    response = admin.post(
        "/api/cameras",
        json={
            "id": "preview-file",
            "name": "Preview",
            "source_kind": "file",
            "video_id": asset["id"],
            "file_loop": True,
        },
    )
    assert response.status_code == 201
    return response.json()


def test_preview_cache_encodes_once_for_same_frame_and_invalidates_identity(monkeypatch):
    calls = []
    monkeypatch.setattr("ai_monitoring.preview.jpeg", lambda *args: calls.append(args) or b"jpeg")
    cache = PreviewCache()
    frame = demo_frame(time.time())[0]
    cache.encode(frame, 640)
    cache.encode(frame, 640)
    assert len(calls) == 1
    frame.generation += 1
    cache.encode(frame, 640)
    assert len(calls) == 2
    frame.source_id = "reopened"
    cache.encode(frame, 640)
    assert len(calls) == 3


def test_snapshots_and_stream_do_not_wait_for_inference_lock(admin, app):
    make_camera(admin)
    entered, release = threading.Event(), threading.Event()

    def inference():
        with app.state.runtime.lock:
            entered.set()
            release.wait(3)

    thread = threading.Thread(target=inference)
    thread.start()
    assert entered.wait(1)
    try:
        start = time.monotonic()
        assert admin.get("/api/cameras/demo-01/snapshot").status_code == 200
        with admin.websocket_connect("/api/cameras/demo-01/stream") as ws:
            ws.send_json({})
            metadata, image = unpack(ws.receive_bytes())
            assert image[:2] == b"\xff\xd8" and metadata["sequence"] > 0
        assert time.monotonic() - start < 2
    finally:
        release.set()
        thread.join()


def test_two_clients_share_decoder_pause_resume_restart_and_cleanup(admin, app, video_file):
    file_camera(admin, video_file)
    with admin.websocket_connect("/api/cameras/preview-file/stream") as first:
        with admin.websocket_connect("/api/cameras/preview-file/stream") as second:

            def next_frame(ws):
                for _ in range(30):
                    ws.send_json({})
                    message = ws.receive()
                    if message.get("bytes"):
                        return unpack(message["bytes"])[0]
                pytest.fail("No video frame")

            a, b = next_frame(first), next_frame(second)
            assert a["source_id"] == b["source_id"]
            assert len(app.state.runtime.hub.sources) == 1
            assert len(app.state.runtime.preview.clients) == 2
            assert admin.post("/api/cameras/preview-file/playback", json={"action": "pause"}).status_code == 200
            source = app.state.runtime.hub.sources["preview-file:analysis"]
            sequence = source.frame.sequence
            time.sleep(0.15)
            assert source.frame.sequence == sequence
            assert admin.post("/api/cameras/preview-file/playback", json={"action": "resume"}).status_code == 200
            assert admin.post("/api/cameras/preview-file/playback", json={"action": "restart"}).status_code == 200
            for _ in range(50):
                first.send_json({})
                msg = first.receive()
                meta = unpack(msg["bytes"])[0] if msg.get("bytes") else json.loads(msg["text"])
                if meta.get("generation", 0) > a["generation"]:
                    assert meta.get("overlay") is None
                    break
            else:
                pytest.fail("Restart generation did not arrive")
    for _ in range(50):
        if not app.state.runtime.preview.clients:
            break
        time.sleep(0.01)
    assert not app.state.runtime.preview.clients
    app.state.runtime.hub.close()
    assert not source.thread.is_alive()


def test_preview_auth_scope_origin_expiration_and_disable(admin, client, app):
    camera = make_camera(admin)
    with pytest.raises(WebSocketDisconnect):
        with admin.websocket_connect("/api/cameras/demo-01/stream", headers={"origin": "https://evil.invalid"}):
            pass
    with admin.websocket_connect("/api/cameras/demo-01/stream") as ws:
        ws.send_json({})
        assert unpack(ws.receive_bytes())[1]
        with app.state.db.session() as db:
            from sqlalchemy import select

            user = db.scalar(select(User))
            user.role, user.scope, user.camera_ids = "viewer", "selected", []
        time.sleep(0.55)
        ws.send_json({})
        with pytest.raises(WebSocketDisconnect):
            ws.receive_bytes()
    assert client.get("/api/cameras/demo-01/preview").status_code == 403
    assert client.get("/api/cameras/demo-01/media").status_code == 403
    with app.state.db.session() as db:
        from sqlalchemy import select

        user = db.scalar(select(User))
        user.role, user.scope = "admin", "all"
    assert (
        admin.patch(
            "/api/cameras/demo-01/enabled", json={"enabled": False, "expected_version": camera["version"]}
        ).status_code
        == 200
    )
    with pytest.raises(WebSocketDisconnect):
        with admin.websocket_connect("/api/cameras/demo-01/stream"):
            pass
    with app.state.db.session() as db:
        from sqlalchemy import select

        login = db.scalar(select(LoginSession))
        login.expires = 0
    assert client.get("/api/cameras/demo-01/preview").status_code == 401


def test_native_media_range_and_fallback_do_not_expose_file_paths(admin, video_file):
    file_camera(admin, video_file)
    hint = admin.get("/api/cameras/preview-file/preview")
    assert hint.status_code == 200 and hint.json()["transport"] == "jpeg-ws"
    assert str(video_file) not in hint.text
    media = admin.get("/api/cameras/preview-file/media", headers={"Range": "bytes=0-99"})
    assert media.status_code == 206 and len(media.content) == 100
    assert media.headers["cache-control"] == "no-store"  # App-wide API policy.
    assert admin.get("/api/cameras/preview-file/preview", headers={"cookie": ""}).status_code == 401
    assert admin.get("/api/cameras/preview-file/media", headers={"cookie": ""}).status_code == 401


def test_disable_during_inference_discards_stale_result_without_waiting(admin, app, video_file):
    camera = file_camera(admin, video_file)
    add_zone(admin, camera["id"])
    camera = admin.get("/api/cameras/" + camera["id"]).json()
    assert (
        admin.put("/api/cameras/preview-file/modules/intrusion", json=module_body(test_mode=False)).status_code == 200
    )
    runtime = app.state.runtime
    entered, release = threading.Event(), threading.Event()

    class Detector:
        def detect(self, image):
            entered.set()
            release.wait(3)
            from ai_monitoring.core.types import Track

            return [Track("", "person", (0.2, 0.2, 0.5, 0.8))]

    runtime.detector, runtime.models_attempted = Detector(), True
    for _ in range(100):
        if admin.get("/api/cameras/preview-file/snapshot").status_code == 200:
            break
        time.sleep(0.01)
    thread = threading.Thread(target=runtime.tick)
    thread.start()
    assert entered.wait(1)
    try:
        start = time.monotonic()
        response = admin.patch(
            "/api/cameras/preview-file/enabled", json={"enabled": False, "expected_version": camera["version"]}
        )
        assert response.status_code == 200 and time.monotonic() - start < 1
    finally:
        release.set()
        thread.join(3)
    assert not thread.is_alive()
    assert "preview-file" not in runtime.overlay
    assert admin.get("/api/events").json()["total"] == 0


def test_evidence_jpeg_releases_lock_and_discards_event_after_disable(admin, app, monkeypatch):
    make_camera(admin)
    add_zone(admin)
    admin.put("/api/cameras/demo-01/modules/intrusion", json=module_body())
    runtime = app.state.runtime
    entered, release = threading.Event(), threading.Event()

    def slow_jpeg(frame):
        entered.set()
        release.wait(3)
        return b"isolated test image"

    monkeypatch.setattr("ai_monitoring.runtime.jpeg", slow_jpeg)
    thread = threading.Thread(target=runtime.tick)
    thread.start()
    assert entered.wait(1)
    try:
        camera = admin.get("/api/cameras/demo-01").json()
        start = time.monotonic()
        assert (
            admin.patch(
                "/api/cameras/demo-01/enabled", json={"enabled": False, "expected_version": camera["version"]}
            ).status_code
            == 200
        )
        assert time.monotonic() - start < 1
    finally:
        release.set()
        thread.join(3)
    assert not thread.is_alive()
    assert admin.get("/api/events?is_test=true").json()["total"] == 0
    assert not list((app.state.settings.data_dir / "evidence").glob("*.jpg"))


def test_idle_source_is_reaped_even_with_all_ai_modules_disabled(admin, app, video_file):
    file_camera(admin, video_file)
    runtime = app.state.runtime
    for _ in range(100):
        if admin.get("/api/cameras/preview-file/snapshot").status_code == 200:
            break
        time.sleep(0.01)
    source = runtime.hub.sources["preview-file:analysis"]
    source.last_used = time.monotonic() - 21
    runtime.tick()
    source.thread.join(1)
    runtime.tick()
    assert not source.thread.is_alive() and not runtime.hub.sources
