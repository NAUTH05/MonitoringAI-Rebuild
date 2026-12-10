"""Evaluate benchmark predictions against independently labelled JSON ground truth."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ai_monitoring.evaluation import evaluate
from ai_monitoring.inference import file_hash

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--predictions", type=Path, required=True, help="benchmark.json produced by benchmark_onnx.py")
    parser.add_argument("--annotations", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("output/detection-metrics.json"))
    args = parser.parse_args()
    predictions = json.loads(args.predictions.read_text(encoding="utf-8"))
    annotations = json.loads(args.annotations.read_text(encoding="utf-8"))
    report = evaluate(predictions["predictions"], annotations)
    report.update(
        predictions_sha256=file_hash(args.predictions),
        annotations_sha256=file_hash(args.annotations),
        model_config=predictions["config"],
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report["micro"]))
