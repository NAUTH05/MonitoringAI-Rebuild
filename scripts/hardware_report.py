"""Read-only hardware inventory; this is not an AI throughput benchmark."""

import json
import platform
import shutil
import subprocess
from pathlib import Path

import psutil


def main():
    gpu = None
    if shutil.which("nvidia-smi"):
        result = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.total,memory.used,driver_version,temperature.gpu",
                "--format=csv,noheader",
            ],
            capture_output=True,
            text=True,
            timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        gpu = result.stdout.strip() if result.returncode == 0 else "unavailable"
    report = {
        "kind": "hardware_inventory_only",
        "ai_benchmarked": False,
        "os": platform.system(),
        "python": platform.python_version(),
        "ram_gib": round(psutil.virtual_memory().total / 1024**3, 2),
        "gpu_csv": gpu,
        "notes": "Không có model hoặc camera được dùng để đo hiệu năng.",
    }
    destination = Path("var/hardware-report.json")
    destination.parent.mkdir(exist_ok=True)
    destination.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=True))


if __name__ == "__main__":
    main()
