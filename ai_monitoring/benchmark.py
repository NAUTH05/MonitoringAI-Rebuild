"""Optional MAI-BENCH telemetry; disabled mode imports no scientific packages."""

import json
import logging
import os
import sys
import time
from pathlib import Path


class BenchRecorder:
    def __init__(self, settings=None):
        self.loggers = {}
        self.enabled = os.getenv("MAI_BENCH_ENABLED", "").lower() == "true"
        self.logger_type = None
        self.error = ""
        if self.enabled:
            manifest = json.loads(Path(os.environ["MAI_BENCH_MANIFEST"]).read_text(encoding="utf-8"))
            profile = manifest["effective_benchmark_settings"]
            if settings and (
                settings.detector_model
                or Path(settings.detector_config).resolve() != Path(profile["detector_config"]).resolve()
                or settings.provider != profile["provider"]
            ):
                raise ValueError("MAI-BENCH manifest differs from active detector/provider settings")
            sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mai-bench"))
            from mai_bench.hook import FrameLogger

            self.logger_type = FrameLogger

    def logger(self, camera, signature):
        if not self.enabled:
            return None
        current = self.loggers.get(camera.id)
        if current and current[0] != signature:
            current[1].close()
            current = None
        if not current:
            try:
                current = signature, self.logger_type.from_env(camera.id)
            except Exception as exc:
                self.error = type(exc).__name__ + ": " + str(exc)
                logging.getLogger(__name__).error("MAI-BENCH recording disabled: %s", self.error)
                self.enabled = False
                self.close()
                return None
            self.loggers[camera.id] = current
        return current[1]

    def frame(
        self, camera, signature, frame, tracks, started, started_mono, elapsed_ms, cadence, configs, inference_ms=0
    ):
        logger = self.logger(camera, signature)
        if not logger:
            return
        logger.frame(
            {
                "tw": time.time(),
                "ti": inference_ms,
                "pre_rule_processing_ms": elapsed_ms,
                "target_fps": camera.fps,
                "processing_started_epoch_s": started,
                "processing_started_monotonic_s": started_mono,
                "processing_ended_epoch_s": time.time(),
                "capture_epoch_s": frame.timestamp,
                "capture_monotonic_s": frame.capture_monotonic,
                "source_sequence": frame.sequence,
                "source_frame_index": frame.source_frame_index,
                "t_video_s": frame.position,
                "generation": frame.generation,
                "source_kind": camera.source_kind,
                "skipped_frames": cadence.get("skipped_frames", 0),
                "cadence": cadence,
                "tracked": [
                    {
                        "track_id": t.id,
                        "label": t.label,
                        "box": list(t.box),
                        "confidence": t.confidence,
                        "attributes": t.attributes,
                    }
                    for t in tracks
                ],
                "zones": camera.zones,
                "camera_version": camera.version,
                "modules": [
                    {
                        "module": c.module,
                        "params": c.params,
                        "zone_ids": c.zone_ids,
                        "test_mode": c.test_mode,
                        "version": c.version,
                    }
                    for c in configs
                ],
                "stale": False,
            }
        )

    def event(self, camera_id, event_id, frame, persisted, confirmed):
        current = self.loggers.get(camera_id)
        if current:
            current[1].put(
                {
                    "type": "event",
                    "tw": time.time(),
                    "ai_event_id": event_id,
                    "backend_event_id": event_id,
                    "confirmed_epoch_s": confirmed,
                    "persisted_epoch_s": persisted,
                    "source_sequence": frame.sequence,
                    "t_video_s": frame.position,
                    "generation": frame.generation,
                }
            )

    def close_camera(self, camera_id):
        current = self.loggers.pop(camera_id, None)
        if current:
            current[1].close()

    def close(self):
        for camera_id in list(self.loggers):
            self.close_camera(camera_id)
