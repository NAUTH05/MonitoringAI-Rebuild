"""Opt-in, loopback-only benchmark server. Never points at the production database.

Run with the repository venv; use --source-root for an archived baseline checkout.
Prepare cameras through the normal authenticated API, then run live_fps_measure.js
with playwright-cli run-code. /qa/metrics is deliberately absent from the real app.
"""

import argparse
import importlib
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path

import psutil
import uvicorn


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--port", type=int, default=8112)
    parser.add_argument("--stop-file", type=Path, help="Stop cleanly when this run-specific marker appears")
    parser.add_argument("--capture-limit", type=int, default=2)
    parser.add_argument("--detector-config", default="models/detector.json")
    parser.add_argument("--provider", default="CUDAExecutionProvider")
    args = parser.parse_args()
    if (args.data_dir.resolve() / "monitoring.db") == (Path.cwd() / "var/monitoring.db").resolve():
        parser.error("Choose an isolated data directory; the production database is not a benchmark fixture")
    sys.path.insert(0, str(args.source_root.resolve()))
    from ai_monitoring.app import create_app
    from ai_monitoring.settings import Settings

    app = create_app(
        Settings(
            data_dir=args.data_dir,
            database_url="sqlite:///" + str(args.data_dir.resolve() / "monitoring.db").replace("\\", "/"),
            detector_config=args.detector_config,
            provider=args.provider,
            capture_limit=args.capture_limit,
        )
    )
    samples = {key: deque(maxlen=4000) for key in ("jpeg_ms", "lock_wait_ms", "inference_ms", "ai_completed")}
    sample_lock = threading.Lock()

    def record(key, value):
        with sample_lock:
            samples[key].append(value)

    for name in ("video", "api.cameras", "runtime", "evidence", "preview"):
        try:
            module = importlib.import_module("ai_monitoring." + name)
        except ModuleNotFoundError:
            continue
        if not hasattr(module, "jpeg"):
            continue
        original = module.jpeg

        def jpeg(*values, _original=original, **kwargs):
            start = time.perf_counter()
            result = _original(*values, **kwargs)
            record("jpeg_ms", (time.perf_counter() - start) * 1000)
            return result

        module.jpeg = jpeg

    from ai_monitoring.inference import OnnxDetectors, YoloOnnx

    for cls in (OnnxDetectors, YoloOnnx):
        original_detect = cls.detect

        def detect(self, *values, _original=original_detect, _cls=cls, **kwargs):
            result = _original(self, *values, **kwargs)
            # Bundle calls child YoloOnnx instances: count the outer call only.
            if _cls is OnnxDetectors or not isinstance(app.state.runtime.detector, OnnxDetectors):
                record("inference_ms", self.last_ms)
                record("ai_completed", time.monotonic())
            return result

        cls.detect = detect

    lock = app.state.runtime.lock

    class TimedLock:
        def acquire(self):
            return lock.acquire()

        def release(self):
            return lock.release()

        def __enter__(self):
            start = time.perf_counter()
            lock.acquire()
            if threading.current_thread().name != "ai-worker":
                record("lock_wait_ms", (time.perf_counter() - start) * 1000)

        def __exit__(self, *values):
            lock.release()

    app.state.runtime.lock = TimedLock()
    process = psutil.Process()
    process.cpu_percent()
    gpu = {}

    def sample_gpu():
        nonlocal gpu
        while True:
            try:
                result = subprocess.run(
                    [
                        "nvidia-smi",
                        "--query-gpu=utilization.gpu,memory.used,memory.total",
                        "--format=csv,noheader,nounits",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=3,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                utilization, used, total = map(float, result.stdout.splitlines()[0].split(","))
                gpu = {"percent": utilization, "vram_mib": used, "total_mib": total}
            except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
                gpu = {}
            time.sleep(1)

    threading.Thread(target=sample_gpu, daemon=True, name="benchmark-gpu").start()

    @app.get("/qa/metrics")
    def metrics():
        with sample_lock:
            result = {key: list(value) for key, value in samples.items()}
            for value in samples.values():
                value.clear()
        result.update(
            cpu=psutil.cpu_percent(interval=0.02),
            process_cpu=process.cpu_percent(),
            rss=process.memory_info().rss,
            gpu=gpu,
            capture={key: source.statistics() for key, source in list(app.state.runtime.hub.sources.items())},
        )
        return result

    # Must precede the frontend catch-all; benchmark routes stay in this process.
    app.router.routes.insert(0, app.router.routes.pop())
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=args.port, log_level="warning", timeout_graceful_shutdown=12)
    )
    if args.stop_file:

        def watch():
            while not args.stop_file.exists():
                time.sleep(0.2)
            server.should_exit = True

        threading.Thread(target=watch, daemon=True).start()
    from ai_monitoring import cli

    if hasattr(cli, "run_server"):
        cli.run_server(server)
    else:
        server.run()


if __name__ == "__main__":
    main()
