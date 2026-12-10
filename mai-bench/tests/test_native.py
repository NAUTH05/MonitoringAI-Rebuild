import json
from pathlib import Path

import cv2
import numpy as np
import pandas as pd
import pytest
from mai_bench.check import validate
from mai_bench.common import det_path, load_config
from mai_bench.hook import FrameLogger
from mai_bench.live import summarize_hook
from mai_bench.metrics import match, scores
from mai_bench.native import collect_db, prepare
from mai_bench.production import ProductionAdapter
from mai_bench.provenance import replay_fingerprint, verify_cache

from ai_monitoring.core.rules import RuleEngine
from ai_monitoring.core.types import Track
from ai_monitoring.db import Camera, Database, Event, ModuleConfig, VideoAsset
from ai_monitoring.schemas import CameraInput
from ai_monitoring.security import Vault

BASE = Path(__file__).resolve().parents[1]


@pytest.fixture
def cfg(tmp_path):
    cfg = load_config(str(BASE / "config.example.yaml"))
    cfg["_base"] = str(tmp_path)
    cfg["production"]["repo"] = str(BASE.parent)
    cfg["production"]["detector_config"] = str(BASE.parent / "models/detector.json")
    cfg["production"]["baseline_origin"] = "DECLARED_NOT_OBSERVED"
    cfg["project"].update(data_kind="SYNTHETIC", out_dir="runs/test")
    cfg["production"]["policy"]["params"]["duration"] = 0.1
    cfg["live"].update(
        database=str(tmp_path / "monitoring.db"),
        secret_key=str(tmp_path / "secret.key"),
        evidence_root=str(tmp_path / "evidence"),
        hook_log_dir="hooks",
    )
    cfg["compatibility"]["receipt"] = str(BASE / "compatibility.json")
    (tmp_path / "data").mkdir()
    video = tmp_path / "clip.avi"
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"MJPG"), 30, (96, 64))
    assert writer.isOpened()
    for _ in range(15):
        writer.write(np.zeros((64, 96, 3), np.uint8))
    writer.release()
    roi = tmp_path / "data/roi.json"
    roi.write_text(json.dumps([[0, 0], [1, 0], [1, 1], [0, 1]]))
    pd.DataFrame(
        [
            dict(
                video="clip.avi",
                phien="s1",
                split="test",
                camera_id="cam1",
                roi_file="data/roi.json",
                annotations_complete=True,
            )
        ]
    ).to_csv(tmp_path / "data/videos.csv", index=False)
    pd.DataFrame([dict(video="clip.avi", event_id="e1", t_start_s=0, t_end_s=0.4, tang="visible")]).to_csv(
        tmp_path / "data/labels.csv", index=False
    )
    pd.DataFrame(columns=["video", "t_start_s", "t_end_s", "tang"]).to_csv(tmp_path / "data/negatives.csv", index=False)
    return cfg


def packet(t, box=(0.2, 0.2, 0.5, 0.8), label="person", confidence=0.9):
    return dict(
        fsm_observed_ms=t * 1000,
        box_space="normalized_xyxy",
        tracked=[dict(track_id="native-1", label=label, box=box, confidence=confidence)],
    )


@pytest.mark.parametrize("label,confidence", [("person", 0.9), ("car", 0.99), ("person", 0.1)])
def test_native_rule_equivalence(cfg, label, confidence):
    adapter = ProductionAdapter(cfg, [[0, 0], [1, 0], [1, 1], [0, 1]], 100, 100, {0: "person"})
    engine = RuleEngine()
    for t in (0, 0.03, 0.11, 0.3, 0.6):
        sample = packet(t, label=label, confidence=confidence)
        actual = adapter.process(sample)["new_violations"]
        expected = engine.process(
            "benchmark", adapter.config, adapter.zones, [Track("native-1", label, (0.2, 0.2, 0.5, 0.8), confidence)], t
        )
        assert [r["trackId"] for r in actual] == [r.track_id for r in expected]
    assert len(engine.states) == (1 if label == "person" and confidence > 0.45 else 0)


def test_timestamp_gap_and_outside_reset(cfg):
    cfg["production"]["policy"]["params"]["duration"] = 2
    a = ProductionAdapter(cfg, [[0, 0], [0.8, 0], [0.8, 1], [0, 1]], 100, 100, {0: "person"})
    for t in (0, 1, 4):
        assert not a.process(packet(t))["new_violations"]
    assert not a.process(packet(5, box=(0.9, 0.2, 1, 0.8)))["new_violations"]
    assert not a.process(packet(6))["new_violations"]
    assert a.process(packet(8))["new_violations"]
    with pytest.raises(ValueError, match="strictly increasing"):
        a.process(packet(7))
    assert a.process({**packet(9), "stale": True}) is None


def test_fps_zero_and_high_values():
    for fps in (0, 29.97, 60, 240):
        assert CameraInput(id="cam", name="cam", source_kind="demo", fps=fps).fps == fps
    for fps in (-1, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            CameraInput(id="cam", name="cam", source_kind="demo", fps=fps)


def test_migration_preserves_history(tmp_path):
    db = Database("sqlite:///" + str(tmp_path / "old.db"))
    with db.session() as s:
        s.add(Camera(id="cam", name="cam", source_kind="file", fps=5, version=1))
        s.add(ModuleConfig(camera_id="cam", module="intrusion", test_mode=True, version=1))
        s.add(
            Event(
                id="old",
                start=1,
                dedup_key="old",
                camera_id="cam",
                camera_name="cam",
                module="intrusion",
                event_type="intrusion",
                is_test=True,
                config_version=1,
            )
        )
    db.migrate_source_policy()
    db.migrate_source_policy()
    with db.session() as s:
        assert s.get(Camera, "cam").fps == 0 and s.get(Camera, "cam").version == 2
        assert not s.get(ModuleConfig, ("cam", "intrusion")).test_mode
        assert s.get(Event, "old").is_test
    db.engine.dispose()


def test_metrics_match_duplicates_and_misses():
    lab = pd.DataFrame([["v", "a", 1, 3], ["v", "b", 8, 9]], columns=["video", "event_id", "t_start_s", "t_end_s"])
    alerts = pd.DataFrame([["v", 2], ["v", 2.5], ["v", 20]], columns=["video", "t_alert_s"])
    m = match(lab, alerts, 0)
    assert (m["TP"], m["DUP"], m["FA"], m["FN"]) == (1, 1, 1, 1)
    assert scores(m, 1)["precision_strict"] == pytest.approx(1 / 3)


def test_hook_auto_fps_and_health(cfg, tmp_path):
    logger = FrameLogger(tmp_path / "hooks", "cam1", {"manifest_id": "test"})
    for i in range(8):
        logger.frame(
            dict(
                tw=100 + i / 30,
                processing_started_monotonic_s=1 + i / 30,
                ti=2,
                target_fps=0,
                source_sequence=i + 1,
                skipped_frames=0,
                cadence={"source_fps": 30, "capture_fps": 30},
            )
        )
    assert logger.close()
    frame = summarize_hook(cfg)
    assert frame.iloc[0].f_eff == pytest.approx(30)
    assert frame.iloc[0].log_health_status == "COMPLETE"
    assert frame.iloc[0].fps_mode == "source"
    assert pd.isna(frame.iloc[0].drop_rate)
    second = FrameLogger(tmp_path / "hooks", "cam2", {"manifest_id": "test"}, capacity=1)
    for _ in range(20000):
        second.frame({"tw": 1})
    assert second.q.qsize() <= 1 and second.dropped > 0
    second.close()


def test_readonly_export_collect(cfg, tmp_path, monkeypatch):
    cfg["project"]["data_kind"] = "UNLABELLED"
    for name in ("videos", "labels", "negatives"):
        (tmp_path / f"data/{name}.csv").unlink()
    vault = Vault(tmp_path)
    db = Database("sqlite:///" + str(tmp_path / "monitoring.db"))
    with db.session() as s:
        s.add(
            VideoAsset(
                id="v1",
                name="clip.avi",
                path_secret=vault.encrypt(str(tmp_path / "clip.avi")),
                duration=0.5,
                fps=30,
                width=96,
                height=64,
            )
        )
        s.add(
            Camera(
                id="cam1",
                name="cam",
                source_kind="file",
                main_secret=vault.encrypt(json.dumps({"video_id": "v1", "loop": False})),
                zones=[{"id": "z", "kind": "polygon", "points": [[0, 0], [1, 0], [1, 1], [0, 1]]}],
            )
        )
        s.add(
            ModuleConfig(camera_id="cam1", module="intrusion", enabled=True, test_mode=False, zone_ids=["z"], params={})
        )
        s.add(
            Event(
                id="actual",
                dedup_key="actual",
                camera_id="cam1",
                camera_name="cam",
                module="intrusion",
                event_type="intrusion",
                config_version=1,
                start=90,
                details={
                    "confirmed_epoch_s": 100,
                    "source": "file",
                    "video_position": 0.2,
                    "video_generation": 0,
                    "camera_version": 1,
                    "zone_id": "z",
                },
            )
        )
        s.add(
            Event(
                id="test",
                start=100,
                dedup_key="test",
                camera_id="cam1",
                camera_name="cam",
                module="intrusion",
                event_type="intrusion",
                config_version=1,
                is_test=True,
                details={"confirmed_epoch_s": 100},
            )
        )
    prepare(cfg)
    rows = collect_db(cfg, "1970-01-01T00:01:39Z", "1970-01-01T00:01:41Z")
    assert list(rows.id) == ["actual"]
    from mai_bench.native import readonly

    conn = readonly(cfg)
    with pytest.raises(Exception, match="readonly"):
        conn.execute("DELETE FROM events")
    conn.close()
    db.engine.dispose()
    with pytest.raises(FileExistsError):
        prepare(cfg)
    # A fully observed, independently labelled fixture may be scored; a partial
    # recording must fail even when complete_playback was manually asserted.
    from mai_bench import check
    from mai_bench.native import export_cadence, live_latency
    from mai_bench.provenance import manifest

    monkeypatch.setattr(check, "validate", lambda cfg: validate(cfg, require_receipt=False))
    cfg["production"]["baseline_origin"] = "CAMERA_EXPORT"
    cfg["project"]["data_kind"] = "EMPIRICAL"
    cfg["live"]["complete_playback"] = True
    table = pd.read_csv(tmp_path / "data/videos.csv")
    table["annotations_complete"] = True
    table.to_csv(tmp_path / "data/videos.csv", index=False)
    pd.DataFrame(
        [{"video": table.iloc[0].video, "event_id": "manual-1", "t_start_s": 0, "t_end_s": 0.4, "tang": "visible"}]
    ).to_csv(tmp_path / "data/labels.csv", index=False)
    logger = FrameLogger(tmp_path / "hooks", "cam1", manifest(cfg, "runtime"))
    for i in range(15):
        logger.frame(
            {
                "tw": 100 + i / 30,
                "ti": 1,
                "target_fps": 0,
                "source_kind": "file",
                "t_video_s": i / 30,
                "generation": 0,
                "source_frame_index": i,
                "source_sequence": i + 1,
                "capture_monotonic_s": 1 + i / 30,
                "processing_started_monotonic_s": 1 + i / 30 + 0.001,
                "stale": False,
            }
        )
    assert logger.close()
    latency = live_latency(cfg, rows)
    assert list(latency.kind) == ["TP"]
    assert latency.iloc[0].rule_confirmation_latency_s == pytest.approx(0.2)
    export_cadence(cfg, 99, 101)
    cadence_file = pd.read_csv(tmp_path / "data/videos.csv").iloc[0].cadence_csv
    assert list(pd.read_csv(cadence_file).source_frame_index) == list(range(15))
    cohort = tmp_path / "runs/test/live/cohort.json"
    cohort.write_text(json.dumps({"since": 99, "until": 100.1}))
    with pytest.raises(ValueError, match="complete, non-loop"):
        live_latency(cfg, rows)


def test_native_onnx_replay_and_report(cfg, monkeypatch):
    # Synthetic routing test only. The real CUDA smoke run is separate, with no invented GT.
    from mai_bench import check, replay, report, rules

    import ai_monitoring.inference as inference

    monkeypatch.setattr(check, "validate", lambda cfg: validate(cfg, require_receipt=False))
    monkeypatch.setattr(report, "validate", lambda cfg: validate(cfg, require_receipt=False))

    class Detector:
        info = {"test_double": True}

        def __init__(self, *args):
            pass

        def detect(self, image, needed):
            return [Track("", "person", (0.2, 0.2, 0.5, 0.8), 0.9)]

    monkeypatch.setattr(inference, "OnnxDetectors", Detector)
    replay.run(cfg)
    rules.run(cfg)
    result = report.run(cfg)
    native = next(r for r in result["event_results"] if r["policy"] == "AI_MONITORING_DECLARED")
    assert native["TP"] == 1 and native["FN"] == 0
    assert result["publication_status"] == "SYNTHETIC / NOT FOR PUBLICATION"


def test_annotation_and_split_validation(cfg):
    cfg["project"]["data_kind"] = "EMPIRICAL"
    file = Path(cfg["_base"]) / "data/videos.csv"
    table = pd.read_csv(file)
    table["annotations_complete"] = False
    table.to_csv(file, index=False)
    with pytest.raises(ValueError, match="complete adjudicated"):
        validate(cfg, require_receipt=False)

    table["annotations_complete"] = True
    second = table.iloc[0].copy()
    second["video"] = "another.avi"
    second["split"] = "val"
    pd.concat([table, pd.DataFrame([second])]).to_csv(file, index=False)
    with pytest.raises(ValueError, match="Session leakage"):
        validate(cfg, require_receipt=False)


def test_all_target_matches_native_for_people_and_vehicles(cfg):
    cfg["production"]["policy"]["params"].update(target="all", duration=1)
    for label in ("person", "motorcycle", "car", "bus", "truck"):
        adapter = ProductionAdapter(cfg, [[0, 0], [1, 0], [1, 1], [0, 1]], 100, 100, {0: label})
        assert not adapter.process(packet(0, label=label))["new_violations"]
        assert not adapter.process(packet(0.999, label=label))["new_violations"]
        assert len(adapter.process(packet(1, label=label))["new_violations"]) == 1


def test_simultaneous_independent_objects_may_share_annotation_times(cfg):
    path = Path(cfg["_base"]) / "data/labels.csv"
    first = pd.read_csv(path)
    second = first.copy()
    second["event_id"] = "different-object"
    pd.concat([first, second]).to_csv(path, index=False)
    assert validate(cfg, require_receipt=False)["label_count"] == 2


def test_cache_drift_rejected(cfg):
    import gzip

    row = pd.read_csv(Path(cfg["_base"]) / "data/videos.csv").iloc[0].to_dict()
    path = det_path(cfg, row["video"])
    with gzip.open(path, "wt", encoding="utf-8") as handle:
        handle.write(json.dumps({"meta": {"input_fingerprint": replay_fingerprint(cfg, row)}}) + "\n")
    verify_cache(cfg, row)
    cfg["production"]["policy"]["params"]["duration"] = 9
    with pytest.raises(ValueError, match="provenance changed"):
        verify_cache(cfg, row)
