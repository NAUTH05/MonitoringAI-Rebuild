"""Copy explicitly selected ONNX weights and write a hash-pinned local configuration."""

import argparse
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ai_monitoring.inference import file_hash
from scripts.prepare_onnx_models import prepare

MODELS = [
    ("person_model.fp16.onnx", {0: "person"}, 0.40),
    ("vehicle_model.fp16.onnx", {0: "motorcycle", 1: "car", 2: "bus", 3: "truck"}, 0.35),
]


def install(source, destination):
    destination.mkdir(parents=True, exist_ok=True)
    records = []
    for name, labels, confidence in MODELS:
        original, target = source / name, destination / name
        if not original.is_file():
            raise FileNotFoundError(original)
        if target.exists() and file_hash(target) != file_hash(original):
            raise ValueError("Destination differs; preserve it and choose a new destination directory: " + str(target))
        if not target.exists():
            shutil.copy2(original, target)
        records.append(
            {
                "path": name,
                "sha256": file_hash(target),
                "labels": labels,
                "class_count": len(labels),
                "confidence": confidence,
                "source": str(original),
                "label_source": "Static names dictionary in matching PT checkpoint; models/detector.yaml. PT not executed.",
            }
        )
    config = {
        "description": "SCADA person + vehicle FP16, ONNX Runtime only, no OCR",
        "input_size": 640,
        "gpu_memory_mb_per_model": 384,
        "cpu_threads": 2,
        "models": records,
    }
    target = destination / "detector.json"
    target.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    prepare(target, 640)
    print("Model config: " + str(target.resolve()))
    print("SHA256: " + file_hash(target))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--destination", type=Path, default=Path("models"))
    args = parser.parse_args()
    install(args.source, args.destination)
