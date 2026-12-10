"""Run the real benchmark launcher against a private DB and an existing real video.

This smoke check measures integration/performance, never model accuracy. No Telegram
bot or account from the main database is copied. All temporary servers are stopped.
"""

# ruff: noqa: E402

import json
import os
import socket
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "mai-bench")]

from mai_bench.common import load_config
from mai_bench.native import prepare

from ai_monitoring.app import create_app
from ai_monitoring.db import Camera, ModuleConfig, VideoAsset
from ai_monitoring.security import Vault
from ai_monitoring.settings import Settings


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    port = 8112
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", port))
    directory = ROOT / "var" / ("bench-verification-" + time.strftime("%Y%m%d-%H%M%S"))
    directory.mkdir()
    source = sqlite3.connect((ROOT / "var/monitoring.db").as_uri() + "?mode=ro", uri=True)
    source.row_factory = sqlite3.Row
    camera = dict(source.execute("SELECT * FROM cameras WHERE source_kind='file' AND enabled=1 LIMIT 1").fetchone())
    module = dict(
        source.execute(
            "SELECT * FROM module_configs WHERE camera_id=? AND module='intrusion'", (camera["id"],)
        ).fetchone()
    )
    original = Vault(ROOT / "var")
    file_options = json.loads(original.decrypt(camera["main_secret"]))
    asset = dict(source.execute("SELECT * FROM video_assets WHERE id=?", (file_options["video_id"],)).fetchone())
    source.close()
    app = create_app(Settings(data_dir=directory, start_worker=False, detector_config="", detector_model=""))
    vault = app.state.vault
    with app.state.db.session() as db:
        db.add(
            VideoAsset(
                id=asset["id"],
                name=asset["name"],
                path_secret=vault.encrypt(original.decrypt(asset["path_secret"])),
                duration=asset["duration"],
                fps=asset["fps"],
                width=asset["width"],
                height=asset["height"],
            )
        )
        file_options["loop"] = False
        db.add(
            Camera(
                id=camera["id"],
                name=camera["name"],
                source_kind="file",
                fps=0,
                enabled=True,
                zones=json.loads(camera["zones"]),
                version=camera["version"],
                main_secret=vault.encrypt(json.dumps(file_options)),
            )
        )
        db.add(
            ModuleConfig(
                camera_id=camera["id"],
                module="intrusion",
                enabled=True,
                test_mode=False,
                zone_ids=json.loads(module["zone_ids"]),
                schedule=[],
                params=json.loads(module["params"]),
                version=module["version"],
            )
        )
    app.state.runtime.close()
    app.state.db.engine.dispose()
    cfg = load_config(str(ROOT / "mai-bench/config.example.yaml"))
    cfg["_base"] = str(directory)
    cfg["production"].update(repo=str(ROOT), detector_config=str(ROOT / "models/detector.json"))
    cfg["project"].update(run_id=directory.name, out_dir="runs")
    cfg["compatibility"]["receipt"] = str(ROOT / "mai-bench/compatibility.json")
    cfg["live"].update(
        database=str(directory / "monitoring.db"),
        secret_key=str(directory / "secret.key"),
        evidence_root=str(directory / "evidence"),
        hook_log_dir="runs/hooks",
    )
    cfg["replay"]["max_seconds"] = 3
    prepare(cfg, session="real-video-integration", split="exploratory")
    config_path = directory / "config.yaml"
    config_path.write_text(
        yaml.safe_dump({k: v for k, v in cfg.items() if not k.startswith("_")}, allow_unicode=True), encoding="utf-8"
    )
    environment = {
        **os.environ,
        "CAMAI_DATA_DIR": str(directory),
        "CAMAI_DATABASE_URL": "sqlite:///" + (directory / "monitoring.db").as_posix(),
        "CAMAI_DETECTOR_MODEL": "",
        "CAMAI_DETECTOR_CONFIG": str(ROOT / "models/detector.json"),
        "CAMAI_PROVIDER": "CUDAExecutionProvider",
    }
    before = datetime.now(timezone.utc).isoformat()
    logfile = (directory / "launcher.log").open("w", encoding="utf-8")
    process = subprocess.Popen(
        [
            "powershell",
            "-NoProfile",
            "-File",
            str(ROOT / "scripts/run-bench.ps1"),
            "-Port",
            str(port),
            "-Config",
            str(config_path),
        ],
        cwd=ROOT,
        env=environment,
        stdout=logfile,
        stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    result = {}
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=20) as client:
            deadline = time.monotonic() + 60
            while True:
                if process.poll() is not None:
                    raise RuntimeError("Launcher failed; inspect " + str(directory / "launcher.log"))
                try:
                    if client.get("/api/health").status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                if time.monotonic() > deadline:
                    raise TimeoutError("Server did not start")
                time.sleep(0.2)
            response = client.post(
                "/api/auth/setup", json={"username": "bench-qa", "password": "private-smoke-password-123"}
            )
            response.raise_for_status()
            time.sleep(10)
            status = client.get("/api/system").json()
            events = client.get("/api/events").json()
            assert status["benchmark"]["enabled"] and not status["benchmark"]["error"], status
            assert status["model"]["detector_loaded"], status
            assert all(m["provider"] == "CUDAExecutionProvider" for m in status["model"]["details"]["models"])
            assert status["cameras"][camera["id"]]["cadence"]["source_fps"] == asset["fps"]
            assert all(not event["is_test"] for event in events["items"])
            result = {
                "scope": "real video, actual CUDA ONNX, bounded integration smoke; no accuracy claim",
                "cadence": status["cameras"][camera["id"]]["cadence"],
                "model": status["model"],
                "production_events": events["total"],
                "all_events_production": all(not e["is_test"] for e in events["items"]),
            }
    finally:
        subprocess.run(
            [sys.executable, "-m", "ai_monitoring.control", "--port", str(port)], cwd=ROOT, env=environment, check=True
        )
        process.wait(timeout=30)
        logfile.close()
    after = datetime.now(timezone.utc).isoformat()
    for command in [["live"], ["collect", "--since", before, "--until", after], ["replay"], ["rules"], ["report"]]:
        subprocess.run(
            [sys.executable, "-m", "mai_bench", *command, "-c", str(config_path)], cwd=ROOT / "mai-bench", check=True
        )
    result["cohort"] = {"since": before, "until": after, "complete_playback": False}
    (directory / "verification.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"artifacts": str(directory), **result}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
