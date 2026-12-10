"""Reproducible local detector benchmark. Unlabelled images do not measure accuracy."""

import argparse
import json
import platform
import subprocess
import sys
import threading
import time
from collections import Counter
from pathlib import Path

import cv2
import numpy as np
import psutil

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ai_monitoring.inference import OnnxDetectors, associate_riders, file_hash


def gpu():
    try:
        result = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.total,memory.used,utilization.gpu,temperature.gpu",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        name, total, used, utilization, temperature = result.stdout.strip().splitlines()[0].split(", ")
        return dict(
            name=name,
            total_mb=int(total),
            used_mb=int(used),
            utilization=int(utilization),
            temperature=float(temperature),
        )
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


def run(args):
    import onnxruntime as ort

    paths = sorted(p for p in args.images.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png"})
    if not paths:
        raise ValueError("No readable image files in the selected directory")
    images = [(p, cv2.imread(str(p))) for p in paths]
    if any(image is None for _, image in images):
        raise ValueError("An input image could not be decoded")
    args.output.mkdir(parents=True, exist_ok=True)
    before = gpu()
    readings, stop = [], threading.Event()

    def sample():
        while not stop.is_set():
            reading = gpu()
            if reading:
                readings.append(reading)
            stop.wait(0.5)

    sampler = threading.Thread(target=sample, daemon=True)
    sampler.start()
    started = time.perf_counter()
    try:
        detector = OnnxDetectors(args.config, args.provider)
        load_ms = (time.perf_counter() - started) * 1000
        for i in range(args.warmup):
            detector.detect(images[i % len(images)][1])
        times, per_model = [], {model.info["file"]: [] for model in detector.models}
        for i in range(args.iterations):
            detector.detect(images[i % len(images)][1])
            times.append(detector.last_ms)
            for model in detector.models:
                per_model[model.info["file"]].append(model.last_ms)
        predictions = []
        for path, image in images:
            tracks = detector.detect(image)
            for i, track in enumerate(tracks):
                track.id = str(i)
            associate_riders(tracks)
            predictions.append(
                {
                    "image": path.name,
                    "sha256": file_hash(path),
                    "width": image.shape[1],
                    "height": image.shape[0],
                    "counts": dict(Counter(t.label for t in tracks)),
                    "detections": [
                        {"label": t.label, "confidence": t.confidence, "box": t.box, "attributes": t.attributes}
                        for t in tracks
                    ],
                }
            )
            annotated = image.copy()
            h, w = image.shape[:2]
            for track in tracks:
                x1, y1, x2, y2 = [round(v * (w if i % 2 == 0 else h)) for i, v in enumerate(track.box)]
                color = (40, 210, 255) if track.attributes else (100, 240, 100)
                cv2.rectangle(annotated, (x1, y1), (x2, y2), color, 2)
                label = f"{track.label} {track.confidence:.2f}" + (" rider?" if track.attributes else "")
                cv2.putText(annotated, label, (x1, max(20, y1 - 5)), cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 2)
            cv2.imwrite(str(args.output / (path.stem + "-detections.jpg")), annotated)
        after = gpu()
    finally:
        stop.set()
        sampler.join(timeout=6)
    report = {
        "kind": "local_inference_benchmark_unlabelled",
        "accuracy_measured": False,
        "timestamp": time.time(),
        "os": platform.platform(),
        "python": platform.python_version(),
        "onnxruntime": ort.__version__,
        "numpy": np.__version__,
        "opencv": cv2.__version__,
        "cpu": platform.processor(),
        "logical_cores": psutil.cpu_count(),
        "ram_total_gib": round(psutil.virtual_memory().total / 1024**3, 2),
        "process_rss_mb": round(psutil.Process().memory_info().rss / 1024**2, 1),
        "config": detector.info,
        "requested_provider": args.provider,
        "warmup": args.warmup,
        "iterations": args.iterations,
        "load_and_validation_ms": round(load_ms, 2),
        "mean_ms": round(float(np.mean(times)), 2),
        "median_ms": round(float(np.median(times)), 2),
        "p95_ms": round(float(np.percentile(times, 95)), 2),
        "sequential_detector_fps": round(1000 / float(np.mean(times)), 2),
        "per_model_mean_ms": {name: round(float(np.mean(values)), 2) for name, values in per_model.items()},
        "gpu_before": before,
        "gpu_after": after,
        "gpu_sampled_peak_used_mb": max((r["used_mb"] for r in readings), default=None),
        "gpu_sampling_note": "Whole GPU including other apps, sampled approximately every 0.5s; not process VRAM or a hard peak.",
        "timing_note": "Batch=1 sequential; preprocessing + ONNX session.run + class-aware NMS. Excludes video decode, tracking, rules, evidence, network, UI. Warmups excluded.",
        "latencies_ms": times,
        "predictions": predictions,
        "limitations": [
            "No labelled ground truth: no precision/recall/mAP claim.",
            "Rider is a geometric relation candidate, not a learned posture classifier.",
            "Short run with current background apps; not a sustained multi-camera benchmark.",
        ],
    }
    (args.output / "benchmark.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                k: report[k]
                for k in [
                    "mean_ms",
                    "p95_ms",
                    "sequential_detector_fps",
                    "gpu_before",
                    "gpu_after",
                    "gpu_sampled_peak_used_mb",
                ]
            }
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("models/detector.json"))
    parser.add_argument("--provider", default="CUDAExecutionProvider")
    parser.add_argument("--images", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("output/onnx-benchmark"))
    parser.add_argument("--warmup", type=int, default=5)
    parser.add_argument("--iterations", type=int, default=30)
    arguments = parser.parse_args()
    if arguments.warmup < 1 or not 1 <= arguments.iterations <= 10000:
        parser.error("warmup >=1 and iterations 1..10000 are required")
    run(arguments)
