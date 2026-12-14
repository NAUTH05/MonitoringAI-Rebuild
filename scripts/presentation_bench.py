"""Re-run one isolated Chrome trial from repository root. Requires @playwright/cli and Chrome."""

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
URL = "http://127.0.0.1:8112"


def browser(*args):
    # Pass JS directly to Node without shell expansion or Windows .cmd quoting.
    package = os.getenv("PLAYWRIGHT_CLI_DIR")
    if not package:
        package = (
            subprocess.check_output(
                [shutil.which("npm.cmd" if os.name == "nt" else "npm"), "root", "-g"], text=True
            ).strip()
            + "/@playwright/cli"
        )
    folder = Path(package)
    cli = folder / json.loads((folder / "package.json").read_text("utf8"))["bin"]["playwright-cli"]
    values = [Path(arg[1:]).read_text("utf8") if arg.startswith("@") else arg for arg in args]
    r = subprocess.run(
        ["node", str(cli), "-s=presentation-bench", *values], capture_output=True, encoding="utf8", timeout=90
    )
    if r.returncode or "### Error" in r.stdout:
        raise RuntimeError("Playwright failed during " + args[0])
    if args[0] == "run-code":
        return json.loads(r.stdout.split("### Result", 1)[1].split("###", 1)[0].strip())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("cameras", nargs="+")
    parser.add_argument("--source-root", type=Path, default=ROOT)
    parser.add_argument("--ai", action="store_true")
    args = parser.parse_args()
    os.chdir(ROOT)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 8112))
    out = args.directory.resolve()
    base = args.source_root.resolve()
    if not (base / "web/dist/index.html").is_file() or not 1 <= len(args.cameras) <= 2:
        parser.error("Build the frontend for this revision and select one or two cameras")
    subprocess.run(
        [sys.executable, "scripts/presentation_fixture.py", str(out), *args.cameras, "--source-root", str(base)]
        + (["--ai"] if args.ai else []),
        check=True,
    )
    stop = out / "STOP"
    with (out / "server.log").open("x") as log:
        server = subprocess.Popen(
            [
                sys.executable,
                "scripts/live_fps_server.py",
                "--source-root",
                str(base),
                "--data-dir",
                str(out),
                "--stop-file",
                str(stop),
            ],
            stdout=log,
            stderr=log,
        )
        opened = False
        try:
            for _ in range(90):
                if server.poll() is not None:
                    raise RuntimeError("QA service exited. See server.log")
                try:
                    with urllib.request.urlopen(URL + "/api/health", timeout=1) as r:
                        if json.load(r)["status"] == "ok":
                            break
                except OSError:
                    time.sleep(0.3)
            else:
                raise RuntimeError("QA startup timeout")
            browser("open", URL, "--browser=chrome")
            opened = True
            stages = [("warmup", "presentation_ready"), ("raw", "live_fps_measure")]
            if args.ai:
                stages.append(("events", "presentation_inspect"))
            for name, script in stages:
                data = browser("run-code", "@scripts/" + script + ".js")
                (out / (name + ".json")).write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
                if name == "raw":
                    stats = data["data"]
                    print(len(stats["draws"]), "canvas draws in", round(stats["seconds"], 2), "seconds")
                    if stats["errors"] or not stats["draws"] or stats["visibility"] != "visible":
                        raise RuntimeError("No continuous visible playback. See raw.json")
        finally:
            try:
                if opened:
                    browser("close")
            finally:
                stop.touch()
                try:
                    if server.wait(timeout=60):
                        raise RuntimeError("QA server failed. See server.log")
                except subprocess.TimeoutExpired:
                    import psutil

                    for child in psutil.Process(server.pid).children(recursive=True):
                        child.terminate()
                    server.terminate()
                    server.wait(timeout=10)
                    raise


if __name__ == "__main__":
    main()
