import argparse
import asyncio
import json
import os
import threading

import psutil
import uvicorn
from dotenv import load_dotenv

from .control import owns, paths


def run_server(server):
    # On Windows a cancelled media Range request can strand a Proactor socket
    # during shutdown (WinError 10054). All subprocess work runs in threads.
    if os.name == "nt":
        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
            runner.run(server.serve())
    else:
        server.run()


def main():
    load_dotenv(override=False)
    parser = argparse.ArgumentParser(description="AI Monitoring — local API and web")
    parser.add_argument("--host", default=os.getenv("CAMAI_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("CAMAI_PORT", "8100")))
    args = parser.parse_args()
    record = paths(args.port)
    if record.exists():
        try:
            old = json.loads(record.read_text(encoding="utf-8"))
            if owns(psutil.Process(old["pid"]), old["created"]):
                parser.error("AI Monitoring đã chạy ở cổng này")
        except (psutil.NoSuchProcess, ValueError, KeyError):
            pass
    marker = record.with_suffix(".stop")
    marker.unlink(missing_ok=True)
    process = psutil.Process()
    record.write_text(json.dumps({"pid": process.pid, "created": process.create_time()}), encoding="utf-8")
    server = uvicorn.Server(
        uvicorn.Config(
            "ai_monitoring.app:create_app",
            factory=True,
            host=args.host,
            port=args.port,
            workers=1,
            timeout_graceful_shutdown=12,
        )
    )
    finished = threading.Event()

    def watch():
        while not finished.wait(0.3):
            if marker.exists():
                server.should_exit = True
                return

    watcher = threading.Thread(target=watch, daemon=True, name="stop-signal")
    watcher.start()
    try:
        run_server(server)
    finally:
        finished.set()
        record.unlink(missing_ok=True)
        marker.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
