"""Process identity and graceful stop, scoped to this checkout only."""

import argparse
import json
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[1]


def paths(port):
    directory = ROOT / "var" / "run"
    directory.mkdir(parents=True, exist_ok=True)
    return directory / (str(port) + ".json")


def owns(process, created=None):
    try:
        return (
            Path(process.cwd()).resolve() == ROOT
            and "ai_monitoring.cli" in process.cmdline()
            and (created is None or abs(process.create_time() - created) < 0.1)
        )
    except (psutil.Error, OSError):
        return False


def stop_server(port):
    record = paths(port)
    if not record.is_file():
        print("AI Monitoring is already stopped (no process record).")
        return True
    try:
        data = json.loads(record.read_text(encoding="utf-8"))
        process = psutil.Process(data["pid"])
    except (psutil.NoSuchProcess, ValueError, KeyError):
        record.unlink(missing_ok=True)
        print("AI Monitoring is already stopped (stale record removed).")
        return True
    if not owns(process, data.get("created")):
        print("Refusing to stop: process identity differs from this project's record.")
        return False
    signal = record.with_suffix(".stop")
    signal.write_text(str(data["pid"]), encoding="ascii")
    try:
        process.wait(timeout=15)
    except psutil.TimeoutExpired:
        if not owns(process, data.get("created")):
            return False
        children = process.children(recursive=True)
        process.terminate()
        for child in children:
            try:
                child.terminate()
            except psutil.NoSuchProcess:
                pass
        _, alive = psutil.wait_procs([process, *children], timeout=5)
        for remaining in alive:
            remaining.kill()
    record.unlink(missing_ok=True)
    signal.unlink(missing_ok=True)
    print("Stopped AI Monitoring on port " + str(port) + ".")
    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8100)
    args = parser.parse_args()
    raise SystemExit(0 if stop_server(args.port) else 1)


if __name__ == "__main__":
    main()
