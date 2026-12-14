import threading
import time
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np
import pytest
from conftest import add_zone, make_camera
from sqlalchemy import select
from test_media_and_lifecycle import wait_until
from test_preview import unpack

from ai_monitoring import video
from ai_monitoring.db import Camera, User
from ai_monitoring.gateway import stream_name


def decode(response):
    assert response.status_code == 200, response.status_code
    assert response.headers["content-type"] == "image/jpeg"
    assert response.headers["cache-control"] == "no-store"
    image = cv2.imdecode(np.frombuffer(response.content, np.uint8), cv2.IMREAD_COLOR)
    assert image is not None
    return image


def test_snapshot_permissions_and_source_checks_before_capture(admin, app):
    make_camera(admin, "camera-1", "rtsp")
    url = "/api/cameras/camera-1/snapshot"
    assert admin.get("/api/cameras/missing/snapshot").status_code == 404
    gateway = app.state.runtime.gateway
    gateway.ready = True
    assert admin.get(url).status_code == 503  # registration pending, no direct RTSP fallback
    gateway.ready = False
    with app.state.db.session() as db:
        db.get(Camera, "camera-1").main_secret = ""
    assert admin.get(url).status_code == 503
    with app.state.db.session() as db:
        db.get(Camera, "camera-1").enabled = False
    assert admin.get(url).status_code == 409
    with app.state.db.session() as db:
        user = db.scalar(select(User))
        user.role, user.scope = "viewer", "selected"
    assert admin.get(url).status_code == 403
    admin.cookies.clear()
    assert admin.get(url).status_code == 401
    assert not app.state.runtime.hub.sources


def test_gateway_still_when_analysis_full_shares_and_releases_one_decoder(admin, app, monkeypatch):
    hub, gateway = app.state.runtime.hub, app.state.runtime.gateway
    opened = []
    release = threading.Event()

    def capture(source):
        opened.append(source.url)
        if source.kind == "rtsp":
            release.wait(3)
        value = 170 if source.kind == "rtsp" else 20
        source.publish(video.Frame(np.full((288, 352, 3), value, np.uint8), time.time(), 1))
        source.stop.wait(10)

    monkeypatch.setattr(video.Source, "run", capture)
    for key in ("file-a", "file-b"):
        hub.get(key + ":analysis", key, "file")
    for cid in ("ip-a", "ip-b"):
        make_camera(admin, cid, "rtsp")
        with app.state.db.session() as db:
            gateway.names[cid] = stream_name(db.get(Camera, cid))
    gateway.ready, gateway.ports = True, (1984, 8554, 8555)
    url = "/api/cameras/ip-a/snapshot"
    zone = add_zone(admin, "ip-a", "lane")
    with ThreadPoolExecutor(max_workers=2) as pool:
        requests = [pool.submit(admin.get, url) for _ in range(2)]
        wait_until(lambda: len(opened) == 3)
        assert not any(r.done() for r in requests)
        assert hub.get("file-a:analysis", "file-a", "file")[0].image.mean() == 20
        assert admin.get("/api/cameras/ip-b/snapshot").status_code == 503
        release.set()
        for r in requests:
            image = decode(r.result(timeout=3))
            assert image.shape == (288, 352, 3) and image.mean() == 170
    source = hub.sources["ip-a:analysis"]
    assert source.url == "rtsp://127.0.0.1:8554/" + gateway.names["ip-a"] + "?generation=0"
    assert hub.get("ip-a:analysis", source.url)[0] is None  # still doesn't raise the AI limit
    assert decode(admin.get(url)).mean() == 170 and len(opened) == 3
    assert admin.get("/api/cameras/ip-a").json()["zones"] == [zone]
    source.last_used -= 21
    hub.reap()
    source.thread.join(1)
    hub.reap()
    assert len(hub.sources) == 2 and not source.thread.is_alive()
    assert decode(admin.get("/api/cameras/ip-b/snapshot")).mean() == 170
    hub.invalidate("file-a")
    promoted = hub.sources["ip-b:analysis"]
    assert hub.get("ip-b:analysis", promoted.url)[0] is promoted.frame and len(opened) == 4


def test_rtsp_stale_timeout_reconnection_and_concurrent_preview(admin, app, monkeypatch):
    make_camera(admin, "rtsp-1", "rtsp")
    path = "/api/cameras/rtsp-1"
    monkeypatch.setattr(video, "SNAPSHOT_TIMEOUT", 0.1)
    monkeypatch.setattr(video.Source, "run", lambda source: source.stop.wait(10))
    assert admin.get(path + "/snapshot").status_code == 504
    source = app.state.runtime.hub.sources["rtsp-1:analysis"]
    source.publish(video.Frame(np.zeros((24, 32, 3), np.uint8), time.time(), 1))
    source.frame.capture_monotonic -= 10
    assert admin.get(path + "/snapshot").status_code == 504
    source.generation += 1
    source.arrivals.clear()
    source.publish(video.Frame(np.full((360, 640, 3), 80, np.uint8), time.time(), 2, generation=1))
    assert admin.get(path + "/snapshot").status_code == 504  # isolated late frame after a gap
    source.publish(video.Frame(np.full((360, 640, 3), 90, np.uint8), time.time(), 3, generation=1))
    with admin.websocket_connect(path + "/stream") as ws:
        ws.send_json({})
        metadata, _ = unpack(ws.receive_bytes())
        response = admin.get(path + "/snapshot")
        assert decode(response).shape == (360, 640, 3)
        assert int(response.headers["x-frame-generation"]) == metadata["generation"] == 1
        assert int(response.headers["x-frame-sequence"]) == metadata["sequence"] == 3
        assert metadata["source_id"] == source.source_id


def test_snapshot_rechecks_access_after_waiting_for_camera(admin, app, monkeypatch):
    make_camera(admin, "ip-1", "rtsp")

    def revoke(*args):
        with app.state.db.session() as db:
            db.scalar(select(User)).active = False
        return video.demo_frame(time.time())[0], ""

    monkeypatch.setattr(app.state.runtime.hub, "snapshot", revoke)
    assert admin.get("/api/cameras/ip-1/snapshot").status_code == 401


@pytest.mark.parametrize("failure, status", [(ConnectionError, 502), (RuntimeError, 500)])
def test_snapshot_errors_are_redacted(admin, app, monkeypatch, failure, status):
    make_camera(admin, "ip-1", "rtsp")

    def broken(key, url, *args):
        raise failure(url)

    monkeypatch.setattr(app.state.runtime.hub, "snapshot", broken)
    response = admin.get("/api/cameras/ip-1/snapshot")
    assert response.status_code == status and "rtsp://" not in response.text and "private-" not in response.text


def test_empty_encoder_output_is_not_an_image(admin, monkeypatch):
    make_camera(admin)
    monkeypatch.setattr("ai_monitoring.api.cameras.jpeg", lambda frame: b"")
    assert admin.get("/api/cameras/demo-01/snapshot").status_code == 500


def test_mp4_snapshot_selects_correct_camera_and_preserves_pause_and_seek(admin, tmp_path):
    for cid, level in [("light", 190), ("dark", 30)]:
        path = tmp_path / (cid + ".mp4")
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10, (160, 90))
        assert writer.isOpened()
        for index in range(30):
            writer.write(np.full((90, 160, 3), level + index, np.uint8))
        writer.release()
        asset = admin.post("/api/video-files/import", json={"path": str(path)}).json()
        data = dict(id=cid, name=cid, source_kind="file", video_id=asset["id"])
        assert admin.post("/api/cameras", json=data).status_code == 201
        image = decode(admin.get(f"/api/cameras/{cid}/snapshot"))
        assert image.shape == (90, 160, 3) and abs(image.mean() - level) < 10

    url = "/api/cameras/light"
    paused = admin.post(url + "/playback", json={"action": "pause"}).json()
    admin.post(url + "/playback", json={"action": "seek", "position": 1.5}).raise_for_status()
    first = admin.get(url + "/snapshot")
    assert abs(decode(first).mean() - 205) < 10
    second = admin.get(url + "/snapshot")
    assert first.content == second.content
    state = admin.get(url).json()["runtime"]["playback"]
    assert state["state"] == "paused" and state["position"] == pytest.approx(1.5)
    assert state["source_id"] == paused["source_id"] and state["generation"] == paused["generation"] + 1
    admin.post(url + "/playback", json={"action": "resume"}).raise_for_status()
    wait_until(lambda: admin.get(url).json()["runtime"]["playback"]["position"] > 1.5)
