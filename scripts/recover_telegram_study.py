"""Recover closed Telegram measurements after a Windows progress-file sharing violation.

Reads existing evidence only. It never starts a server or sends a Telegram message.
The failed campaign status is retained alongside the explicit recovery receipt.
"""

import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import psutil
from run_operational_study import (
    ROOT,
    benchmark_hashes,
    collect_db,
    evidence_check,
    load_config,
    owns,
    save,
    source_hashes,
    summarize_hook,
)


def main():
    from mai_bench.live import _read_hook

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign", type=Path)
    args = parser.parse_args()
    campaign = args.campaign.resolve()
    if not campaign.is_relative_to((ROOT / "mai-bench/runs").resolve()):
        raise SystemExit("Campaign must be inside this project's runs directory.")
    receipt = campaign / "telegram_result.json"
    if receipt.exists():
        print(receipt.read_text(encoding="utf-8"))
        return
    failure = json.loads((campaign / "progress.json").read_text(encoding="utf-8"))
    if failure.get("status") != "FAILED" or failure.get("error_type") != "PermissionError":
        raise SystemExit("Only the recorded Windows progress-file sharing failure may be recovered.")
    if "progress.json" not in failure.get("error", ""):
        raise SystemExit("The failure did not concern progress.json.")
    trial = campaign / "telegram-2cam"
    identity = json.loads((trial / "server_identity.json").read_text(encoding="utf-8"))
    if psutil.pid_exists(identity["pid"]) and owns(psutil.Process(identity["pid"]), identity["created"]):
        raise SystemExit("Wait for the owned server to close before recovering its files.")
    frozen = json.loads((campaign / "frozen_source.json").read_text(encoding="utf-8"))
    if frozen != {"source": source_hashes(ROOT), "benchmark": benchmark_hashes()}:
        raise SystemExit("Runtime/benchmark source hashes differ; do not recover as the frozen build.")
    cfg = load_config(str(trial / "config.yaml"))
    samples = pd.read_csv(campaign / "monitor/telegram-2cam.csv")
    start, end = float(samples.t_epoch.min()), float(samples.t_epoch.max())
    timing = summarize_hook(cfg, start, end, "telegram-2cam-recovered")
    valid = (
        end - start >= 298.5
        and len(timing) == len(cfg["live"]["camera_ids"])
        and (timing.log_health_status == "COMPLETE").all()
        and (timing.dropped_log_records == 0).all()
        and (timing.clock_basis == "MONOTONIC").all()
        and (timing.duration_s >= 298.5).all()
    )
    if not valid:
        raise SystemExit("Closed telemetry does not support recovering the planned Telegram window.")
    # Cohort includes startup/warmup events. The exact measured resource window is recorded separately.
    health_end = max(
        record["tw"]
        for camera in Path(cfg["live"]["hook_log_dir"]).iterdir()
        if camera.is_dir()
        for record in _read_hook(camera, None, None)[2]
    )
    collect_db(
        cfg,
        datetime.fromtimestamp(identity["created"], timezone.utc).isoformat(),
        datetime.fromtimestamp(max(end, health_end) + 1, timezone.utc).isoformat(),
    )
    evidence = evidence_check(cfg)
    summary = json.loads((trial / "live/delivery_summary.json").read_text(encoding="utf-8"))
    with sqlite3.connect(Path(cfg["live"]["database"])) as db:
        pending = db.execute(
            "SELECT COUNT(*) FROM telegram_deliveries WHERE status IN ('pending','retry','sending','waiting_video')"
        ).fetchone()[0]
    if not summary["eligible_deliveries"] or pending:
        raise SystemExit("No eligible delivery, or queue not drained; retained exports are incomplete.")
    result = {
        "status": "MEASURED_RECOVERED",
        "tag": "telegram-2cam",
        "valid": True,
        "cameras": len(timing),
        "start_epoch": start,
        "end_epoch": end,
        "recorded_window_s": end - start,
        "planned_window_s": 300.0,
        "delivery_cohort": "entire isolated server session including warmup; no historical events",
        "protocol_deviation": (
            "Windows denied the last atomic progress-file replacement. Server closed gracefully, "
            "without the planned six-second post-roll/drain. Window conservatively recovered from "
            "first/last resource samples; partial evidence is reported and zero pending deliveries verified."
        ),
        "original_campaign_status": failure,
        "messages_resent_by_recovery": 0,
        "source_hashes_verified": True,
        "evidence": evidence,
        "telegram_summary": summary,
    }
    save(trial / "measurement-recovered.json", result)
    save(receipt, result)
    (ROOT / "var/telegram-study-latest.txt").write_text(str(campaign), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
