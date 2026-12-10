"""Adapter to AI_Monitoring's actual RuleEngine and Intrusion implementation."""

from __future__ import annotations

import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

from .common import p
from .provenance import repo_root


def modules(cfg):
    root = repo_root(cfg)
    sys.path.insert(0, str(root))
    import ai_monitoring

    if Path(ai_monitoring.__file__).resolve().parents[1] != root:
        raise RuntimeError("A different AI_Monitoring checkout is imported")
    from ai_monitoring.core.rules import RuleEngine
    from ai_monitoring.modules.intrusion import Params

    return RuleEngine, Params


@dataclass
class RuntimeProfile:
    detector_config: str
    provider: str
    processing_fps: float = 0


def settings_for(cfg):
    production = cfg["production"]
    return RuntimeProfile(
        str(p(cfg, production["detector_config"]).resolve()),
        production.get("provider", "CUDAExecutionProvider"),
        float(production.get("policy", {}).get("processingFps", 0)),
    )


def camera_policy(cfg, row=None):
    options = dict(cfg["production"]["policy"])
    if row and row.get("camera_config_file") and str(row["camera_config_file"]) != "nan":
        exported = json.loads(p(cfg, row["camera_config_file"]).read_text(encoding="utf-8"))
        options.update(exported["intrusion_config"])
    return options


def baseline_label(cfg, rows):
    if cfg["production"].get("baseline_origin") != "CAMERA_EXPORT":
        return "AI_MONITORING_DECLARED"
    from .provenance import source_hashes

    for row in rows:
        name = row.get("camera_config_file")
        if not name or str(name) == "nan":
            raise ValueError("Every video needs a camera export")
        export = json.loads(p(cfg, name).read_text(encoding="utf-8"))
        if (
            export.get("camera_id") != row["camera_id"]
            or export.get("origin") != "AI_MONITORING_CAMERA_EXPORT"
            or export.get("source_hashes") != source_hashes(repo_root(cfg))
            or not export.get("source_mapping_verified")
        ):
            raise ValueError("Camera export or source mapping differs from active source")
        from .provenance import sha256

        if export.get("video_sha256") != sha256(p(cfg, cfg["data"]["videos_dir"]) / row["video"]):
            raise ValueError("Exported video content changed")
    return "AI_MONITORING_EXPORTED"


class ProductionAdapter:
    def __init__(self, cfg, roi, width, height, names, row=None):
        Engine, Params = modules(cfg)
        self.params = Params(**camera_policy(cfg, row).get("params", {})).model_dump()
        self.config = SimpleNamespace(
            module="intrusion",
            enabled=True,
            test_mode=False,
            params=self.params,
            zone_ids=["benchmark-roi"],
            schedule=[],
            version=1,
        )
        self.zones = [{"id": "benchmark-roi", "kind": "polygon", "points": roi}]
        self.engine = Engine()
        self.camera_id = str((row or {}).get("camera_id", "benchmark"))
        self.width, self.height = width, height
        self.names = {int(k): v for k, v in names.items()}
        self.last_time = None

    @property
    def effective_config(self):
        return {
            "profile": "AI_MONITORING_NATIVE",
            "params": self.params,
            "geometry": "normalized_bottom_center",
            "max_gap_s": self.engine.max_gap,
            "schedule": "all_video_times",
            "rule": "ai_monitoring.core.rules.RuleEngine",
        }

    def process(self, packet):
        if packet.get("stale") or packet.get("skipped"):
            return None
        now = float(packet["fsm_observed_ms"]) / 1000
        if not math.isfinite(now) or (self.last_time is not None and now <= self.last_time):
            raise ValueError("FSM timestamps must be finite and strictly increasing")
        self.last_time = now
        from ai_monitoring.core.types import Track

        tracks = []
        for record in packet["tracked"]:
            box = record["box"]
            if packet.get("box_space") != "normalized_xyxy":
                box = [v / (self.width if i % 2 == 0 else self.height) for i, v in enumerate(box)]
            label = record.get("label") or self.names[int(record["class_id"])]
            tracks.append(
                Track(
                    str(record["track_id"]),
                    label,
                    tuple(box),
                    float(record["confidence"]),
                    attributes=record.get("attributes", {}),
                )
            )
        signals = self.engine.process(self.camera_id, self.config, self.zones, tracks, now)
        return {
            "new_violations": [
                {"trackId": s.track_id, "zone_id": s.zone_id, "entered_s": s.start, "confirmed_s": now} for s in signals
            ]
        }
