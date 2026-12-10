"""Bounded real Telegram run, then five 10-minute trials each at one and two local video sources.

Uses fresh isolated databases, existing encrypted credentials, production sources and native telemetry.
No historical event can enter the delivery queue. STOP file requests graceful termination.
"""

# ruff: noqa: E402
import argparse
import csv
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import cv2
import httpx
import pandas as pd
import psutil
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "mai-bench")]
from mai_bench.check import validate
from mai_bench.common import load_config, videos
from mai_bench.live import summarize_hook
from mai_bench.monitor import _gpu
from mai_bench.native import collect_db, prepare
from mai_bench.provenance import benchmark_hashes, repo_root, sha256, source_hashes, write_manifest
from mai_bench.report import _scalability

from ai_monitoring.control import owns
from ai_monitoring.db import Database


class StopRequested(Exception):
    pass


def save(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    # Windows readers/antivirus can briefly open the destination without FILE_SHARE_DELETE.
    # Retain the previous complete JSON until atomic replacement succeeds.
    for delay in (0.02, 0.04, 0.08, 0.16, 0.32, 0.64, 1.0, 1.0, 1.0):
        try:
            temporary.replace(path)
            return
        except PermissionError:
            time.sleep(delay)
    if path.name == "progress.json":
        # A stale dashboard must not terminate an otherwise valid measurement.
        print("[warning] progress.json is locked; retrying on the next progress update.", file=sys.stderr, flush=True)
        return
    temporary.replace(path)


def clone_configuration(directory, camera_ids, telegram):
    directory.mkdir()
    shutil.copyfile(ROOT / "var/secret.key", directory / "secret.key")
    database = Database("sqlite:///" + (directory / "monitoring.db").as_posix())
    database.engine.dispose()
    source = sqlite3.connect((ROOT / "var/monitoring.db").as_uri() + "?mode=ro", uri=True)
    try:
        with sqlite3.connect(directory / "monitoring.db") as target:
            for table in ("cameras", "module_configs", "video_assets", "schema_migrations", "telegram_bots"):
                columns = [r[1] for r in source.execute("PRAGMA table_info(" + table + ")")]
                quoted = ",".join('"' + name + '"' for name in columns)
                records = source.execute("SELECT " + quoted + " FROM " + table).fetchall()
                if records:
                    target.executemany(
                        "INSERT INTO " + table + "(" + quoted + ") VALUES (" + ",".join("?" for _ in columns) + ")",
                        records,
                    )
            placeholders = ",".join("?" for _ in camera_ids)
            target.execute("UPDATE cameras SET enabled=(id IN (" + placeholders + ")), fps=0", camera_ids)
            # Scope measurement to intrusion and evidence, not unrelated optional modules.
            target.execute("UPDATE module_configs SET enabled=0 WHERE module!='intrusion'")
            if not telegram:
                target.execute("UPDATE telegram_bots SET enabled=0")
            elif not target.execute("SELECT COUNT(*) FROM telegram_bots WHERE enabled=1 AND verified=1").fetchone()[0]:
                raise RuntimeError("No enabled verified Telegram bot; no synthetic substitute is allowed.")
            else:
                # Controlled Telegram trial override; the production DB and bot filters remain untouched.
                for camera_id in camera_ids:
                    record = target.execute(
                        "SELECT params FROM module_configs WHERE camera_id=? AND module='intrusion'", (camera_id,)
                    ).fetchone()
                    params = {**json.loads(record[0]), "severity": "high"}
                    target.execute(
                        "UPDATE module_configs SET params=?,version=version+1 WHERE camera_id=? AND module='intrusion'",
                        (json.dumps(params), camera_id),
                    )
                    target.execute("UPDATE cameras SET version=version+1 WHERE id=?", (camera_id,))
    finally:
        source.close()


def evidence_check(cfg):
    database = Path(cfg["live"]["database"])
    root = Path(cfg["live"]["evidence_root"])
    with sqlite3.connect(database) as db:
        rows = db.execute(
            "SELECT e.id,e.image,e.clip_status,c.path,c.partial,c.error "
            "FROM events e LEFT JOIN evidence_clips c ON e.id=c.event_id WHERE is_test=0"
        ).fetchall()
    clips = {row[3] for row in rows if row[3]}
    decoded = {}
    for name in sorted(clips):
        path = root / name
        cap = cv2.VideoCapture(str(path))
        declared, count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)), 0
        fps = cap.get(cv2.CAP_PROP_FPS)
        while cap.read()[0]:
            count += 1
        cap.release()
        decoded[name] = {
            "frames": count,
            "declared_frames": declared,
            "fps": fps,
            "complete_decode": count == declared and count > 0,
            "sha256": sha256(path),
        }
    images = sum(bool(row[1]) and cv2.imread(str(root / row[1])) is not None for row in rows)
    result = {
        "events": len(rows),
        "images_decoded": images,
        "events_with_ready_video": sum(row[2] == "ready" for row in rows),
        "events_with_partial_video": sum(bool(row[4]) for row in rows),
        "events_without_ready_video": sum(row[2] != "ready" for row in rows),
        "unique_video_files": len(clips),
        "unique_video_files_decoded": sum(d["complete_decode"] for d in decoded.values()),
        "clips": decoded,
        "errors": {row[0]: row[5] for row in rows if row[5]},
    }
    save(Path(cfg["_base"]) / "evidence_verification.json", result)
    return {k: v for k, v in result.items() if k not in ("clips", "errors")}


def run_trial(campaign, base, tag, camera_ids, telegram, seconds, frozen):
    directory = campaign / tag
    directory.mkdir()
    state = directory / "state"
    clone_configuration(state, camera_ids, telegram)
    cfg = {
        **base,
        "_base": str(directory),
        "project": dict(base["project"]),
        "data": dict(base["data"]),
        "live": dict(base["live"]),
    }
    cfg["project"].update(run_id=tag, out_dir=".", data_kind="UNLABELLED")
    cfg["live"].update(
        database=str(state / "monitoring.db"),
        secret_key=str(state / "secret.key"),
        evidence_root=str(state / "evidence"),
        hook_log_dir=str(directory / "hooks"),
        camera_ids=camera_ids,
        complete_playback=False,
    )
    for key, name in [("videos_csv", "videos"), ("labels_csv", "labels"), ("negatives_csv", "negatives")]:
        cfg["data"][key] = str(directory / "data" / (name + ".csv"))
    cfg["data"]["review_coverage_csv"] = str(directory / "data/review_coverage.csv")
    prepare(cfg, camera_ids=camera_ids, session=tag, split="exploratory")
    validate(cfg)
    config_file = directory / "config.yaml"
    config_file.write_text(
        yaml.safe_dump({k: v for k, v in cfg.items() if not k.startswith("_")}, allow_unicode=True), encoding="utf-8"
    )
    manifest = write_manifest(
        cfg, "runtime", {"operational_trial": True, "telegram_enabled": telegram, "warmup_s": 30, "measured_s": seconds}
    )
    manifest_path = directory / "provenance" / ("runtime-" + manifest["manifest_id"][:16] + ".json")
    port = 8101
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", port))
    environment = {
        **os.environ,
        "PYTHONUTF8": "1",
        "PYTHONPATH": str(ROOT / "mai-bench"),
        "CAMAI_DATA_DIR": str(state),
        "CAMAI_DATABASE_URL": "sqlite:///" + (state / "monitoring.db").as_posix(),
        "CAMAI_PROVIDER": "CUDAExecutionProvider",
        "CAMAI_DETECTOR_MODEL": "",
        "CAMAI_DETECTOR_CONFIG": str(ROOT / "models/detector.json"),
        "MAI_BENCH_ENABLED": "true",
        "MAI_BENCH_LOG_DIR": str(directory / "hooks"),
        "MAI_BENCH_MANIFEST": str(manifest_path),
    }
    monitor_dir = campaign / "monitor"
    monitor_dir.mkdir(exist_ok=True)
    log = (directory / "server.log").open("w", encoding="utf-8")
    since = time.time()
    server = subprocess.Popen(
        [sys.executable, "-m", "ai_monitoring.cli", "--port", str(port)],
        cwd=ROOT,
        env=environment,
        stdout=log,
        stderr=subprocess.STDOUT,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    server_created = psutil.Process(server.pid).create_time()
    save(directory / "server_identity.json", {"pid": server.pid, "created": server_created, "port": port})
    start = end = None
    try:
        ready_deadline = time.monotonic() + 120
        with httpx.Client(timeout=2) as client:
            while True:
                if (campaign / "STOP").exists():
                    raise StopRequested()
                if server.poll() is not None:
                    raise RuntimeError("Owned server exited before readiness; inspect server.log")
                try:
                    if client.get(f"http://127.0.0.1:{port}/api/health").status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                if time.monotonic() >= ready_deadline:
                    raise TimeoutError("Owned server did not become ready")
                time.sleep(0.5)
        warm = time.monotonic() + 30
        while time.monotonic() < warm:
            if (campaign / "STOP").exists():
                raise StopRequested()
            if server.poll() is not None:
                raise RuntimeError("Server exited during warmup")
            time.sleep(0.5)
        start, started = time.time(), time.monotonic()
        psutil.cpu_percent(None)
        with (monitor_dir / (tag + ".csv")).open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["t_epoch", "tag", "cpu_pct", "ram_used_gb", "gpu_util_pct", "gpu_mem_mb"])
            while time.monotonic() - started < seconds:
                if (campaign / "STOP").exists():
                    raise StopRequested()
                if server.poll() is not None:
                    raise RuntimeError("Server exited during measurement")
                gpu, vram = _gpu()
                writer.writerow(
                    [time.time(), tag, psutil.cpu_percent(None), psutil.virtual_memory().used / 2**30, gpu, vram]
                )
                handle.flush()
                save(
                    campaign / "progress.json",
                    {
                        "status": "RUNNING",
                        "phase": tag,
                        "trial_elapsed_s": round(time.monotonic() - started, 1),
                        "trial_required_s": seconds,
                        "runner_pid": os.getpid(),
                        "server_pid": server.pid,
                        "completed_trials": json.loads((campaign / "completed.json").read_text(encoding="utf-8")),
                        "telegram_real_sends_authorized": True,
                    },
                )
                time.sleep(min(1.0, max(0, seconds - (time.monotonic() - started))))
        end = time.time()
        # Post-roll for evidence; then stop new module events while the live dispatcher drains.
        if telegram:
            deadline = time.monotonic() + 6
            while time.monotonic() < deadline:
                if (campaign / "STOP").exists():
                    raise StopRequested()
                time.sleep(0.5)
            with sqlite3.connect(state / "monitoring.db") as db:
                db.execute("UPDATE module_configs SET enabled=0, version=version+1")
            drain_deadline = time.monotonic() + 95
            while time.monotonic() < drain_deadline:
                with sqlite3.connect(state / "monitoring.db") as db:
                    pending = db.execute(
                        "SELECT COUNT(*) FROM telegram_deliveries WHERE status IN "
                        "('pending','retry','sending','waiting_video')"
                    ).fetchone()[0]
                if not pending:
                    break
                if (campaign / "STOP").exists():
                    raise StopRequested()
                time.sleep(1)
    finally:
        if server.poll() is None:
            process = psutil.Process(server.pid)
            if not owns(process, server_created):
                raise RuntimeError("Refusing to stop a process with different identity")
            (ROOT / "var/run" / (str(port) + ".stop")).write_text(str(server.pid), encoding="ascii")
            try:
                server.wait(timeout=50)
            except subprocess.TimeoutExpired:
                server.terminate()
                server.wait(timeout=10)
                raise RuntimeError("Server required forced shutdown; trial is invalid") from None
        log.close()
    if server.returncode:
        raise RuntimeError("Server shutdown returned an error; do not count this trial")
    current = {"source": source_hashes(repo_root(cfg)), "benchmark": benchmark_hashes()}
    if current != frozen:
        raise RuntimeError("Source changed during collection. Raw evidence retained; do not pool this trial.")
    timing = summarize_hook(cfg, start, end, tag)
    valid = (
        len(timing) == len(camera_ids)
        and (timing.log_health_status == "COMPLETE").all()
        and (timing.dropped_log_records == 0).all()
        and (timing.clock_basis == "MONOTONIC").all()
        and (timing.duration_s >= (599 if not telegram else seconds - 1.5)).all()
    )
    row = {
        "tag": tag,
        "cameras": len(camera_ids),
        "start_epoch": start,
        "end_epoch": end,
        "hook_log_dir": str(directory / "hooks"),
        "valid": bool(valid),
        "telegram": telegram,
    }
    save(directory / "measurement.json", row)
    collect_db(
        cfg,
        datetime.fromtimestamp(since, timezone.utc).isoformat(),
        datetime.fromtimestamp(end, timezone.utc).isoformat(),
    )
    if telegram:
        row["evidence"] = evidence_check(cfg)
        row["telegram_summary"] = json.loads((directory / "live/delivery_summary.json").read_text())
        if not row["telegram_summary"]["eligible_deliveries"]:
            raise RuntimeError("No eligible real Telegram delivery observed; Telegram remains NOT MEASURED")
    if not valid:
        raise RuntimeError("Incomplete telemetry or measurement window; inspect measurement.json")
    return row


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(ROOT / "mai-bench/studies/intrusion-all-1s-v1/config.yaml"))
    parser.add_argument("--phases", choices=["all", "telegram", "load"], default="all")
    args = parser.parse_args()
    base = load_config(args.config)
    validate(base)
    camera_ids = list(videos(base).camera_id.unique())
    if len(camera_ids) < 2:
        raise SystemExit("Two configured source cameras are required for the 1/2-source load study.")
    if shutil.disk_usage(ROOT).free < 5 * 2**30:
        raise SystemExit("At least 5 GiB free space required for the full trial series.")
    for port in (8100, 8101):
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                raise SystemExit(f"Port {port} is already in use; no server was stopped.")
    run_id = "operations-all-1s-" + datetime.now().strftime("%Y%m%d-%H%M%S")
    campaign = ROOT / "mai-bench/runs" / run_id
    campaign.mkdir()
    (ROOT / "var/operations-study-latest.txt").write_text(str(campaign), encoding="utf-8")
    save(campaign / "completed.json", [])
    save(campaign / "runner_identity.json", {"pid": os.getpid(), "created": psutil.Process().create_time()})
    frozen = {"source": source_hashes(ROOT), "benchmark": benchmark_hashes()}
    save(campaign / "frozen_source.json", frozen)
    baseline = {
        **base,
        "_base": str(campaign),
        "project": dict(base["project"]),
        "live": dict(base["live"]),
        "data": dict(base["data"]),
    }
    baseline["project"].update(run_id=run_id, out_dir=".")
    baseline["live"].update(scale_csv=str(campaign / "scale.csv"))
    # Resolve base-relative datasets before rebasing the matrix report.
    for key, value in baseline["data"].items():
        if key.endswith("_csv") or key == "videos_dir":
            baseline["data"][key] = str((Path(base["_base"]) / value).resolve())
    (campaign / "config.yaml").write_text(
        yaml.safe_dump({k: v for k, v in baseline.items() if not k.startswith("_")}, allow_unicode=True),
        encoding="utf-8",
    )
    completed = []
    plan = []
    if args.phases in ("all", "telegram"):
        plan.append(("telegram-2cam", camera_ids[:2], True, 300.0))
    if args.phases in ("all", "load"):
        # Alternate load levels to reduce a simple time/thermal confound; five independent restarts per level.
        for repeat in range(1, 6):
            for count in (1, 2):
                selected = [camera_ids[(repeat - 1) % 2]] if count == 1 else camera_ids[:2]
                plan.append((f"cams{count}-r{repeat}", selected, False, 600.5))
    save(
        campaign / "plan.json",
        {
            "planned_trials": [p[0] for p in plan],
            "warmup_s": 30,
            "physical_independence": "Load trials only; repeated videos are not GT samples.",
            "telegram": "Existing verified bot destinations, normal cooldown, isolated empty DB.",
            "resource_scope": "Whole host; native intrusion, snapshot/clip writes, no browser UI.",
            "label_accuracy": "WAITING_FOR_INDEPENDENT_DATA",
            "status": "RUNNING",
        },
    )
    print("[campaign] " + str(campaign), flush=True)
    try:
        for tag, cameras, telegram, seconds in plan:
            print("[start] " + tag, flush=True)
            result = run_trial(campaign, base, tag, cameras, telegram, seconds, frozen)
            completed.append(result)
            save(campaign / "completed.json", completed)
            load = [r for r in completed if not r["telegram"]]
            if load:
                pd.DataFrame(load).to_csv(campaign / "scale.csv", index=False)
                pd.DataFrame(_scalability(baseline)).to_csv(campaign / "table7.csv", index=False)
            if telegram:
                save(campaign / "telegram_result.json", result)
                (ROOT / "var/telegram-study-latest.txt").write_text(str(campaign), encoding="utf-8")
            print("[complete] " + tag, flush=True)
        save(
            campaign / "progress.json",
            {
                "status": "COMPLETE",
                "completed_trials": len(completed),
                "accuracy": "WAITING_FOR_INDEPENDENT_DATA",
                "runner_pid": os.getpid(),
                "phases": args.phases,
            },
        )
    except StopRequested:
        save(campaign / "progress.json", {"status": "STOPPED", "completed_trials": len(completed)})
        print("[stopped] Raw evidence retained; incomplete trials are not counted.", flush=True)
    except Exception as error:
        save(
            campaign / "progress.json",
            {
                "status": "FAILED",
                "completed_trials": len(completed),
                "error": str(error),
                "error_type": type(error).__name__,
            },
        )
        raise


if __name__ == "__main__":
    main()
