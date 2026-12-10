"""Provenance for active AI_Monitoring code, dataset and ONNX weights."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import platform
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

from . import __version__


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def git(repo, *args):
    result = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else "UNCOMMITTED"


def repo_root(cfg=None):
    value = (cfg or {}).get("production", {}).get("repo") or os.getenv("MAI_REPO")
    root = Path(value) if value else Path(__file__).resolve().parents[2]
    if not root.is_absolute():
        root = Path(cfg["_base"]) / root
    root = root.resolve()
    if not (root / "ai_monitoring/core/rules.py").is_file():
        raise ValueError("AI_Monitoring repository required by this adapter")
    expected = (cfg or {}).get("production", {}).get("expected_commit")
    if expected and git(root, "rev-parse", "HEAD") != expected:
        raise ValueError("Commit differs from production.expected_commit")
    return root


def source_hashes(root):
    return {
        str(f.relative_to(root)).replace("\\", "/"): sha256(f) for f in sorted((root / "ai_monitoring").rglob("*.py"))
    }


def benchmark_hashes():
    base = Path(__file__).resolve().parents[1]
    return {
        str(f.relative_to(base)).replace("\\", "/"): sha256(f)
        for folder in ("mai_bench", "tests", "scripts")
        for f in sorted((base / folder).glob("*.py"))
    }


def clean(value):
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        sensitive = ("password", "secret", "token", "dsn", "api_key", "credential", "source_url", "db_url")
        return {
            k: "<REDACTED>" if any(s in k.lower() for s in sensitive) else clean(v)
            for k, v in value.items()
            if not k.startswith("_")
        }
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    if isinstance(value, str) and "://" in value:
        return "<REDACTED_URL>"
    return value


def model_records(cfg):
    from .common import p

    path = p(cfg, cfg["production"]["detector_config"]).resolve()
    config = json.loads(path.read_text(encoding="utf-8"))
    records = {}
    for item in config["models"]:
        model = path.parent / item["path"]
        actual = sha256(model)
        if actual != item["sha256"]:
            raise ValueError("ONNX differs from configured SHA256")
        records[item["path"]] = {"path": str(model.resolve()), "sha256": actual, "labels": item["labels"]}
    return {"config_path": str(path), "config_sha256": sha256(path), "models": records}


def replay_fingerprint(cfg, row):
    from .common import p

    return {
        "source_hashes": source_hashes(repo_root(cfg)),
        "benchmark_hashes": benchmark_hashes(),
        "models": model_records(cfg),
        "video_sha256": sha256(p(cfg, cfg["data"]["videos_dir"]) / row["video"]),
        "roi_sha256": sha256(p(cfg, row["roi_file"])),
        "production_contract": clean(cfg["production"]),
        "replay_contract": clean(cfg.get("replay", {})),
        "mapped_inputs": {
            k: sha256(p(cfg, row[k]))
            for k in ("camera_config_file", "cadence_csv")
            if row.get(k) and str(row[k]) != "nan"
        },
    }


def verify_cache(cfg, row):
    from .common import det_path, read_jsonl_gz

    meta = next(read_jsonl_gz(det_path(cfg, row["video"])))["meta"]
    if meta.get("input_fingerprint") != replay_fingerprint(cfg, row):
        raise ValueError("Replay provenance changed; create a new run")
    return meta


def manifest(cfg, command, extra=None):
    from .common import p, videos
    from .production import settings_for

    root = repo_root(cfg)
    packages = {}
    for name in (
        "onnxruntime-gpu",
        "onnxruntime",
        "opencv-python-headless",
        "numpy",
        "pandas",
        "scipy",
        "PyYAML",
        "pytest",
    ):
        try:
            packages[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            packages[name] = None
    table = videos(cfg) if p(cfg, cfg["data"]["videos_csv"]).is_file() else None
    datasets = (
        [
            {
                **clean(row),
                "sha256": sha256(p(cfg, cfg["data"]["videos_dir"]) / row["video"]),
                "roi_sha256": sha256(p(cfg, row["roi_file"])),
            }
            for row in table.to_dict("records")
        ]
        if table is not None
        else []
    )
    result = {
        "schema_version": 3,
        "adapter": "AI_MONITORING_ONNX",
        "run_id": cfg["project"]["run_id"],
        "data_kind": cfg["project"]["data_kind"],
        "command": command,
        "repo_sha": git(root, "rev-parse", "HEAD"),
        "repo_branch": git(root, "branch", "--show-current"),
        "repo_dirty": bool(git(root, "status", "--porcelain")),
        "source_hashes": source_hashes(root),
        "benchmark_version": __version__,
        "benchmark_source_hashes": benchmark_hashes(),
        "model_checkpoints": model_records(cfg),
        "datasets": datasets,
        "config": clean(cfg),
        "environment": {"python": sys.version, "platform": platform.platform(), "packages": packages},
        "effective_benchmark_settings": asdict(settings_for(cfg)),
        "tracker": {
            "type": "ai_monitoring.inference.CentroidTracker",
            "source_sha256": sha256(root / "ai_monitoring/inference.py"),
        },
        "annotation_files": {
            k: sha256(p(cfg, v)) if p(cfg, v).is_file() else None for k, v in cfg["data"].items() if k.endswith("_csv")
        },
        **(extra or {}),
    }
    result["manifest_id"] = hashlib.sha256(json.dumps(result, sort_keys=True, default=str).encode()).hexdigest()
    return result


def write_manifest(cfg, command, extra=None):
    from .common import out_dir

    result = manifest(cfg, command, extra)
    path = out_dir(cfg, "provenance") / f"{command}-{result['manifest_id'][:16]}.json"
    path.write_text(json.dumps(result, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    return result
