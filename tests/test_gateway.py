import json
import socket
import time
from contextlib import ExitStack

import httpx
import pytest
from conftest import add_zone, make_camera
from fastapi.testclient import TestClient
from sqlalchemy import select
from starlette.websockets import WebSocketDisconnect

from ai_monitoring import gateway
from ai_monitoring.api.preview import live_metadata, signal
from ai_monitoring.app import create_app
from ai_monitoring.db import User
from ai_monitoring.settings import Settings


def until(condition):
    deadline = time.monotonic() + 12
    while not condition():
        assert time.monotonic() < deadline, "gateway transition timed out"
        time.sleep(0.05)


def settings(tmp_path, **kwargs):
    return Settings(data_dir=tmp_path, start_worker=False, gateway_enabled=True, **kwargs)


def login(client):
    setup = client.post("/api/auth/setup", json={"username": "tester", "password": "test-password-123"})
    client.headers["x-csrf-token"] = setup.json()["csrf"]


@pytest.mark.parametrize("url", ["http://example.org:1984", "http://127.0.0.1:8554", "http://127.0.0.1:1984/api"])
def test_invalid_destination_is_degraded(tmp_path, url):
    app = create_app(settings(tmp_path, gateway_api=url))
    with TestClient(app):
        g = app.state.runtime.gateway
        assert g.error and not g.ready and g.child is None


def test_missing_binary_keeps_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(gateway, "BINARY", tmp_path / "missing")
    app = create_app(settings(tmp_path))
    with TestClient(app) as client:
        g = app.state.runtime.gateway
        assert not g.ready and "SHA-256" in g.error
        login(client)
        make_camera(client, "cam1", "rtsp")
        assert client.get("/api/cameras/cam1/preview").json()["transport"] == "jpeg-ws"
    assert not g.thread.is_alive()


def test_signaling_and_metadata_are_scoped(app, admin):
    make_camera(admin, "cam1", "rtsp")
    runtime = app.state.runtime
    runtime.overlay["cam1"] = {"camera_id": "other"}
    assert live_metadata(runtime, "cam1")["overlay"] is None
    assert not runtime.hub.sources
    for mode, message in [
        ("mse", {"type": "mse", "value": "avc1.640029&dst=other"}),
        ("webrtc", {"type": "webrtc/offer", "value": "m=video 9\na=recvonly\na=candidate:1"}),
        ("webrtc", {"type": "webrtc/offer", "value": "m=video 9\na=recvonly\nm=audio 9"}),
    ]:
        with pytest.raises(ValueError):
            signal(mode, message)
    assert "dst" not in json.loads(signal("mse", {"type": "mse", "value": "avc1.640029", "dst": "other"}))
    ws = "/api/cameras/cam1/stream?mode=mse"
    with pytest.raises(WebSocketDisconnect), admin.websocket_connect(ws, headers={"origin": "https://other.example"}):
        pytest.fail("foreign origin accepted")
    with app.state.db.session() as db:
        db.scalar(select(User)).role = "viewer"
    with pytest.raises(WebSocketDisconnect), admin.websocket_connect(ws):
        pytest.fail("unauthorized camera")
    admin.cookies.clear()
    assert admin.get("/api/cameras/cam1/preview").status_code == 401
    with pytest.raises(WebSocketDisconnect), admin.websocket_connect(ws):
        pytest.fail("anonymous viewer")


def test_only_changed_video_format_refreshes_camera(tmp_path, monkeypatch):
    g = gateway.Gateway(settings(tmp_path), None, None)
    g.names = {"a": "first", "b": "second"}
    streams = {name: {"producers": [{}]} for name in g.names.values()}
    monkeypatch.setattr(g, "_request", lambda *_: json.dumps(streams))
    for name in g.names.values():
        streams[name]["producers"][0]["sdp"] = "o=1\r\nm=video 0 RTP/AVP 96\r\na=fmtp:96 sprop-parameter-sets=A"
    assert not g._format_changes()
    streams["first"]["producers"][0]["sdp"] += "B"
    other = streams["second"]["producers"][0]
    other["sdp"] = other["sdp"].replace("o=1", "o=2") + "\r\nm=audio 0 RTP/AVP 8\r\na=rtpmap:8 PCMA/8000"
    assert g._format_changes() == {"a"}
    monkeypatch.setattr(g, "_request", lambda *_: b"{")
    assert not g._format_changes()


def free_ports():
    with ExitStack() as stack:
        result = []
        for typ in (socket.SOCK_STREAM, socket.SOCK_STREAM, socket.SOCK_DGRAM):
            s = stack.enter_context(socket.socket(type=typ))
            s.bind((gateway.LOCAL, 0))
            result.append(s.getsockname()[1])
        return result


@pytest.mark.skipif(not gateway.BINARY.is_file(), reason="optional go2rtc binary")
def test_real_gateway_lifecycle(tmp_path):
    api, rtsp, rtc = free_ports()
    config = settings(
        tmp_path,
        gateway_api=f"http://127.0.0.1:{api}",
        gateway_rtsp=f"rtsp://127.0.0.1:{rtsp}",
        gateway_webrtc=str(rtc),
    )
    app = create_app(config)
    g = app.state.runtime.gateway
    with TestClient(app) as client, httpx.Client(base_url=config.gateway_api, trust_env=False) as local:
        assert g.ready, g.error
        child = g.child
        for route in ("/api", "/api/streams"):
            assert local.get(route).status_code == 401
        assert local.get("/api/config", headers={"Authorization": g.authorization}).status_code in (403, 404)
        duplicate = gateway.Gateway(config, app.state.db, app.state.vault)
        try:
            duplicate.start()
            assert not duplicate.ready and str(api) in duplicate.error
        finally:
            duplicate.close()
        assert child.poll() is None
        login(client)
        for cid in ("cam1", "cam2"):
            make_camera(client, cid, "rtsp")
        until(lambda: len(g.names) == 2)
        old, other = g.names["cam1"], g.names["cam2"]
        assert old != other
        zone = add_zone(client, "cam1")
        path = "/api/cameras/cam1"
        camera = client.get(path).json()
        changed = client.put(
            path,
            json=dict(id="cam1", name="new", main_url="rtsp://127.0.0.1:65500/new", expected_version=camera["version"]),
        )
        assert changed.status_code == 200 and changed.json()["zones"][0]["points"] == zone["points"]
        until(lambda: g.names.get("cam1") and g.names["cam1"] != old)
        assert client.get(path + "/preview").json() == {"transport": "go2rtc", "webrtc": False}
        for data in [
            client.get("/api/cameras").text,
            client.get("/api/system").text,
            (tmp_path / "gateway" / f"go2rtc-{api}.yaml").read_text(),
        ]:
            assert not any(secret in data for secret in ("private-password", "private-token", other, g.authorization))
        toggle = client.patch(path + "/enabled", json=dict(enabled=False, expected_version=changed.json()["version"]))
        assert toggle.status_code == 200 and client.get(path + "/preview").status_code == 409
        until(lambda: g.names == {"cam2": other})
        assert set(json.loads(g._request("GET", "/api/streams"))) == {other}
        assert child is g.child and child.poll() is None
        child.terminate()
        until(lambda: g.ready and g.child is not child and g.names == {"cam2": other})
        assert g.restarts == 1 and g.last_failure
        last = g.child
        version = client.get("/api/cameras/cam2").json()["version"]
        assert client.delete(f"/api/cameras/cam2?expected_version={version}").is_success
        until(lambda: not g.names)
        assert json.loads(g._request("GET", "/api/streams")) == {}
    assert last.poll() is not None and not g.thread.is_alive()
