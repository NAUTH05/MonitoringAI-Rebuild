"""Collect ONNX Runtime node provider evidence separately from latency measurements."""

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ai_monitoring.inference import OnnxDetectors

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=Path("models/detector.json"))
    parser.add_argument("--provider", default="CUDAExecutionProvider")
    parser.add_argument("--output", type=Path, default=Path("output/onnx-profile"))
    args = parser.parse_args()
    image = cv2.imread(str(args.image))
    if image is None:
        raise ValueError("Cannot decode selected image")
    args.output.mkdir(parents=True, exist_ok=True)
    os.environ["CAMAI_ONNX_PROFILE_DIR"] = str(args.output.resolve())
    detector = OnnxDetectors(args.config, args.provider)
    for _ in range(3):
        detector.detect(image)
    models = []
    for model in detector.models:
        profile = Path(model.session.end_profiling())
        records = json.loads(profile.read_text(encoding="utf-8"))
        counts = Counter(row.get("args", {}).get("provider") for row in records if row.get("args", {}).get("provider"))
        if args.provider not in counts:
            raise AssertionError("No node execution recorded on " + args.provider)
        models.append({"model": model.info, "profile": profile.name, "node_execution_counts": dict(counts)})
    (args.output / "providers.json").write_text(json.dumps(models, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps([{"file": row["model"]["file"], "nodes": row["node_execution_counts"]} for row in models]))
