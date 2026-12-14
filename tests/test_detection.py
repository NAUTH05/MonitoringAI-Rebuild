import json
from types import SimpleNamespace

import numpy as np
import pytest
from conftest import add_zone, make_camera
from test_api import module_body

from ai_monitoring import inference
from ai_monitoring.core.rules import RuleEngine
from ai_monitoring.core.types import Track
from ai_monitoring.db import ModuleConfig
from ai_monitoring.evaluation import evaluate
from ai_monitoring.inference import CentroidTracker, YoloOnnx, associate_riders
from ai_monitoring.modules import REGISTRY, ensure_module_configs
from ai_monitoring.runtime import Runtime
from ai_monitoring.settings import Settings


def test_tracker_keeps_two_ids_across_short_gap_and_expires_after_absence():
    tracker = CentroidTracker()

    def at(x):
        return Track("", "person", (x, 0.3, x + 0.08, 0.6))

    left, right = tracker.update([at(0.2), at(0.7)], 0)
    assert left.id != right.id
    tracker.update([], 0.12)
    assert [t.id for t in tracker.update([at(0.65), at(0.29)], 0.24)] == [right.id, left.id]
    assert tracker.update([at(0.29)], 2.1)[0].id not in {left.id, right.id}


def test_custom_model_names_mapping_fp16_letterbox_and_class_aware_nms(monkeypatch, tmp_path):
    model = tmp_path / "custom.onnx"
    model.write_bytes(b"test fixture only")
    rows = np.zeros((1, 6, 12), dtype=np.float16)
    # Two different classes overlap and must both survive; one duplicate in class 0 is suppressed.
    rows[0, :, 0] = [320, 160, 200, 100, 0.9, 0.1]
    rows[0, :, 1] = [320, 160, 200, 100, 0.8, 0.1]
    rows[0, :, 2] = [320, 160, 200, 100, 0.1, 0.85]

    class Session:
        def get_inputs(self):
            return [SimpleNamespace(name="images", shape=[1, 3, 320, 640], type="tensor(float16)")]

        def get_outputs(self):
            return [SimpleNamespace(name="output")]

        def get_modelmeta(self):
            return SimpleNamespace(custom_metadata_map={"names": "{0: 'motorcycle', 1: 'car'}"})

        def run(self, _, tensors):
            tensor = tensors["images"]
            assert tensor.shape == (1, 3, 320, 640) and tensor.dtype == np.float16
            assert tensor.flags.c_contiguous and tensor.max() <= 1
            return [rows]

    monkeypatch.setattr(inference, "session_for", lambda *args: Session())
    detector = YoloOnnx(model, "CPUExecutionProvider", class_map={"motorcycle": "motorcycle", "car": "car"})
    tracks = detector.detect(np.zeros((160, 640, 3), dtype=np.uint8))
    assert {t.label for t in tracks} == {"motorcycle", "car"} and len(tracks) == 2
    assert tracks[0].box == pytest.approx((220 / 640, 30 / 160, 420 / 640, 130 / 160))
    assert detector.info["sha256"] == inference.file_hash(model)
    rows[0, 0, 0] = np.nan
    assert len(detector.detect(np.zeros((160, 640, 3), dtype=np.uint8))) == 2


def test_rider_relation_does_not_change_person_label_or_vehicle_identity():
    tracks = [
        Track("", "person", (0.4, 0.15, 0.6, 0.7), 0.9),
        Track("", "motorcycle", (0.3, 0.55, 0.75, 0.9), 0.8),
        Track("", "person", (0.8, 0.2, 0.95, 0.85), 0.9),
    ]
    tracker = CentroidTracker()
    tracker.update(tracks, 0)
    associate_riders(tracks)
    assert tracks[0].label == "person" and tracks[0].attributes["vehicle_id"] == tracks[1].id
    assert tracks[0].id != tracks[1].id and tracks[2].attributes == {}
    assert "geometry" in tracks[0].attributes["relation_method"]
    tracks[1].label = "car"
    associate_riders(tracks)
    assert tracks[0].attributes == {}  # No claim about a person sitting inside a car.


def test_objects_module_reports_observations_without_ocr_and_respects_target():
    rule = REGISTRY["object_detection"]
    assert rule.required_labels({"target": "person"}) == {"person"}
    assert "person" not in rule.required_labels({"target": "vehicle"})
    assert rule.required_labels({"target": "rider_candidate"}) == {"person", "motorcycle", "bicycle"}
    engine = RuleEngine()
    config = SimpleNamespace(
        module=rule.name,
        enabled=True,
        zone_ids=["z"],
        schedule=[],
        version=1,
        params=rule.Params(target="vehicle").model_dump(),
    )
    zone = {"id": "z", "kind": "polygon", "points": [[0, 0], [1, 0], [1, 1], [0, 1]]}
    tracks = [Track("p", "person", (0.2, 0.1, 0.4, 0.6)), Track("v", "car", (0.5, 0.3, 0.8, 0.9))]
    signals = engine.process("cam", config, [zone], tracks, 1)
    assert len(signals) == 1 and signals[0].details["label"] == "car"
    assert signals[0].details["observation_only"] and signals[0].plate == ""
    assert engine.process("cam", config, [zone], tracks, 2) == []


def test_new_modules_backfilled_disabled_without_changing_existing_rules(admin, app):
    make_camera(admin)
    with app.state.db.session() as db:
        original = db.get(ModuleConfig, ("demo-01", "intrusion"))
        original.enabled = True
        original.version = 7
        db.delete(db.get(ModuleConfig, ("demo-01", "object_detection")))
    ensure_module_configs(app.state.db)
    ensure_module_configs(app.state.db)
    configs = admin.get("/api/cameras/demo-01/modules").json()
    new = next(c for c in configs if c["module"] == "object_detection")
    old = next(c for c in configs if c["module"] == "intrusion")
    assert not new["enabled"] and old["enabled"] and old["version"] == 7


def test_detector_loads_without_ocr_and_ocr_failure_is_isolated(monkeypatch, tmp_path):
    import ai_monitoring.runtime as runtime_module

    settings = Settings(
        data_dir=tmp_path,
        detector_config="test-config.json",
        detector_model="",
        plate_model="plate",
        ocr_model="ocr",
        ocr_config="chars",
    )
    runtime = Runtime(None, settings, None)
    detector = SimpleNamespace()
    monkeypatch.setattr(runtime_module, "OnnxDetectors", lambda *args: detector)

    def broken_ocr(*args):
        raise ValueError("test OCR failure")

    monkeypatch.setattr(runtime_module, "PlateReader", broken_ocr)
    runtime.load_models()
    assert runtime.detector is detector and not runtime.ocr_attempted and runtime.plates is None
    runtime.load_models(needs_ocr=True)
    assert runtime.detector is detector and runtime.model_error == "" and runtime.ocr_error
    runtime.clips.close()
    runtime.telegram.close()


def test_object_events_and_csv_include_reproducible_detection_metadata(admin, app):
    make_camera(admin)
    add_zone(admin)
    body = {**module_body(), "params": {"target": "all", "duration": 0}}
    response = admin.put("/api/cameras/demo-01/modules/object_detection", json=body)
    assert response.status_code == 200
    app.state.runtime.tick()
    events = admin.get("/api/events?module=object_detection&is_test=true").json()
    assert events["total"] == 2
    assert all(e["details"]["observation_only"] for e in events["items"])
    assert admin.get("/api/reports/summary?is_test=true").json()["by_label"] == {"person": 1, "car": 1}
    exported = admin.post("/api/reports/exports", json={"module": "object_detection", "is_test": True}).json()
    app.state.runtime.run_export()
    text = admin.get("/api/reports/exports/" + exported["id"] + "/download").text
    assert "AI metadata (JSON)" in text and "person" in text and "simulated" in text
    assert json.loads(json.dumps(events["items"][0]["details"]))["ai"]["source"] == "simulated"


def test_evaluation_matches_each_truth_once_and_counts_wrong_classes():
    box = [0.1, 0.1, 0.5, 0.5]
    prediction = [
        {
            "image": "a.jpg",
            "detections": [
                {"label": "person", "confidence": 0.9, "box": box},
                {"label": "person", "confidence": 0.8, "box": box},
                {"label": "truck", "confidence": 0.8, "box": box},
            ],
        }
    ]
    truth = [{"image": "a.jpg", "objects": [{"label": "person", "box": box}, {"label": "car", "box": box}]}]
    metrics = evaluate(prediction, truth)
    assert metrics["micro"]["tp"] == 1 and metrics["micro"]["fp"] == 2 and metrics["micro"]["fn"] == 1
    assert metrics["by_class"]["person"]["precision"] == 0.5
    assert metrics["by_class"]["car"]["recall"] == 0
    with pytest.raises(ValueError):
        evaluate(prediction, [])
