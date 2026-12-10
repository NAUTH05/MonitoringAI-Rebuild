import json
import os
import socket
import subprocess
import sys
import time

import httpx
import psutil

from ai_monitoring.control import ROOT, paths, stop_server


def test_stop_script_gracefully_stops_only_this_server(tmp_path):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    environment = {
        **os.environ,
        "CAMAI_DATA_DIR": str(tmp_path),
        "CAMAI_DATABASE_URL": "sqlite:///" + (tmp_path / "test.db").as_posix(),
        "CAMAI_DETECTOR_MODEL": "",
    }
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    server = subprocess.Popen(
        [sys.executable, "-m", "ai_monitoring.cli", "--port", str(port)],
        cwd=ROOT,
        env=environment,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
    )
    unrelated = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], cwd=ROOT, creationflags=flags)
    try:
        deadline = time.monotonic() + 15
        while True:
            assert server.poll() is None
            try:
                if httpx.get(f"http://127.0.0.1:{port}/api/health", timeout=0.5).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            assert time.monotonic() < deadline
            time.sleep(0.1)
        # Use the actual PowerShell entry point, including identity record and graceful marker.
        result = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(ROOT / "scripts" / "stop.ps1"),
                "-Port",
                str(port),
            ],
            capture_output=True,
            text=True,
            timeout=25,
            creationflags=flags,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert server.wait(timeout=3) == 0
        assert unrelated.poll() is None
        assert stop_server(port)  # Repeated stop is harmless.
        # A stale/malicious PID record must not stop another Python process in the same checkout.
        paths(port).write_text(
            json.dumps({"pid": unrelated.pid, "created": psutil.Process(unrelated.pid).create_time()}), encoding="utf-8"
        )
        assert not stop_server(port)
        assert unrelated.poll() is None
    finally:
        for process in (server, unrelated):
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=5)
        paths(port).unlink(missing_ok=True)
        paths(port).with_suffix(".stop").unlink(missing_ok=True)
