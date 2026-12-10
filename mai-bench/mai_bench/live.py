"""Read-only cohort collection. Telegram rates retain delivery denominators."""

from __future__ import annotations

import numpy as np
import pandas as pd

from .common import out_dir, p, read_jsonl_gz


def _read_hook(root, since=None, until=None):
    frames = []
    events = []
    health = []
    for file in sorted(root.glob("*.jsonl.gz")):
        provenance = None
        for rec in read_jsonl_gz(file):
            rec["_log_session"] = file.name
            if rec.get("type") == "run_header":
                provenance = rec.get("provenance")
                continue
            rec["_provenance"] = provenance
            if rec.get("type") == "logger_health":
                health.append(rec)
                continue
            if since is not None and rec.get("tw", 0) < since or until is not None and rec.get("tw", 0) > until:
                continue
            if rec["type"] == "frame":
                frames.append(rec)
            elif rec["type"] == "event":
                events.append(rec)
    return frames, events, health


def frame_timing(tw, f):
    values = np.asarray(tw, float)
    if len(values) < 2:
        return {"frames": len(values), "measurement_status": "INSUFFICIENT_LOGS"}
    if not np.isfinite(values).all() or np.any(np.diff(values) <= 0):
        raise ValueError("Duplicate/reversed frame timestamps")
    dt = np.diff(values)
    fps = (len(values) - 1) / (values[-1] - values[0])
    # A manual processing ceiling is not acquisition cadence; never infer drops from it.
    return {
        "frames": len(values),
        "duration_s": values[-1] - values[0],
        "f_eff": fps,
        "drop_rate": None,
        "jitter_ms": None,
        "processing_interval_std_ms": float(np.std(dt) * 1000),
        "measurement_status": "MEASURED",
    }


def summarize_hook(cfg, since=None, until=None, tag=""):
    root = p(cfg, cfg["live"]["hook_log_dir"])
    rows = []
    for cam in sorted(root.iterdir() if root.exists() else []):
        if not cam.is_dir():
            continue
        frames, events, health = _read_hook(cam, since, until)
        if not frames:
            continue
        if any(r.get("schema_version") != 2 for r in frames) and cfg["project"].get("data_kind") != "SYNTHETIC":
            raise ValueError("Unversioned live logs cannot support scientific measurements")
        for session_id in sorted({r["_log_session"] for r in frames}):
            samples = [r for r in frames if r["_log_session"] == session_id]
            if cfg["project"]["data_kind"] != "SYNTHETIC":
                from .provenance import benchmark_hashes, repo_root, source_hashes

                header = samples[0].get("_provenance") or {}
                if (
                    header.get("source_hashes") != source_hashes(repo_root(cfg))
                    or header.get("benchmark_source_hashes") != benchmark_hashes()
                ):
                    raise ValueError("Live hook provenance differs from active source; retain the matching checkout")
            closes = [r for r in health if r["_log_session"] == session_id]
            fps = samples[0].get("target_fps", cfg["fsm"]["f"])
            if any(r.get("target_fps", fps) != fps for r in samples):
                raise ValueError("Split sessions when camera FPS changes")
            monotonic = all(r.get("processing_started_monotonic_s") is not None for r in samples)
            times = [
                r["processing_started_monotonic_s"] if monotonic else r.get("processing_started_epoch_s", r["tw"])
                for r in samples
            ]
            ti = [r["ti"] for r in samples]
            rows.append(
                {
                    "camera_id": samples[0].get("camera_id", cam.name),
                    "log_session": session_id,
                    "tag": tag,
                    **frame_timing(times, fps),
                    "clock_basis": "MONOTONIC" if monotonic else "EPOCH_REQUIRES_STABILITY_CHECK",
                    "target_fps": fps,
                    "t_inf_p50_ms": float(np.percentile(ti, 50)),
                    "t_inf_p95_ms": float(np.percentile(ti, 95)),
                    "events_hook": sum(r["_log_session"] == session_id for r in events),
                    "dropped_log_records": sum(r.get("dropped", 0) for r in closes),
                    "log_health_status": "COMPLETE"
                    if len(closes) == 1 and not closes[0].get("write_errors") and not closes[0].get("dropped")
                    else "INCOMPLETE",
                    "source_fps": samples[-1].get("cadence", {}).get("source_fps"),
                    "capture_fps": samples[-1].get("cadence", {}).get("capture_fps"),
                    "fps_mode": "source" if fps == 0 else "limit",
                    "capture_skipped_frames": max(r.get("skipped_frames", 0) for r in samples)
                    - min(r.get("skipped_frames", 0) for r in samples),
                    "capture_to_processing_p95_ms": float(
                        np.percentile(
                            [
                                max(0, (r["processing_started_monotonic_s"] - r["capture_monotonic_s"]) * 1000)
                                for r in samples
                                if r.get("capture_monotonic_s") is not None
                            ],
                            95,
                        )
                    )
                    if all(r.get("capture_monotonic_s") is not None for r in samples)
                    else None,
                }
            )
    result = pd.DataFrame(rows)
    result.to_csv(out_dir(cfg, "live") / f"frames_summary{('_' + tag) if tag else ''}.csv", index=False)
    from .provenance import write_manifest

    write_manifest(cfg, "live", {"log_completeness": [r["log_health_status"] for r in rows]})
    return result


def load_events_csv(path):
    return pd.read_csv(path)


# Public adapters target AI_Monitoring; the old PostgreSQL schema is archived upstream.
