"""Study preparation and honest accuracy gating for the frozen all-intrusion, one-second protocol."""

# ruff: noqa: E402
import argparse
import json
import shutil
import socket
import sqlite3
import subprocess
import sys
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "mai-bench")]
STUDY = ROOT / "mai-bench/studies/intrusion-all-1s-v1"
CLASSES = {"person", "motorcycle", "bicycle", "car", "bus", "truck"}
HEADER = ["video", "event_id", "t_start_s", "t_end_s", "tang", "so_nguoi", "annotator", "object_label"]


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def merged(intervals):
    output = []
    for lo, hi in sorted(intervals):
        if output and lo <= output[-1][1]:
            output[-1] = (output[-1][0], max(hi, output[-1][1]))
        else:
            output.append((lo, hi))
    return output


def study_policy_valid(policy):
    params = policy.get("params", {})
    return (
        params.get("target") == "all"
        and params.get("duration") == 1
        and params.get("confidence") == 0.45
        and policy.get("processingFps") == 0
    )


def prepare():
    if STUDY.exists():
        raise SystemExit("Study already exists; annotations and exported configuration were preserved.")
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", 8100)) == 0:
            raise SystemExit("Stop the main server before applying the requested policy.")
    backup = ROOT / "var/backups/before-intrusion-all-1s-v1.db"
    if backup.exists():
        raise SystemExit("Backup already exists; inspect previous setup before retrying.")
    backup.parent.mkdir(exist_ok=True)
    with sqlite3.connect(ROOT / "var/monitoring.db") as source, sqlite3.connect(backup) as destination:
        source.backup(destination)
    from mai_bench.common import load_config, videos
    from mai_bench.native import prepare as export
    from sqlalchemy import select

    from ai_monitoring.db import Audit, Camera, Database, ModuleConfig

    database = Database("sqlite:///" + (ROOT / "var/monitoring.db").as_posix())
    changed = []
    with database.session() as db:
        for camera in db.scalars(select(Camera).where(Camera.enabled.is_(True), Camera.source_kind == "file")):
            config = db.get(ModuleConfig, (camera.id, "intrusion"))
            if not config or not config.enabled:
                continue
            before = dict(config.params)
            config.params = {**before, "target": "all", "duration": 1.0}
            config.test_mode = False
            config.version += 1
            camera.version += 1
            db.add(
                Audit(
                    user_id="system",
                    action="intrusion_protocol_update",
                    target=camera.id,
                    data={
                        "before": before,
                        "after": config.params,
                        "protocol": "intrusion-all-1s-v1",
                        "historical_events_preserved": True,
                    },
                )
            )
            changed.append(camera.id)
    database.engine.dispose()
    if not changed:
        raise SystemExit("No enabled file camera with intrusion; backup retained.")
    STUDY.mkdir(parents=True)
    cfg = load_config(str(ROOT / "mai-bench/config.example.yaml"))
    cfg["_base"] = str(STUDY)
    cfg["project"].update(run_id="intrusion-all-1s-v1", out_dir="results", data_kind="UNLABELLED")
    cfg["production"].update(repo=str(ROOT), detector_config=str(ROOT / "models/detector.json"))
    cfg["production"]["policy"]["params"].update(duration=1.0, target="all")
    cfg["compatibility"]["receipt"] = str(ROOT / "mai-bench/compatibility.json")
    cfg["live"].update(
        database=str(ROOT / "var/monitoring.db"),
        secret_key=str(ROOT / "var/secret.key"),
        evidence_root=str(ROOT / "var/evidence"),
        hook_log_dir="results/hooks",
        complete_playback=False,
    )
    cfg["data"]["review_coverage_csv"] = "data/review_coverage.csv"
    cfg["annotation"] = {
        "unit": "object_episode",
        "minimum_dwell_s": 1.0,
        "geometry": "bottom_center_of_each_object_box",
        "independent_labels_required": True,
    }
    export(cfg, camera_ids=changed, session="existing-exploratory", split="exploratory")
    table = videos(cfg)
    table["physical_location"] = ""
    table.to_csv(STUDY / "data/videos.csv", index=False)
    for suffix in ("", "_A", "_B"):
        pd.DataFrame(columns=HEADER).to_csv(STUDY / f"data/labels{suffix}.csv", index=False)
        pd.DataFrame(columns=["video", "t_start_s", "t_end_s", "tang"]).to_csv(
            STUDY / f"data/negatives{suffix}.csv", index=False
        )
    pd.DataFrame(columns=["video", "annotator", "t_start_s", "t_end_s"]).to_csv(
        STUDY / "data/review_coverage.csv", index=False
    )
    save(
        STUDY / "data/annotation_attestation.json",
        {
            "independent_from_ai": False,
            "adjudicated": False,
            "roi_frozen_before_labels": False,
            "split_by_recording_session": False,
            "physical_locations_verified": False,
            "note": "Only annotators may attest these statements after doing the work.",
        },
    )
    (STUDY / "config.yaml").write_text(
        yaml.safe_dump({k: v for k, v in cfg.items() if not k.startswith("_")}, allow_unicode=True), encoding="utf-8"
    )
    shutil.copyfile(ROOT / "docs/intrusion-all-1s-protocol.md", STUDY / "PROTOCOL.md")
    print(
        json.dumps(
            {
                "status": "PREPARED_UNLABELLED",
                "cameras_updated": changed,
                "config": str(STUDY / "config.yaml"),
                "backup": str(backup),
            }
        )
    )


def readiness(config):
    import cv2
    from mai_bench.check import validate
    from mai_bench.common import labels, negatives, p, videos
    from mai_bench.label import kappa
    from mai_bench.production import camera_policy

    table, lab, negative = videos(config), labels(config), negatives(config)
    issues = []
    attest = p(config, "data/annotation_attestation.json")
    required = (
        "independent_from_ai",
        "adjudicated",
        "roi_frozen_before_labels",
        "split_by_recording_session",
        "physical_locations_verified",
    )
    evidence = json.loads(attest.read_text(encoding="utf-8")) if attest.is_file() else {}
    issues += ["Missing human attestation: " + k for k in required if evidence.get(k) is not True]
    if config["project"]["data_kind"] != "EMPIRICAL":
        issues.append("Set EMPIRICAL only after independent adjudicated annotation is complete.")
    study = table[table.split.isin(["val", "test"])]
    test = lab[lab.split == "test"]
    if set(study.split) != {"val", "test"}:
        issues.append("Independent val and test recording sessions are required; exploratory videos do not qualify.")
    if study[study.split == "test"].phien.nunique() < 2:
        issues.append("At least two independent TEST recording sessions are needed for session-cluster bootstrap.")
    if study.get("physical_location", pd.Series(dtype=str)).dropna().nunique() < 2:
        issues.append("At least two verified physical camera locations are required.")
    if len(test) < 139:
        issues.append(f"TEST episodes: {len(test)}/139 minimum.")
    if len(test) and (test.tang == "chan_che").mean() < 0.25:
        issues.append("At least 25% TEST episodes must be occluded.")
    if len(negative[negative.video.isin(study[study.split == "test"].video)]) < 30:
        issues.append("At least 30 explicitly reviewed negative test passes are required.")
    if len(lab) and ((lab.t_end_s - lab.t_start_s) < 1 - 1e-6).any():
        issues.append("Positive intrusion episodes must last at least 1.0 s, from entry to exit.")
    if len(lab) and ("object_label" not in lab or not set(lab.object_label) <= CLASSES):
        issues.append("Every positive episode needs an independently assigned object_label.")
    if len(lab) and (lab.so_nguoi != 1).any():
        issues.append("One object per row; do not group passengers/people/vehicles.")
    for row in table.to_dict("records"):
        policy = camera_policy(config, row)
        if not study_policy_valid(policy):
            issues.append(
                "Frozen camera policy must be all objects, 1.0 s, confidence=0.45, source FPS: " + row["camera_id"]
            )
    coverage_file = p(config, config["data"]["review_coverage_csv"])
    coverage = pd.read_csv(coverage_file)
    background, duration_total, shared_total = 0.0, 0.0, 0.0
    split_seconds = {"val": 0.0, "test": 0.0}
    digests = set()
    from mai_bench.provenance import sha256

    for row in study.to_dict("records"):
        cap = cv2.VideoCapture(str(p(config, config["data"]["videos_dir"]) / row["video"]))
        fps = cap.get(cv2.CAP_PROP_FPS)
        duration = cap.get(cv2.CAP_PROP_FRAME_COUNT) / fps if fps > 0 else 0
        cap.release()
        duration_total += duration
        split_seconds[row["split"]] += duration
        digest = sha256(p(config, config["data"]["videos_dir"]) / row["video"])
        if digest in digests:
            issues.append("Duplicate source video cannot create independent episodes: " + row["video"])
        digests.add(digest)
        intervals = lab[lab.video == row["video"]]
        positive_union = merged(list(zip(intervals.t_start_s, intervals.t_end_s)))
        reviewed = {}
        for who in ("A", "B"):
            own = coverage[(coverage.video == row["video"]) & (coverage.annotator == who)]
            if ((own.t_start_s < 0) | (own.t_end_s > duration + 0.1) | (own.t_end_s <= own.t_start_s)).any():
                issues.append("Invalid review coverage bounds: " + row["video"])
            reviewed[who] = merged(list(zip(own.t_start_s, own.t_end_s)))
        if sum(hi - lo for lo, hi in reviewed["A"]) < duration - 0.1:
            issues.append("Annotator A has not declared full reviewed coverage: " + row["video"])
        else:
            background += max(0, duration - sum(hi - lo for lo, hi in positive_union))
        shared = [(max(a, c), min(b, d)) for a, b in reviewed["A"] for c, d in reviewed["B"] if min(b, d) > max(a, c)]
        shared_total += sum(hi - lo for lo, hi in merged(shared))
    if duration_total and not 0.25 <= split_seconds["val"] / duration_total <= 0.35:
        issues.append("VAL/TEST should be approximately 30/70 by recorded duration (25–35% VAL tolerance).")
    if background < 36000:
        issues.append(f"Reviewed background exposure: {background / 3600:.3f}/10 h minimum; no loop inflation.")
    if not duration_total or shared_total / duration_total < 0.2:
        issues.append("At least 20% independent shared A/B review coverage is required.")
    if not issues:
        # Agreement must be measured on VAL/TEST review, excluding exploratory practice footage.
        quality = p(config, "results/annotation_quality")
        quality.mkdir(parents=True, exist_ok=True)
        selected_coverage = quality / "review_coverage_val_test.csv"
        coverage[coverage.video.isin(study.video)].to_csv(selected_coverage, index=False)
        agreement_config = {**config, "data": {**config["data"], "review_coverage_csv": str(selected_coverage)}}
        agreement = kappa(agreement_config, "A", "B")
        if agreement.get("kappa") is None or agreement["kappa"] < 0.8:
            issues.append("Independent A/B kappa must be at least 0.80 before adjudication.")
    try:
        validate(config)
    except (ValueError, OSError) as error:
        issues.append(str(error))
    result = {
        "status": "READY" if not issues else "WAITING_FOR_INDEPENDENT_DATA",
        "issues": issues,
        "test_episodes": len(test),
        "background_hours": background / 3600,
        "shared_review_fraction": shared_total / duration_total if duration_total else 0,
        "metric_scope": "temporal one-to-one object-episode matching; no bounding-box mAP claim",
    }
    save(p(config, "readiness.json"), result)
    return result


def register(args):
    from datetime import datetime

    from mai_bench.common import load_config, p, videos
    from mai_bench.native import prepare as export
    from mai_bench.production import camera_policy

    if not args.camera or not args.session or not args.physical_location:
        raise SystemExit("register requires --camera, --session and --physical-location")
    config = load_config(args.config)
    if config["project"]["data_kind"] != "UNLABELLED":
        raise SystemExit("Register before final EMPIRICAL freeze; preserve completed study data.")
    batch = p(config, "data/imports/" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    tmp = {**config, "data": dict(config["data"])}
    for key, name in [("videos_csv", "videos"), ("labels_csv", "labels"), ("negatives_csv", "negatives")]:
        tmp["data"][key] = str(batch / (name + ".csv"))
    export(tmp, camera_ids=args.camera, session=args.session, split=args.split)
    additions = videos(tmp)
    for row in additions.to_dict("records"):
        policy = camera_policy(tmp, row)
        if not study_policy_valid(policy):
            raise SystemExit("Set target=all, duration=1, confidence=0.45, camera FPS=0 before registration.")
    additions["physical_location"] = args.physical_location
    table = videos(config)
    if set(additions.video) & set(table.video):
        raise SystemExit("Already registered source. Record independent VAL/TEST sessions; no overwrite.")
    pd.concat([table, additions], ignore_index=True).to_csv(p(config, config["data"]["videos_csv"]), index=False)
    print(f"Registered {len(additions)} original videos; annotations untouched.")


def main():
    from mai_bench.common import load_config, p

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "register", "check", "evaluate"])
    parser.add_argument("--config", default=str(STUDY / "config.yaml"))
    parser.add_argument("--camera", nargs="+")
    parser.add_argument("--session")
    parser.add_argument("--split", choices=["val", "test"], default="test")
    parser.add_argument("--physical-location")
    args = parser.parse_args()
    args.config = str(Path(args.config).resolve())
    if args.action == "prepare":
        return prepare()
    if args.action == "register":
        return register(args)
    cfg = load_config(args.config)
    result = readiness(cfg)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["status"] != "READY":
        raise SystemExit(2)
    if args.action == "evaluate":
        # A fresh output prevents stale inference/labels from being silently reused.
        output = p(cfg, cfg["project"]["out_dir"])
        if (output / "detections").exists():
            raise SystemExit("Choose a fresh project.out_dir before evaluating; no cache overwrite.")
        save(output.parent / "evaluation-input-readiness.json", result)
        for command in ("replay", "rules", "report"):
            subprocess.run(
                [sys.executable, "-m", "mai_bench", command, "-c", args.config], cwd=ROOT / "mai-bench", check=True
            )


if __name__ == "__main__":
    main()
