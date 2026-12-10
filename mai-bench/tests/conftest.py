"""Only a complete, non-skipped native compatibility suite earns a receipt."""

import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
sys.path.insert(0, str(BASE.parent))

REPORTS = []
ESSENTIAL = {
    "test_native_rule_equivalence",
    "test_timestamp_gap_and_outside_reset",
    "test_fps_zero_and_high_values",
    "test_migration_preserves_history",
    "test_metrics_match_duplicates_and_misses",
    "test_hook_auto_fps_and_health",
    "test_readonly_export_collect",
    "test_native_onnx_replay_and_report",
    "test_annotation_and_split_validation",
    "test_cache_drift_rejected",
}


def pytest_runtest_logreport(report):
    REPORTS.append(report)


def pytest_sessionfinish(session, exitstatus):
    from mai_bench.provenance import benchmark_hashes, repo_root, source_hashes

    covered = {r.nodeid.split("::")[-1].split("[")[0] for r in REPORTS if r.passed and r.when == "call"}
    missing = sorted(ESSENTIAL - covered)
    skipped = sum(r.skipped for r in REPORTS)
    failed = sum(r.failed for r in REPORTS)
    if skipped or missing:
        session.exitstatus = 1
    result = {
        "status": "PASS" if exitstatus == 0 and not skipped and not missing else "FAIL",
        "skipped": skipped,
        "failed": failed,
        "missing_essential_tests": missing,
        "passed": sum(r.passed and r.when == "call" for r in REPORTS),
        "source_hashes": source_hashes(repo_root()),
        "benchmark_hashes": benchmark_hashes(),
    }
    (BASE / "compatibility.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
