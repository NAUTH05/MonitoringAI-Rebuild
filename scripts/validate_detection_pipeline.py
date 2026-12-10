"""Exercise a real ONNX -> local video -> rules -> evidence -> CSV pipeline in a temporary DB."""

import argparse
import json
import secrets
import sys
import tempfile
import time
from pathlib import Path

import cv2
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ai_monitoring.app import create_app
from ai_monitoring.inference import file_hash
from ai_monitoring.settings import Settings


def checked(response, status=200):
    if response.status_code != status:
        raise AssertionError(f"HTTP {response.status_code}: {response.text}")
    return response.json()


def run(args):
    image = cv2.imread(str(args.image))
    if image is None:
        raise ValueError("Cannot decode the selected validation image")
    args.output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="camai-onnx-qa-") as temporary:
        root = Path(temporary)
        video = root / "validation.avi"
        h, w = image.shape[:2]
        scale = min(1, 1280 / w, 720 / h)
        width, height = round(w * scale) // 2 * 2, round(h * scale) // 2 * 2
        resized = cv2.resize(image, (width, height))
        writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"MJPG"), 5, (width, height))
        if not writer.isOpened():
            raise ValueError("Could not create validation video")
        try:
            for _ in range(150):
                writer.write(resized)
        finally:
            writer.release()
        app = create_app(
            Settings(
                data_dir=root / "data",
                detector_model="",
                detector_config=str(args.config.resolve()),
                provider=args.provider,
                start_worker=False,
            )
        )
        with TestClient(app) as client:
            auth = checked(
                client.post("/api/auth/setup", json={"username": "onnx-qa", "password": secrets.token_urlsafe(24)}),
                201,
            )
            client.headers["x-csrf-token"] = auth["csrf"]
            asset = checked(client.post("/api/video-files/import", json={"path": str(video)}), 201)
            checked(
                client.post(
                    "/api/cameras",
                    json={
                        "id": "onnx-qa",
                        "name": "ONNX validation",
                        "source_kind": "file",
                        "video_id": asset["id"],
                        "file_loop": True,
                    },
                ),
                201,
            )
            zone = {"id": "all", "name": "Full frame", "kind": "polygon", "points": [[0, 0], [1, 0], [1, 1], [0, 1]]}
            checked(client.put("/api/cameras/onnx-qa/zones", json={"expected_version": 1, "zones": [zone]}))
            checked(
                client.put(
                    "/api/cameras/onnx-qa/modules/object_detection",
                    json={
                        "expected_version": 1,
                        "enabled": True,
                        "test_mode": True,
                        "zone_ids": ["all"],
                        "params": {"target": "all", "duration": 0, "confidence": 0.4},
                    },
                )
            )
            runtime = app.state.runtime
            deadline = time.monotonic() + 90
            events = {"items": [], "total": 0}
            while not events["total"] and time.monotonic() < deadline:
                runtime.tick()
                if runtime.model_error and runtime.models_attempted:
                    raise AssertionError(runtime.model_error)
                events = checked(client.get("/api/events?module=object_detection&is_test=true&size=100"))
                time.sleep(0.05)
            if not events["total"]:
                raise AssertionError("No real detections/events from validation image: " + json.dumps(runtime.status))
            assert runtime.detector and runtime.plates is None and not runtime.ocr_attempted
            assert runtime.status["onnx-qa"]["modules"]["object_detection"]["state"] == "applied"
            for event in events["items"]:
                details = event["details"]
                assert details["ai"]["models"] and details["ai"]["ocr"] is False
                assert details["video_position"] >= 0 and details["inference_ms"] > 0
                assert details["detections"] and details["confidence"] >= 0.4 and event["is_test"]
                evidence = client.get(event["image_url"])
                assert evidence.status_code == 200 and evidence.content.startswith(b"\xff\xd8")
            # Let the same decoded image pass again: per-track observations should not duplicate immediately.
            time.sleep(0.25)
            runtime.tick()
            repeated = checked(client.get("/api/events?module=object_detection&is_test=true&size=100"))
            assert repeated["total"] == events["total"]
            assert checked(client.get("/api/events"))["total"] == 0
            assert checked(client.get("/api/telegram/deliveries")) == []
            job = checked(
                client.post("/api/reports/exports", json={"module": "object_detection", "is_test": True}), 202
            )
            runtime.run_export()
            exported = client.get("/api/reports/exports/" + job["id"] + "/download")
            assert exported.status_code == 200 and "AI metadata (JSON)" in exported.text
            assert runtime.detector.info["models"][0]["sha256"] in exported.text
            (args.output / "events.csv").write_bytes(exported.content)
            report = {
                "kind": "real_onnx_local_video_pipeline_validation",
                "image_sha256": file_hash(args.image),
                "video_note": "MJPEG 5 FPS, 30 seconds, repeated real image; validates pipeline, not temporal tracking accuracy.",
                "ocr_loaded": False,
                "ocr_attempted": False,
                "dedup_checked": True,
                "test_data_isolated": True,
                "telegram_deliveries": 0,
                "model": runtime.detector.info,
                "overlay": runtime.overlay["onnx-qa"],
                "events": events,
            }
            (args.output / "pipeline.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            first_image = client.get(events["items"][0]["image_url"])
            (args.output / "evidence.jpg").write_bytes(first_image.content)
            print(
                json.dumps({"events": events["total"], "ocr_loaded": False, "provider": args.provider, "passed": True})
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", type=Path, required=True, help="A real image containing person/vehicle detections")
    parser.add_argument("--config", type=Path, default=Path("models/detector.json"))
    parser.add_argument("--provider", default="CUDAExecutionProvider")
    parser.add_argument("--output", type=Path, default=Path("output/onnx-pipeline"))
    run(parser.parse_args())
