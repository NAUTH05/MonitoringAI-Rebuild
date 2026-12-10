"""AI_Monitoring SQLite adapters. Never initialize or mutate the production DB."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing

import pandas as pd

from .common import labels, out_dir, p, videos
from .provenance import repo_root, sha256, source_hashes, write_manifest


def readonly(cfg):
    path = p(cfg, cfg["live"]["database"]).resolve()
    connection = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only=ON")
    return connection


def prepare(cfg, camera_ids=None, session="session-01", split="exploratory", zone_id=None):
    """Export one physical ROI per file camera; empty labels stay UNLABELLED."""
    from cryptography.fernet import Fernet

    from .fsm import load_roi_json

    if cfg["project"]["data_kind"] != "UNLABELLED":
        raise ValueError("Prepare requires UNLABELLED; adjudicate annotations separately")
    destinations = [p(cfg, cfg["data"][k]) for k in ("videos_csv", "labels_csv", "negatives_csv")]
    if any(file.exists() for file in destinations):
        raise FileExistsError("Dataset exists. Use another config/data directory to preserve annotations")
    decryptor = Fernet(p(cfg, cfg["live"]["secret_key"]).read_bytes())

    def decrypt(value):
        return decryptor.decrypt(value.encode()).decode()

    rows, exports = [], []
    with closing(readonly(cfg)) as db:
        cameras = [dict(r) for r in db.execute("SELECT * FROM cameras WHERE source_kind='file'")]
        if camera_ids:
            cameras = [c for c in cameras if c["id"] in camera_ids]
            if {c["id"] for c in cameras} != set(camera_ids):
                raise ValueError("Unknown file camera selection")
        else:
            cameras = [c for c in cameras if c["enabled"]]
        for camera in cameras:
            config = db.execute(
                "SELECT * FROM module_configs WHERE camera_id=? AND module='intrusion'", (camera["id"],)
            ).fetchone()
            if not config or not config["enabled"] or config["test_mode"] or not camera["enabled"]:
                raise ValueError(f"Enable production intrusion for camera {camera['id']} before export")
            config = dict(config)
            if json.loads(config["schedule"]):
                raise ValueError("Use an all-day intrusion schedule for reproducible file-video benchmarking")
            selected = json.loads(config["zone_ids"])
            zones = [z for z in json.loads(camera["zones"]) if z["id"] in selected and z["kind"] == "polygon"]
            if zone_id:
                zones = [z for z in zones if z["id"] == zone_id]
            if len(zones) != 1 or len(selected) != 1:
                raise ValueError("Benchmark requires exactly one active intrusion polygon per camera")
            source = json.loads(decrypt(camera["main_secret"]))
            asset = db.execute("SELECT * FROM video_assets WHERE id=?", (source["video_id"],)).fetchone()
            video = p(cfg, decrypt(asset["path_secret"])).resolve()
            if not video.is_file():
                raise ValueError("Source video no longer exists")
            token = hashlib.sha256(camera["id"].encode()).hexdigest()[:16]
            roi = destinations[0].parent / f"{token}-roi.json"
            export = destinations[0].parent / f"{token}-camera.json"
            exports.append((roi, zones[0]["points"]))
            exports.append(
                (
                    export,
                    {
                        "origin": "AI_MONITORING_CAMERA_EXPORT",
                        "camera_id": camera["id"],
                        "source_hashes": source_hashes(repo_root(cfg)),
                        "source_mapping_verified": True,
                        "video_sha256": sha256(video),
                        "video_id": source["video_id"],
                        "file_loop": source.get("loop", False),
                        "camera_version": camera["version"],
                        "module_version": config["version"],
                        "zone_id": zones[0]["id"],
                        "schedule": [],
                        "intrusion_config": {"processingFps": camera["fps"], "params": json.loads(config["params"])},
                    },
                )
            )
            rows.append(
                {
                    "video": str(video),
                    "phien": session,
                    "split": split,
                    "camera_id": camera["id"],
                    "roi_file": str(roi.resolve()),
                    "camera_config_file": str(export.resolve()),
                    "annotations_complete": False,
                }
            )
    if not rows:
        raise ValueError("No enabled production file cameras. Add a video, ROI and enable intrusion first")
    if len({r["video"] for r in rows}) != len(rows):
        raise ValueError("Use distinct source videos per dataset row; duplicate cameras belong in scalability trials")
    for file, content in exports:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps(content, ensure_ascii=False, indent=2), encoding="utf-8")
        if file.name.endswith("-roi.json"):
            load_roi_json(str(file))
    for file in destinations:
        file.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(destinations[0], index=False)
    pd.DataFrame(columns=["video", "event_id", "t_start_s", "t_end_s", "tang"]).to_csv(destinations[1], index=False)
    pd.DataFrame(columns=["video", "t_start_s", "t_end_s", "tang"]).to_csv(destinations[2], index=False)
    print(f"[prepare] {len(rows)} video; UNLABELLED. No ground truth inferred from AI output.")


def collect_db(cfg, since, until):
    a, b = pd.Timestamp(since), pd.Timestamp(until)
    if a.tzinfo is None or b.tzinfo is None or b <= a:
        raise ValueError("Explicit timezone and increasing bounded collection interval required")
    table = videos(cfg)
    cameras = list(cfg["live"].get("camera_ids") or table.camera_id.unique())
    if not cameras:
        raise ValueError("Explicit camera cohort required")
    with closing(readonly(cfg)) as db:
        records = []
        # start is ROI entry, not insertion time; filter by actual confirmation clock.
        for row in db.execute("SELECT * FROM events WHERE module=? AND is_test=0", ("intrusion",)):
            event = dict(row)
            detail = json.loads(event["details"])
            confirmed = detail.get("confirmed_epoch_s")
            if event["camera_id"] not in cameras or confirmed is None or not a.timestamp() <= confirmed < b.timestamp():
                continue
            event.update(
                timestamp=pd.Timestamp(event["start"], unit="s", tz="UTC"),
                video_position=detail.get("video_position"),
                generation=detail.get("video_generation"),
                confirmed_epoch_s=confirmed,
                source=detail.get("source"),
                persisted=True,
            )
            records.append(event)
        event_columns = [
            "id",
            "camera_id",
            "start",
            "timestamp",
            "video_position",
            "generation",
            "confirmed_epoch_s",
            "source",
            "persisted",
            "details",
            "config_version",
            "image",
        ]
        events = pd.DataFrame(records, columns=event_columns)
        ids = set(events.id)
        delivery_columns = [
            "id",
            "event_id",
            "status",
            "photo_status",
            "video_status",
            "attempts",
            "created_at",
            "error",
            "photo_sent_at",
            "video_sent_at",
            "photo_request_ms",
            "video_request_ms",
            "photo_request_started_at",
            "video_request_started_at",
        ]
        deliveries = pd.DataFrame(
            [dict(r) for r in db.execute("SELECT * FROM telegram_deliveries") if r["event_id"] in ids],
            columns=delivery_columns,
        )
        clips = {r["event_id"]: dict(r) for r in db.execute("SELECT * FROM evidence_clips") if r["event_id"] in ids}
    directory = out_dir(cfg, "live")
    events.to_csv(directory / "events_db.csv", index=False)
    (directory / "cohort.json").write_text(
        json.dumps({"since": a.timestamp(), "until": b.timestamp(), "camera_ids": cameras}), encoding="utf-8"
    )
    deliveries.to_csv(directory / "deliveries_db.csv", index=False)
    summary = {
        "status": "MEASURED" if len(deliveries) else "NOT MEASURED",
        "delivery_denominator": len(deliveries),
        "denominator_definition": "one stored event/bot/chat delivery",
        "photo_sent": int((deliveries.photo_status == "sent").sum()),
        "video_sent": int((deliveries.video_status == "sent").sum()),
        "photo_pending": int((deliveries.photo_status == "pending").sum()),
        "video_pending": int((deliveries.video_status == "pending").sum()),
        "telegram_latency": "Local Bot API acknowledgment; human receipt NOT MEASURED",
        "human_reading": "NOT MEASURED",
    }
    eligible = deliveries[deliveries.status != "skipped"]
    summary.update(policy_skipped=len(deliveries) - len(eligible), eligible_deliveries=len(eligible))
    for phase in ("photo", "video"):
        summary[phase + "_pending"] = int(eligible[phase + "_status"].isin(["pending", "retry"]).sum())
        summary[phase + "_success_rate"] = (
            float((eligible[phase + "_status"] == "sent").mean()) if len(eligible) else None
        )
        ack = pd.to_numeric(deliveries[phase + "_sent_at"], errors="coerce")
        confirmed = deliveries.event_id.map(events.set_index("id").confirmed_epoch_s)
        values = (ack - confirmed).dropna()
        values = values[values >= 0]
        request = pd.to_numeric(deliveries[phase + "_request_ms"], errors="coerce").dropna()
        for label, measured in (("confirm_to_ack_s", values), ("api_request_ms", request)):
            prefix = phase + "_" + label
            summary[prefix + "_n"] = len(measured)
            summary[prefix + "_p50"] = float(measured.quantile(0.5)) if len(measured) else None
            summary[prefix + "_p95"] = float(measured.quantile(0.95)) if len(measured) else None
    (directory / "delivery_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    evidence = []
    root = p(cfg, cfg["live"]["evidence_root"]).resolve()
    for event in events.to_dict("records"):
        for kind, name in [("IMAGE", event["image"]), ("VIDEO", clips.get(event["id"], {}).get("path", ""))]:
            file = (root / name).resolve() if name else None
            valid = file is not None and file.is_relative_to(root) and file.is_file()
            import cv2

            image_ok = bool(valid and cv2.imread(str(file)) is not None) if kind == "IMAGE" else None
            video_ok = None
            if kind == "VIDEO" and valid:
                cap = cv2.VideoCapture(str(file))
                video_ok = bool(cap.read()[0])
                cap.release()
            evidence.append(
                {
                    "event_id": event["id"],
                    "type": kind,
                    "storage_status": "PRESENT" if valid else "MISSING",
                    "sha256": sha256(file) if valid else None,
                    "bytes": file.stat().st_size if valid else 0,
                    "file_exists": valid,
                    "readable": valid,
                    "image_decodable": image_ok,
                    "video_decodable": video_ok,
                }
            )
    pd.DataFrame(
        evidence,
        columns=[
            "event_id",
            "type",
            "storage_status",
            "sha256",
            "bytes",
            "file_exists",
            "readable",
            "image_decodable",
            "video_decodable",
        ],
    ).to_csv(directory / "evidence_db.csv", index=False)
    write_manifest(
        cfg, "collect", {"cohort": {"since": since, "until": until, "camera_ids": cameras}, "delivery_metrics": summary}
    )
    return events


def live_latency(cfg, events):
    """Score exactly one complete non-loop playback cohort, using video PTS."""
    from .metrics import match, scores

    table, lab = videos(cfg), labels(cfg)
    directory = out_dir(cfg, "live")
    if table.camera_id.duplicated().any():
        raise ValueError("Live cohort must map each camera to exactly one video")
    generation = int(cfg["live"].get("generation", 0))
    selected = events[(events.generation == generation) & (events.source == "file")].copy()
    mapping = table.set_index("camera_id").video.to_dict()
    selected["video"] = selected.camera_id.map(mapping)
    selected = selected[selected.video.notna()]
    for row in table.to_dict("records"):
        if row.get("camera_config_file") and str(row["camera_config_file"]) != "nan":
            export = json.loads(p(cfg, row["camera_config_file"]).read_text(encoding="utf-8"))
            for event in selected[selected.camera_id == row["camera_id"]].to_dict("records"):
                details = json.loads(event["details"])
                if (
                    event["config_version"] != export["module_version"]
                    or details.get("camera_version") != export["camera_version"]
                    or details.get("zone_id") != export["zone_id"]
                ):
                    raise ValueError("Live events differ from the exported camera/module/ROI version")
    alerts = pd.DataFrame({"video": selected.video, "t_alert_s": selected.video_position, "alert_id": selected.id})
    alerts.to_csv(directory / "alerts_live.csv", index=False)
    result = {
        "status": "NOT MEASURED",
        "events": len(alerts),
        "generation": generation,
        "rule_latency_basis": "video PTS: confirmation minus independently labelled entry",
        "sensor_e2e": "NOT MEASURED",
        "telegram_e2e": "NOT MEASURED",
    }
    # Explicit full-playback attestation avoids treating an unobserved suffix as FN.
    complete = cfg["live"].get("complete_playback", False)
    latency_rows = []
    if (
        cfg["project"]["data_kind"] == "EMPIRICAL"
        and complete
        and all(table.annotations_complete.astype(str).str.lower() == "true")
    ):
        if cfg["production"].get("baseline_origin") != "CAMERA_EXPORT":
            raise ValueError("Live accuracy requires an exported camera/ROI/config mapping")
        hours = 0
        import cv2

        for video in table.video:
            cap = cv2.VideoCapture(str(p(cfg, cfg["data"]["videos_dir"]) / video))
            hours += cap.get(cv2.CAP_PROP_FRAME_COUNT) / cap.get(cv2.CAP_PROP_FPS) / 3600
            cap.release()
        from .check import validate

        validate(cfg)
        from .live import _read_hook, summarize_hook

        cohort = json.loads((directory / "cohort.json").read_text(encoding="utf-8"))
        summarize_hook(cfg, cohort["since"], cohort["until"])
        for row in table.to_dict("records"):
            frames, _, health = _read_hook(
                p(cfg, cfg["live"]["hook_log_dir"]) / str(row["camera_id"]), cohort["since"], cohort["until"]
            )
            samples = [f for f in frames if f.get("generation") == generation and f.get("source_kind") == "file"]
            times = [f["t_video_s"] for f in samples]
            cap = cv2.VideoCapture(str(p(cfg, cfg["data"]["videos_dir"]) / row["video"]))
            fps = cap.get(cv2.CAP_PROP_FPS)
            duration = cap.get(cv2.CAP_PROP_FRAME_COUNT) / fps
            cap.release()
            sessions = {f["_log_session"] for f in samples}
            closed = [
                h
                for h in health
                if h["_log_session"] in sessions and not h.get("dropped") and not h.get("write_errors")
            ]
            if (
                len(sessions) != 1
                or len(closed) != 1
                or not times
                or times[0] > 0.5
                or times[-1] < duration - 2 / fps
                or any(b <= a for a, b in zip(times, times[1:]))
            ):
                raise ValueError(
                    "Complete live accuracy requires one closed, complete, non-loop video playback with healthy hooks"
                )
        matched = match(lab, alerts, float(cfg["eval"]["delta_s"]))
        result.update(status="MEASURED", **scores(matched, hours))
        latency_rows = [
            {
                "video": m["video"],
                "kind": "TP",
                "event_id": m["event_id"],
                "alert_id": m["alert_id"],
                "rule_confirmation_latency_s": m["t_alert_s"] - m["t_enter_s"],
            }
            for m in matched["matches"]
        ]
    else:
        result["reason"] = "Adjudicated EMPIRICAL labels and live.complete_playback=true required for accuracy"
    from .report import _clean

    (directory / "native_live_results.json").write_text(json.dumps(_clean(result), indent=2), encoding="utf-8")
    latency = pd.DataFrame(
        latency_rows, columns=["video", "kind", "event_id", "alert_id", "rule_confirmation_latency_s"]
    )
    latency.to_csv(directory / "latency.csv", index=False)
    return latency


def export_cadence(cfg, since=None, until=None):
    from .live import _read_hook, summarize_hook

    summarize_hook(cfg, since, until)
    table = videos(cfg)
    generation = int(cfg["live"].get("generation", 0))
    for index, row in table.iterrows():
        frames, _, _ = _read_hook(p(cfg, cfg["live"]["hook_log_dir"]) / str(row.camera_id), since, until)
        frames = [f for f in frames if f.get("generation") == generation and f.get("source_kind") == "file"]
        if not frames or len({f["_log_session"] for f in frames}) != 1:
            raise ValueError("Select exactly one recorded file playback per camera using --since/--until")
        file = out_dir(cfg, "cadence") / (hashlib.sha256(row.video.encode()).hexdigest()[:16] + ".csv")
        fields = ["source_frame_index", "t_video_s", "capture_monotonic_s", "source_sequence", "stale", "generation"]
        pd.DataFrame([{key: f[key] for key in fields} for f in frames]).to_csv(file, index=False)
        table.loc[index, "cadence_csv"] = str(file.resolve())
    table.to_csv(p(cfg, cfg["data"]["videos_csv"]), index=False)
