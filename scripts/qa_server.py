"""Isolated browser-QA server; never seeds or modifies the normal local database."""

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--onnx", action="store_true", help="Use the installed ONNX bundle with CUDA for browser QA")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="ai-monitoring-qa-") as directory:
        environment = {
            **os.environ,
            "CAMAI_DATA_DIR": directory,
            "CAMAI_DATABASE_URL": "sqlite:///" + (Path(directory) / "qa.db").as_posix(),
            "CAMAI_DETECTOR_MODEL": "",
            "CAMAI_DETECTOR_CONFIG": "models/detector.json" if args.onnx else "",
            "CAMAI_PROVIDER": "CUDAExecutionProvider" if args.onnx else "CPUExecutionProvider",
        }
        subprocess.run(
            [sys.executable, "-m", "ai_monitoring.cli", "--host", "127.0.0.1", "--port", "8111"],
            cwd=Path(__file__).resolve().parents[1],
            env=environment,
            check=True,
        )
