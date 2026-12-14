import time

import httpx
import pytest
from conftest import make_camera
from fastapi.testclient import TestClient
from sqlalchemy import select

from ai_monitoring.db import Event, EvidenceClip, TelegramBot, TelegramDelivery
from ai_monitoring.telegram import TelegramClient, enqueue
from ai_monitoring.video import demo_frame, jpeg

TOKEN = "123456789:" + "A" * 35  # Synthetic credential; HTTP is always mocked.


@pytest.fixture
def transport(app):
    calls, responses = [], []

    def handle(request):
        method = request.url.path.rsplit("/", 1)[-1]
        calls.append((method, request.read()))
        if responses:
            return httpx.Response(200, json=responses.pop(0))
        return httpx.Response(
            200,
            json={"ok": True, "result": {"id": 1, "is_bot": True, "username": "test_bot", "message_id": len(calls)}},
        )

    dispatcher = app.state.runtime.telegram
    dispatcher.client.close()
    dispatcher.client = TelegramClient(httpx.Client(transport=httpx.MockTransport(handle)))
    return calls, responses


def configured_bot(admin, app):
    make_camera(admin, kind="rtsp")
    body = {
        "name": "Alerts",
        "token": TOKEN,
        "chat_ids": ["1234"],
        "scope": "selected",
        "camera_ids": ["demo-01"],
        "modules": ["intrusion"],
        "min_severity": "medium",
        "cooldown": 10,
    }
    response = admin.post("/api/telegram/bots", json=body)
    assert response.status_code == 201, response.text
    bot_id = response.json()["id"]
    assert TOKEN not in response.text and response.json()["has_token"]
    assert admin.post("/api/telegram/bots/" + bot_id + "/verify").json()["verified"]
    body["token"], body["enabled"] = "", True
    assert admin.put("/api/telegram/bots/" + bot_id, json=body).status_code == 200
    with app.state.db.session() as db:
        assert TOKEN not in db.get(TelegramBot, bot_id).token_secret
    return bot_id, body


def queued_event(app, **patch):
    root = app.state.settings.data_dir / "evidence"
    image, video = "sample.jpg", "sample.mp4"
    (root / image).write_bytes(jpeg(demo_frame(time.time())[0]))
    (root / video).write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"mock video")
    with app.state.db.session() as db:
        event = Event(
            dedup_key=str(time.time_ns()),
            camera_id="demo-01",
            camera_name="Cổng",
            module="intrusion",
            event_type="intrusion",
            severity="high",
            start=time.time(),
            config_version=1,
            image=image,
            clip_status="ready",
            **patch,
        )
        db.add(event)
        db.flush()
        db.add(EvidenceClip(event_id=event.id, path=video, seconds=8))
        enqueue(db, event)
        enqueue(db, event)
        return event.id


def test_verification_encryption_rule_and_test_message(admin, app, transport):
    calls, _ = transport
    bot_id, body = configured_bot(admin, app)
    assert [method for method, _ in calls] == ["getMe"]
    response = admin.post("/api/telegram/bots/" + bot_id + "/test")
    assert response.json()["results"][0]["status"] == "sent"
    assert calls[-1][0] == "sendMessage"
    assert admin.post("/api/telegram/bots/" + bot_id + "/test").status_code == 429
    body["token"] = "987654321:" + "B" * 35
    # Changing a credential invalidates verification and cannot keep auto-send enabled.
    assert admin.put("/api/telegram/bots/" + bot_id, json=body).status_code == 422
    body["enabled"] = False
    response = admin.put("/api/telegram/bots/" + bot_id, json=body)
    assert response.status_code == 200 and not response.json()["verified"]


def test_video_retry_does_not_resend_photo_and_429_obeys_delay(admin, app, transport):
    calls, responses = transport
    configured_bot(admin, app)
    event_id = queued_event(app)
    with app.state.db.session() as db:
        assert len(db.scalars(select(TelegramDelivery)).all()) == 1
    worker, now = app.state.runtime.telegram, time.time() + 1
    worker.step(now)
    assert calls[-1][0] == "sendPhoto" and b"filename=" in calls[-1][1]
    assert b"localhost" not in calls[-1][1]
    responses.append({"ok": False, "error_code": 429, "parameters": {"retry_after": 17}})
    worker.step(now + 3)
    with app.state.db.session() as db:
        delivery = db.scalar(select(TelegramDelivery).where(TelegramDelivery.event_id == event_id))
        assert delivery.status == "retry" and delivery.photo_id and not delivery.video_id
        assert delivery.next_at == now + 20
        assert delivery.photo_sent_at >= delivery.photo_request_started_at > 0
        assert delivery.photo_request_ms >= 0
        assert delivery.video_sent_at is None and delivery.video_request_ms is None
    count = len(calls)
    worker.step(now + 10)
    assert len(calls) == count
    worker.step(now + 21)
    assert [m for m, _ in calls].count("sendPhoto") == 1
    assert [m for m, _ in calls].count("sendVideo") == 2
    assert admin.get("/api/telegram/deliveries").json()[0]["status"] == "sent"
    with app.state.db.session() as db:
        delivery = db.scalar(select(TelegramDelivery))
        assert delivery.video_sent_at >= delivery.video_request_started_at >= delivery.photo_sent_at
        assert delivery.video_request_ms >= 0


def test_test_events_excluded_and_removed_camera_cancels_delivery(admin, app, transport):
    configured_bot(admin, app)
    queued_event(app, is_test=True)
    assert admin.get("/api/telegram/deliveries").json() == []
    queued_event(app)
    assert admin.delete("/api/cameras/demo-01?expected_version=1").status_code == 200
    app.state.runtime.telegram.step(time.time() + 1)
    assert admin.get("/api/telegram/deliveries").json()[0]["status"] == "skipped"
    assert [m for m, _ in transport[0]] == ["getMe"]


def test_queued_delivery_obeys_updated_severity_rule(admin, app, transport):
    bot_id, body = configured_bot(admin, app)
    queued_event(app)
    body["min_severity"] = "critical"
    assert admin.put("/api/telegram/bots/" + bot_id, json=body).status_code == 200
    app.state.runtime.telegram.step(time.time() + 1)
    assert admin.get("/api/telegram/deliveries").json()[0]["status"] == "skipped"
    assert [m for m, _ in transport[0]] == ["getMe"]


def test_evidence_path_escape_and_bad_token_are_reported_without_secret(admin, app, transport):
    calls, responses = transport
    configured_bot(admin, app)
    event_id = queued_event(app)
    with app.state.db.session() as db:
        db.get(Event, event_id).image = "../secret.key"
    app.state.runtime.telegram.step(time.time() + 1)
    logs = admin.get("/api/telegram/deliveries").json()
    assert logs[0]["status"] == "failed" and [m for m, _ in calls] == ["getMe"]
    with app.state.db.session() as db:
        delivery = db.scalar(select(TelegramDelivery))
        delivery.status, delivery.next_at = "pending", 0
        db.get(Event, event_id).image = "sample.jpg"
    responses.append({"ok": False, "error_code": 401, "description": "Must not echo " + TOKEN})
    app.state.runtime.telegram.step(time.time() + 2)
    bots = admin.get("/api/telegram/bots")
    assert not bots.json()[0]["enabled"] and TOKEN not in bots.text
    assert TOKEN not in admin.get("/api/telegram/deliveries").text


def test_incomplete_clip_is_partial_not_success(admin, app, transport):
    configured_bot(admin, app)
    event_id = queued_event(app)
    with app.state.db.session() as db:
        db.get(Event, event_id).clip_status = "error"
    worker, now = app.state.runtime.telegram, time.time() + 1
    worker.step(now)
    worker.step(now + 3)
    assert admin.get("/api/telegram/deliveries").json()[0]["status"] == "partial"
    assert [m for m, _ in transport[0]] == ["getMe", "sendPhoto"]


@pytest.mark.parametrize("missing", [True, False])
def test_text_fallback_never_records_photo_success(admin, app, transport, missing):
    calls, responses = transport
    configured_bot(admin, app)
    queued_event(app)
    image = app.state.settings.data_dir / "evidence/sample.jpg"
    if missing:
        image.unlink()
    else:
        image.write_bytes(b"bad jpeg")
    responses.append({"ok": False, "error_code": 429, "parameters": {"retry_after": 3}})
    worker, now = app.state.runtime.telegram, time.time() + 1
    worker.step(now)
    worker.step(now + 4)
    worker.step(now + 9)
    with app.state.db.session() as db:
        delivery = db.scalar(select(TelegramDelivery))
        assert delivery.status == "text_only" and not delivery.photo_id and not delivery.video_id
        assert delivery.photo_status == "failed" and delivery.photo_sent_at is None
    assert [m for m, _ in calls] == ["getMe", "sendMessage", "sendMessage"]


def test_ambiguous_response_stops_automatic_replay(admin, app, transport):
    calls, responses = transport
    configured_bot(admin, app)
    queued_event(app)
    responses.append({"ok": True, "result": {}})
    worker, now = app.state.runtime.telegram, time.time() + 1
    worker.step(now)
    worker.step(now + 45)
    assert [m for m, _ in calls] == ["getMe", "sendPhoto"]
    assert admin.get("/api/telegram/deliveries").json()[0]["status"] == "unknown"


def test_existing_delivery_schema_migrates_without_inventing_send_times(tmp_path):
    import sqlite3

    from ai_monitoring.db import Database

    path = tmp_path / "legacy.db"
    database = Database("sqlite:///" + str(path))
    with database.session() as db:
        db.add(
            TelegramDelivery(
                id="old", bot_id="old", event_id="old", chat_id="old", status="sent", photo_id="123", video_id="456"
            )
        )
    database.engine.dispose()
    with sqlite3.connect(path) as db:
        for column in (
            "photo_sent_at",
            "video_sent_at",
            "photo_request_started_at",
            "video_request_started_at",
            "photo_request_ms",
            "video_request_ms",
        ):
            db.execute("ALTER TABLE telegram_deliveries DROP COLUMN " + column)
    database = Database("sqlite:///" + str(path))
    database.engine.dispose()
    database = Database("sqlite:///" + str(path))
    with database.session() as db:
        delivery = db.get(TelegramDelivery, "old")
        assert delivery.photo_id == "123" and delivery.video_id == "456" and delivery.status == "sent"
        assert delivery.photo_sent_at is None and delivery.video_sent_at is None
    database.engine.dispose()


def test_policy_skips_do_not_extend_cooldown_forever(admin, app, transport, monkeypatch):
    import ai_monitoring.telegram as telegram

    configured_bot(admin, app)
    now = time.time()
    monkeypatch.setattr(telegram.time, "time", lambda: now)
    queued_event(app)
    now += 8
    queued_event(app)
    now += 4
    queued_event(app)
    with app.state.db.session() as db:
        rows = db.scalars(select(TelegramDelivery).order_by(TelegramDelivery.created_at)).all()
        assert rows[1].status == "skipped"
        assert rows[2].status == "pending"


def test_viewer_cannot_manage_bots_video_files_or_camera_lifecycle(admin, app):
    make_camera(admin)
    admin.post("/api/users", json={"username": "viewer", "password": "password-123", "role": "viewer", "scope": "all"})
    with TestClient(app) as viewer:
        result = viewer.post("/api/auth/login", json={"username": "viewer", "password": "password-123"}).json()
        viewer.headers["x-csrf-token"] = result["csrf"]
        assert viewer.get("/api/telegram/bots").status_code == 403
        assert viewer.get("/api/video-files").status_code == 403
        assert viewer.delete("/api/cameras/demo-01?expected_version=1").status_code == 403
        assert (
            viewer.patch("/api/cameras/demo-01/enabled", json={"enabled": False, "expected_version": 1}).status_code
            == 403
        )
