import time

import cv2
import numpy as np
from conftest import add_zone
from test_api import module_body
from test_media_and_lifecycle import wait_until

from ai_monitoring.core.types import Track
from ai_monitoring.db import ModuleConfig
from ai_monitoring.video import Source


def test_worker_start_automatically_processes_30fps_file_as_production(admin, app, tmp_path):
    video = tmp_path / "30fps.avi"
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"MJPG"), 30, (160, 96))
    assert writer.isOpened()
    for _ in range(90):
        writer.write(np.zeros((96, 160, 3), np.uint8))
    writer.release()
    asset = admin.post("/api/video-files/import", json={"path": str(video)}).json()
    camera = admin.post(
        "/api/cameras", json={"id": "native-fps", "name": "30 FPS", "source_kind": "file", "video_id": asset["id"]}
    ).json()
    assert camera["fps"] == 0
    with app.state.db.session() as db:
        assert not db.get(ModuleConfig, ("native-fps", "intrusion")).test_mode
    add_zone(admin, "native-fps")
    response = admin.put("/api/cameras/native-fps/modules/intrusion", json=module_body(test_mode=False))
    assert response.status_code == 200

    class Detector:
        def detect(self, image):
            return [Track("", "person", (0.2, 0.2, 0.5, 0.8), 0.95)]

    runtime = app.state.runtime
    runtime.detector, runtime.models_attempted = Detector(), True
    runtime.start()
    wait_until(lambda: admin.get("/api/events").json()["total"] == 1)
    wait_until(lambda: len(runtime.cadence.get("native-fps", {}).get("times", [])) >= 30, timeout=4)
    timing = runtime.status["native-fps"]["cadence"]
    assert timing["source_fps"] == 30 and timing["capture_fps"] > 25
    assert timing["ai_fps"] > 18, timing
    event = admin.get("/api/events").json()["items"][0]
    assert not event["is_test"] and event["details"]["source_frame_index"] is not None
    exported = admin.post("/api/reports/exports", json={"is_test": False}).json()
    wait_until(lambda: admin.get("/api/reports/exports/" + exported["id"] + "/download").status_code == 200)
    assert event["id"] in admin.get("/api/reports/exports/" + exported["id"] + "/download").text
    runtime.close()


def test_file_capture_preserves_variable_presentation_timestamps(monkeypatch):
    pts = [0, 0.02, 0.10, 0.11, 0.30]

    class Capture:
        index = 0

        def isOpened(self):
            return True

        def get(self, key):
            if key == cv2.CAP_PROP_FPS:
                return 30
            if key == cv2.CAP_PROP_FRAME_COUNT:
                return len(pts)
            if key == cv2.CAP_PROP_POS_FRAMES:
                return self.index
            if key == cv2.CAP_PROP_POS_MSEC:
                return pts[max(0, self.index - 1)] * 1000
            return 0

        def read(self):
            if self.index == len(pts):
                return False, None
            self.index += 1
            return True, np.zeros((8, 8, 3), np.uint8)

        def release(self):
            pass

    monkeypatch.setattr("ai_monitoring.video.cv2.VideoCapture", lambda *args: Capture())
    before = time.monotonic()
    source = Source("vfr-fixture", "file")
    try:
        wait_until(lambda: source.ended)
        assert source.frame.position == 0.30
        assert time.monotonic() - before >= 0.28
        assert source.frame.source_frame_index == 4
    finally:
        source.stop.set()
        source.thread.join(timeout=1)
