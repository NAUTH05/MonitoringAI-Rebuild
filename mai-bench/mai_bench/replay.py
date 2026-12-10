"""ONNX + native centroid tracker replay, retaining original video PTS."""

from __future__ import annotations

import gzip
import json
import math
import time

import cv2
import pandas as pd

from .common import det_path, p, videos
from .fsm import load_roi_json
from .production import ProductionAdapter, camera_policy, modules, settings_for
from .provenance import replay_fingerprint, write_manifest


def run(cfg, only=None, force=False):
    from .check import validate

    validate(cfg)
    modules(cfg)
    from ai_monitoring.inference import CentroidTracker, OnnxDetectors, associate_riders
    from ai_monitoring.modules import REGISTRY

    names = {0: "person", 1: "bicycle", 2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}
    classes = {v: k for k, v in names.items()}

    profile = settings_for(cfg)
    detector = OnnxDetectors(profile.detector_config, profile.provider)
    mode = cfg.get("replay", {}).get("mode", "source_native_offline")
    if mode not in {"source_native_offline", "fixed_cadence_offline", "observed_cadence"}:
        raise ValueError("Unknown replay mode")
    provenance = write_manifest(cfg, "replay", {"cadence_mode": mode, "live_throughput": "NOT MEASURED"})
    selected = videos(cfg)
    if only:
        selected = selected[selected.video.isin(only)]
        if set(only) != set(selected.video):
            raise ValueError("Unknown video")
    for row in selected.to_dict("records"):
        video, target = row["video"], det_path(cfg, row["video"])
        if target.exists() and not force:
            raise FileExistsError("Cache exists; use a new run or --force")
        cap = cv2.VideoCapture(str(p(cfg, cfg["data"]["videos_dir"]) / video), cv2.CAP_FFMPEG)
        if not cap.isOpened():
            raise ValueError("Cannot decode " + video)
        fps, width, height = cap.get(cv2.CAP_PROP_FPS), int(cap.get(3)), int(cap.get(4))
        rate = float(camera_policy(cfg, row).get("processingFps", profile.processing_fps))
        if mode == "fixed_cadence_offline" and rate <= 0:
            raise ValueError("Fixed cadence needs explicit positive processingFps")
        roi = load_roi_json(str(p(cfg, row["roi_file"])))
        adapter = ProductionAdapter(cfg, roi, width, height, names, row)
        needed = REGISTRY["intrusion"].required_labels(adapter.params)
        tracker = CentroidTracker()
        identity = {}
        cadence = None
        if mode == "observed_cadence":
            cadence = pd.read_csv(p(cfg, row["cadence_csv"]))
            for field in ("source_frame_index", "t_video_s", "capture_monotonic_s", "source_sequence"):
                values = cadence[field].astype(float)
                if (
                    not all(math.isfinite(v) for v in values)
                    or not values.is_monotonic_increasing
                    or values.duplicated().any()
                ):
                    raise ValueError("Invalid measured cadence: " + field)
        duration = cap.get(cv2.CAP_PROP_FRAME_COUNT) / fps if fps > 0 else None
        limit = cfg.get("replay", {}).get("max_seconds")
        meta = {
            "schema_version": 2,
            "adapter": "AI_MONITORING_ONNX",
            "video": video,
            "camera_id": row["camera_id"],
            "w": width,
            "h": height,
            "fps_src": fps,
            "processing_fps_limit": rate,
            "f": rate if rate > 0 else fps,
            "mode": mode,
            "class_names": names,
            "effective_config": adapter.effective_config,
            "manifest_id": provenance["manifest_id"],
            "input_fingerprint": replay_fingerprint(cfg, row),
            "model_info": detector.info,
            "data_kind": cfg["project"]["data_kind"],
            "duration_s": min(duration, float(limit)) if limit is not None else duration,
        }
        tmp = target.with_name(target.name + ".part")
        next_t, index, processed, last_pts = 0.0, -1, 0, -1.0
        requests = iter(cadence.to_dict("records")) if cadence is not None else None
        try:
            with gzip.open(tmp, "wt", encoding="utf-8") as handle:
                handle.write(json.dumps({"meta": meta}) + "\n")
                while True:
                    mapped = next(requests, None) if requests is not None else None
                    if requests is not None and mapped is None:
                        break
                    if mapped is not None:
                        cap.set(cv2.CAP_PROP_POS_FRAMES, int(mapped["source_frame_index"]))
                    ok, image = cap.read()
                    if not ok:
                        break
                    index = int(mapped["source_frame_index"]) if mapped is not None else index + 1
                    pts = float(mapped["t_video_s"]) if mapped is not None else cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
                    if not math.isfinite(pts) or pts < 0 or pts <= last_pts:
                        if fps <= 0 or mapped is not None:
                            raise ValueError("No monotonic presentation timestamps")
                        pts = index / fps
                    last_pts = pts
                    if limit is not None and pts >= float(limit):
                        break
                    if mode == "fixed_cadence_offline":
                        if pts + 1e-8 < next_t:
                            continue
                        while next_t <= pts + 1e-8:
                            next_t += 1 / rate
                    stale = str(mapped.get("stale", False)).lower() in {"true", "1"} if mapped else False
                    observed = float(mapped["capture_monotonic_s"]) if mapped else pts
                    packet = {
                        "k": processed,
                        "t": pts,
                        "box_space": "normalized_xyxy",
                        "source_frame_index": index,
                        "source_sequence": int(mapped["source_sequence"]) if mapped else index + 1,
                        "fsm_observed_ms": observed * 1000,
                        "stale": stale,
                        "tracked": [],
                        "processing_started_epoch_s": time.time(),
                    }
                    before = time.perf_counter()
                    if not stale:
                        tracks = associate_riders(tracker.update(detector.detect(image, needed), observed))
                        for track in tracks:
                            if track.label not in needed:
                                continue
                            identity.setdefault(track.id, len(identity) + 1)
                            packet["tracked"].append(
                                {
                                    "track_id": identity[track.id],
                                    "native_track_id": track.id,
                                    "label": track.label,
                                    "class_id": classes[track.label],
                                    "box": list(track.box),
                                    "confidence": track.confidence,
                                    "attributes": track.attributes,
                                }
                            )
                    packet["ti"] = (time.perf_counter() - before) * 1000
                    packet["production_result"] = adapter.process(packet)
                    packet["processing_ended_epoch_s"] = time.time()
                    packet["tr"] = [
                        [
                            d["track_id"],
                            *(v * (width if i % 2 == 0 else height) for i, v in enumerate(d["box"])),
                            d["confidence"],
                        ]
                        for d in packet["tracked"]
                    ]
                    handle.write(json.dumps(packet) + "\n")
                    processed += 1
        finally:
            cap.release()
        tmp.replace(target)
        print(f"[replay] {video}: {processed} observations; {mode}; live FPS not measured")
