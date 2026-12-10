"""Collect a bounded real application run, then replay and export the teacher's report filenames."""

# ruff: noqa: E402

import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
import numpy as np
import pandas as pd
import psutil
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "mai-bench")]

from mai_bench.common import load_config, read_jsonl_gz, videos
from mai_bench.native import prepare
from mai_bench.provenance import sha256


def save_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


def run_command(args, log, cwd):
    with log.open("w", encoding="utf-8") as handle:
        completed = subprocess.run(args, cwd=cwd, stdout=handle, stderr=subprocess.STDOUT)
    if completed.returncode:
        raise RuntimeError(f"Command failed: {args}; inspect {log}")
    print(log.read_text(encoding="utf-8").strip(), flush=True)


def port_available(port):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", port))


def owned_by_launcher(port, launcher):
    record = ROOT / "var/run" / f"{port}.json"
    if not record.is_file():
        return False
    try:
        identity = json.loads(record.read_text(encoding="utf-8"))
        process = psutil.Process(identity["pid"])
        return (
            abs(process.create_time() - identity["created"]) < 0.1
            and Path(process.cwd()).resolve() == ROOT
            and "ai_monitoring.cli" in process.cmdline()
            and launcher.pid in [parent.pid for parent in process.parents()]
        )
    except (psutil.Error, OSError, ValueError, KeyError):
        return False


def compatibility_outputs(directory, cohort, manual):
    report = directory / "report"
    aliases = {
        "table6.csv": "table4_event_results.csv",
        "table6_strata.csv": "table5_stratified.csv",
        "table7.csv": "table8_scalability.csv",
        "mcnemar.csv": "mcnemar_holm.csv",
    }
    alias_notes = {}
    for destination, source in aliases.items():
        shutil.copyfile(report / source, report / destination)
        if not (report / destination).read_text(encoding="utf-8").strip():
            pd.DataFrame(
                [{"status": "NOT_MEASURED", "reason": "Independent ground-truth labels are not available"}]
            ).to_csv(report / destination, index=False)
            alias_notes[destination] = "Native output is empty; compatibility alias records NOT_MEASURED explicitly"
    coverage = []
    for camera in sorted((directory / "hooks").iterdir()):
        samples = []
        for file in camera.glob("*.jsonl.gz"):
            samples += [r for r in read_jsonl_gz(file) if r.get("type") == "frame"]
        for generation in sorted({r["generation"] for r in samples}):
            rows = [r for r in samples if r["generation"] == generation]
            span = rows[-1]["processing_started_monotonic_s"] - rows[0]["processing_started_monotonic_s"]
            sequence = [r["source_sequence"] for r in rows]
            skipped = sum(max(0, b - a - 1) for a, b in zip(sequence, sequence[1:]))
            coverage.append(
                {
                    "camera_id": camera.name,
                    "generation": generation,
                    "frames": len(rows),
                    "first_video_pts_s": rows[0]["t_video_s"],
                    "last_video_pts_s": rows[-1]["t_video_s"],
                    "measured_span_s": span,
                    "ai_fps": (len(rows) - 1) / span if span > 0 else None,
                    "source_sequence_gaps": skipped,
                    "observed_skip_fraction": skipped / (sequence[-1] - sequence[0] + 1),
                    "inference_p50_ms": float(np.percentile([r["ti"] for r in rows], 50)),
                    "inference_p95_ms": float(np.percentile([r["ti"] for r in rows], 95)),
                }
            )
    pd.DataFrame(coverage).to_csv(directory / "live/playback_coverage.csv", index=False)
    summaries = pd.read_csv(directory / "live/frames_summary.csv")
    if len(summaries) != cohort["camera_count"] or not (summaries.log_health_status == "COMPLETE").all():
        raise RuntimeError("Expected one complete closed telemetry log per camera")
    resources = []
    for file in (directory / "monitor").glob("*.csv"):
        resources += pd.read_csv(file).to_dict("records")
    resource_frame = pd.DataFrame(resources)
    resource_summary = {
        field: {
            "samples": int(resource_frame[field].notna().sum()),
            "mean": float(resource_frame[field].dropna().mean()),
            "max": float(resource_frame[field].dropna().max()),
        }
        for field in ("cpu_pct", "ram_used_gb", "gpu_util_pct", "gpu_mem_mb")
        if field in resource_frame and resource_frame[field].notna().any()
    }
    save_json(directory / "live/resource_pilot.json", resource_summary)
    events = pd.read_csv(directory / "live/events_db.csv")
    event_counts = events.groupby(["camera_id", "generation"]).size().reset_index(name="events")
    event_counts.to_csv(directory / "live/event_counts.csv", index=False)
    evidence = pd.read_csv(directory / "live/evidence_db.csv")
    evidence_counts = evidence.groupby(["type", "storage_status"]).size().reset_index(name="files")
    evidence_counts.to_csv(directory / "live/evidence_counts.csv", index=False)
    config = load_config(str(directory / "config.yaml"))
    with sqlite3.connect(Path(config["live"]["database"]).as_uri() + "?mode=ro", uri=True) as database:
        clip_rows = []
        event_ids = list(events.id)
        for offset in range(0, len(event_ids), 500):
            batch = event_ids[offset : offset + 500]
            placeholders = ",".join("?" for _ in batch)
            clip_rows += database.execute(
                f"SELECT event_id, error, partial, seconds FROM evidence_clips WHERE event_id IN ({placeholders})",
                batch,
            ).fetchall()
    clips = pd.DataFrame(clip_rows, columns=["event_id", "error", "partial", "seconds"])
    clips.to_csv(directory / "live/clip_status.csv", index=False)
    evidence_summary = {}
    for kind in ("IMAGE", "VIDEO"):
        subset = evidence[evidence.type == kind]
        present = subset[subset.storage_status == "PRESENT"]
        decoded = present[f"{kind.lower()}_decodable"].astype(str).str.lower().eq("true").sum()
        evidence_summary[kind] = {
            "expected": len(events),
            "present": len(present),
            "decodable": int(decoded),
            "missing": len(events) - len(present),
            "present_percent": round(100 * len(present) / len(events), 2) if len(events) else None,
            "decode_check": "first video frame" if kind == "VIDEO" else "image decode",
        }
    available_clip_ids = set(evidence[(evidence.type == "VIDEO") & (evidence.storage_status == "PRESENT")].event_id)
    available_clips = clips[clips.event_id.isin(available_clip_ids)]
    evidence_summary["VIDEO"].update(
        flagged_partial=int(available_clips.partial.eq(1).sum()),
        not_flagged_partial=int(available_clips.partial.eq(0).sum()),
        error_counts={
            str(k): int(v) for k, v in clips.loc[clips.error.fillna("").ne(""), "error"].value_counts().items()
        },
    )
    clock_text = (directory / "clock-status.txt").read_text(encoding="utf-8")
    operational_summary = {
        "events_total": len(events),
        "first_playback_events": int(events.generation.eq(0).sum()),
        "repeated_playback_events": int(events.generation.gt(0).sum()),
        "count_semantics": "Persisted AI alerts; not independent ground-truth intrusion episodes",
        "evidence": evidence_summary,
        "clock": {
            "physical_capture_offsets": "NOT_MEASURED",
            "observed_local_cmos_clock": "Local CMOS Clock" in clock_text,
            "raw_status_file": "../clock-status.txt",
            "fps_and_inference_clock": "MONOTONIC",
        },
    }
    verification_file = directory / "verification.json"
    if verification_file.exists():
        verification = json.loads(verification_file.read_text(encoding="utf-8"))
        if verification.get("run_id") != cohort["run_id"]:
            raise ValueError("Verification belongs to another collection")
        operational_summary["full_clip_decode_audit"] = verification.get("full_clip_decode")
    save_json(report / "operational-summary.json", operational_summary)
    contract = {
        "manual": str(manual),
        "manual_sha256": sha256(manual),
        "manual_version": "0.1.0 / 2026-11-25 / manuscript 03d",
        "adapter_version": "0.3.0-ai-monitoring",
        "report_adapter_sha256_at_export": sha256(Path(__file__)),
        "data_kind": "UNLABELLED",
        "cohort": cohort,
        "filename_aliases": aliases,
        "alias_notes": alias_notes,
        "operational_summary": operational_summary,
        "playback_coverage": coverage,
        "resource_scope": "whole host, GPU index 0; one pilot, not five ten-minute trials",
        "missing": [
            "Independent complete labels.csv and negatives.csv; two annotators and kappa >= 0.8",
            "Held-out recording sessions; 139 test episodes, occlusion/negative/background coverage",
            "Validation-only sweep_val.csv / fig6_pr.png; no labels available",
            "McNemar/Wilson/bootstrap accuracy metrics; no labels available",
            "Five ten-minute trials per camera count; this is a bounded two-source pilot",
            "Physical camera acquisition clock / NTP offsets and Telegram sent timestamps",
            "Field image with verified physical ROI and human privacy review",
        ],
        "semantic_differences": [
            "ONNX + CentroidTracker + native RuleEngine replaces old YOLO PT / ByteTrack / PostgreSQL",
            "FPS follows source; old manual's fixed 5 FPS is not the active application's cadence",
            "AI_MONITORING_EXPORTED is current baseline; historical C2_default is not relabelled as current",
            "C0-C5 are historical research variants; native camera uses bottom-center ROI and saved parameters",
            "Prerecorded real videos are production inputs; they do not establish physical camera end-to-end latency",
        ],
    }
    if evidence_summary["VIDEO"]["missing"]:
        contract["missing"].append(
            f"Video evidence missing for {evidence_summary['VIDEO']['missing']} collected alerts"
        )
    save_json(report / "manual-contract.json", contract)
    if not (report / "results_native.md").exists():
        shutil.copyfile(report / "results.md", report / "results_native.md")
    lines = [
        "# Kết quả thu dữ liệu theo hướng dẫn MAI-BENCH 03d",
        "",
        "**Dữ liệu video thật, xử lý vận hành thật; chưa có ground truth độc lập. Chưa đủ điều kiện kết luận độ chính xác.**",
        "",
        f"Phiên: `{cohort['run_id']}`. Giờ UTC: `{cohort['since']}` đến `{cohort['until']}`.",
        f"Nguồn đồng thời: {cohort['camera_count']}. Cấu hình camera/ROI/module tại `../data/*-camera.json` và `../data/*-roi.json`.",
        "",
        "## 5.2 — Cấu hình khi đo",
        "",
        "ONNX/CUDA, CentroidTracker, native RuleEngine. FPS camera = 0 (theo nguồn); intrusion duration = 0 giây theo cấu hình đang lưu. Không thay đổi ROI hay ngưỡng để làm đẹp số liệu.",
        "",
        "## 7.1 — Dữ liệu và phạm vi",
        "",
        "Hai file video đã có trên máy; chi tiết thời lượng/FPS/độ phân giải nằm trong `table3_dataset.csv`. Đây là tập exploratory, không tách cùng video thành val/test. Vị trí camera vật lý chưa được xác minh độc lập. `labels.csv`/`negatives.csv` giữ header rỗng; không lấy cảnh báo AI làm nhãn.",
        "",
        "## Tốc độ khung và suy luận khi chạy thật",
        "",
        "| Camera | Khung xử lý | Độ dài đo (s) | FPS AI | ONNX p50 (ms) | ONNX p95 (ms) | Log bị mất |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in summaries.to_dict("records"):
        lines.append(
            f"| {row['camera_id']} | {row['frames']} | {row['duration_s']:.3f} | {row['f_eff']:.3f} | {row['t_inf_p50_ms']:.3f} | {row['t_inf_p95_ms']:.3f} | {row['dropped_log_records']} |"
        )
    lines += [
        "",
        "Theo từng lượt phát: `../live/playback_coverage.csv`. Khung nguồn không được xử lý được đếm bằng khoảng nhảy sequence, tách riêng khỏi mất bản ghi telemetry. FPS replay offline không được coi là FPS vận hành.",
        "",
        "Số khung nguồn bị bỏ trong cửa sổ đo: "
        + "; ".join(f"{row['camera_id']}: {row['capture_skipped_frames']}" for row in summaries.to_dict("records"))
        + ". Vì vậy, 0 bản ghi telemetry bị mất không có nghĩa AI đã xử lý mọi khung nguồn khi chạy đồng thời.",
        "",
        "## Ảnh bằng chứng và Telegram",
        "",
        f"Thu {len(events)} sự kiện intrusion vận hành trong khoảng phiên (gồm lượt lặp nếu có). Số theo camera/lượt: `../live/event_counts.csv`. Đọc `../live/evidence_counts.csv` và `../live/evidence_db.csv` để phân biệt ảnh/clip tồn tại, giải mã được và clip thiếu. Không coi mọi clip là hoàn chỉnh.",
        "",
        f"Lượt phát đầu: **{operational_summary['first_playback_events']} cảnh báo**; các lượt lặp tiếp theo: **{operational_summary['repeated_playback_events']} cảnh báo**. Đây là số bản ghi cảnh báo, không phải số người hoặc tình huống xâm nhập độc lập.",
        "",
        "| Bằng chứng | Tồn tại / tổng cảnh báo | Giải mã được | Thiếu | Tỷ lệ tồn tại |",
        "|---|---:|---:|---:|---:|",
        *[
            f"| {kind} | {values['present']}/{len(events)} | {values['decodable']} | {values['missing']} | {values['present_percent']}% |"
            for kind, values in evidence_summary.items()
        ],
        "",
        f"Trong các clip hiện có, **{evidence_summary['VIDEO']['flagged_partial']} clip có cờ partial**, {evidence_summary['VIDEO']['not_flagged_partial']} clip không có cờ này; chưa thẩm định bằng mắt tính đầy đủ nội dung. Lý do lỗi lưu clip được giữ nguyên trong `../live/clip_status.csv` và `operational-summary.json`.",
        "",
        "Cột video_decodable của collector native chỉ kiểm tra đọc khung hình đầu tiên, không chứng nhận toàn bộ nội dung clip.",
        "",
        "Bot Telegram đang tắt trước khi chạy, không có gửi ra ngoài. Tỷ lệ gửi ảnh/video và t_notify/L_telegram giữ NOT MEASURED. Không suy ra thời điểm gửi từ thời điểm tạo hàng đợi.",
        "",
        "## Bảng 6, kết quả theo tầng và McNemar",
        "",
        "`table6.csv`, `table6_strata.csv`, `mcnemar.csv` tương ứng tên trong hướng dẫn. Chưa có nhãn nên precision/recall/F1/CI/McNemar chưa tính. `../alerts/` là cảnh báo dự đoán C0-C5 và baseline native, không phải đáp án đúng. Baseline native mang tên AI_MONITORING_EXPORTED.",
        "",
        "## 7.5 — Cỡ mẫu; 7.6 — Chọn tham số",
        "",
        "Chưa đủ mẫu và chưa có validation độc lập. Không tính m/rho/DEFF hoặc tạo sweep_val.csv/fig6_pr.png giả. Cần gán nhãn đầy đủ, thỏa thuận quy tắc nhãn và kiểm tra kappa trước khi đánh giá.",
        "",
        "## Bảng 7 — Khả năng mở rộng",
        "",
        "`table7.csv` giữ NOT MEASURED do chưa đủ 5 lần x 10 phút/mức tải. Số đo pilot và tài nguyên thô nằm ở `../live/frames_summary.csv`, `../live/resource_pilot.json`, `../monitor/`; không dùng pilot như bảng mở rộng đã nghiệm thu.",
        "",
        "## Độ trễ và giới hạn",
        "",
        "t_inf là inference ONNX. Thời gian nhận frame -> xử lý có trong log. Chưa có nhãn nên L_core từ bước vào vùng chưa tính; không có mốc quay và NTP nên không tuyên bố độ trễ camera vật lý đầu-cuối. Video file là nguồn vận hành, nhưng không thay thế nhãn độc lập.",
        "",
        "Trạng thái đồng hồ máy được lưu nguyên tại `../clock-status.txt`. "
        + (
            "Trong phiên này nguồn giờ là **Local CMOS Clock, chưa đồng bộ**. "
            if operational_summary["clock"]["observed_local_cmos_clock"]
            else "Chưa có phép đo giới hạn sai lệch giữa các thiết bị. "
        )
        + "FPS và thời gian inference dùng đồng hồ monotonic; không dùng giờ máy để chứng minh độ trễ đầu-cuối qua nhiều thiết bị.",
        "",
        "Xem `manual-contract.json` để đối chiếu phiên bản/tên file và mục còn thiếu; `results_native.md`, `results.json`, `evidence-map.json` giữ đầu ra native. Không chỉnh sửa Word nguồn của thầy.",
        "",
    ]
    if operational_summary.get("full_clip_decode_audit"):
        audit = operational_summary["full_clip_decode_audit"]
        lines += [
            "## Kiểm tra sau phiên đo",
            "",
            f"Kiểm tra bổ sung đã giải mã toàn bộ số khung khai báo của {audit['checked']} clip hiện có; "
            f"{audit['pass']} clip đạt kiểm tra này. Chi tiết: `../live/clip_decode_audit.csv` và `../verification.json`. "
            "Việc giải mã thành công không loại bỏ cờ partial và không chứng minh clip bao phủ đầy đủ tình huống xâm nhập.",
            "",
        ]
    figure_index = report / "figure5-candidates.json"
    if figure_index.exists():
        candidates = json.loads(figure_index.read_text(encoding="utf-8"))
        contract["figure5_candidates"] = candidates
        save_json(report / "manual-contract.json", contract)
        lines += [
            "## Hình 5 — Ảnh minh hoạ cần duyệt",
            "",
            "Ảnh được tạo bằng lệnh snapshot của MAI-BENCH từ cache đã kiểm tra hash. "
            "Đường tím là ROI xuất từ cấu hình; ID/hộp và O là kết quả replay, không phải ground truth. "
            "O biểu diễn phần diện tích hộp chồng ROI theo công cụ nghiên cứu gốc; luật native dùng điểm giữa đáy hộp. "
            "Làm mờ tự động chưa bảo đảm che mọi khuôn mặt. Chưa xác minh ROI tại hiện trường; ảnh vẫn là candidate.",
            "",
            *[f"- [{row['camera_id']} — PTS {row['video_pts_s']} s]({row['file']})" for row in candidates],
            "",
        ]
    (report / "results.md").write_text("\n".join(lines), encoding="utf-8")
    save_json(
        report / "output-check.json",
        {
            "status": "PARTIAL_DATA_COLLECTED",
            "collection_integrity": "PASS",
            "scientific_readiness": "NOT_READY_WITHOUT_INDEPENDENT_LABELS_AND_REQUIRED_TRIALS",
            "video_evidence": "INCOMPLETE" if evidence_summary["VIDEO"]["missing"] else "PRESENT_REVIEW_REQUIRED",
            "data_kind": "UNLABELLED",
            "closed_camera_logs": len(summaries),
            "events_collected": len(events),
            "required_present": [
                name for name in ["results.md", "results.json", *aliases] if (report / name).is_file()
            ],
            "manual_sha256": contract["manual_sha256"],
        },
    )


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    port = 8100
    port_available(port)
    if shutil.disk_usage(ROOT).free < 2 * 1024**3:
        raise RuntimeError("At least 2 GiB free disk required before collection")
    manual = Path("C:/Work/PROJECTS/viet-bao/viet-bao/soft/Huong_dan_su_dung_mai-bench.docx")
    if not manual.is_file():
        raise FileNotFoundError(manual)
    run_id = "manual-03d-" + datetime.now().strftime("%Y%m%d-%H%M%S")
    directory = ROOT / "mai-bench/runs" / run_id
    directory.mkdir()
    cfg = load_config(str(ROOT / "mai-bench/config.example.yaml"))
    cfg["_base"] = str(directory)
    cfg["project"].update(run_id=run_id, out_dir=".", data_kind="UNLABELLED")
    cfg["production"].update(repo=str(ROOT), detector_config=str(ROOT / "models/detector.json"))
    cfg["compatibility"]["receipt"] = str(ROOT / "mai-bench/compatibility.json")
    cfg["live"].update(
        database=str(ROOT / "var/monitoring.db"),
        secret_key=str(ROOT / "var/secret.key"),
        evidence_root=str(ROOT / "var/evidence"),
        hook_log_dir="hooks",
        scale_csv="data/scale.csv",
        complete_playback=False,
    )
    cfg["replay"] = {"mode": "source_native_offline"}
    prepare(cfg, session=run_id, split="exploratory")
    table = videos(cfg)
    cfg["live"]["camera_ids"] = list(table.camera_id)
    import cv2

    durations = []
    for row in table.to_dict("records"):
        capture = cv2.VideoCapture(row["video"])
        durations.append(capture.get(cv2.CAP_PROP_FRAME_COUNT) / capture.get(cv2.CAP_PROP_FPS))
        capture.release()
    seconds = max(durations) + 8
    config_path = directory / "config.yaml"
    config_path.write_text(
        yaml.safe_dump({k: v for k, v in cfg.items() if not k.startswith("_")}, allow_unicode=True), encoding="utf-8"
    )
    (ROOT / "var/manual-bench-latest.txt").write_text(str(directory), encoding="utf-8")
    source_db = sqlite3.connect((ROOT / "var/monitoring.db").as_uri() + "?mode=ro", uri=True)
    if source_db.execute("SELECT COUNT(*) FROM telegram_bots WHERE enabled=1").fetchone()[0]:
        source_db.close()
        raise RuntimeError("This collection does not authorize outgoing Telegram messages; enabled bots found")
    backup = ROOT / "var/backups" / ("before-" + run_id + ".db")
    backup.parent.mkdir(exist_ok=True)
    with sqlite3.connect(backup) as target_db:
        source_db.backup(target_db)
    source_db.close()
    clock = subprocess.run(["w32tm", "/query", "/status"], capture_output=True, text=True, errors="replace")
    (directory / "clock-status.txt").write_text(clock.stdout + clock.stderr, encoding="utf-8")
    since = datetime.now(timezone.utc).isoformat()
    environment = {
        **os.environ,
        "PYTHONUTF8": "1",
        "CAMAI_DATA_DIR": str(ROOT / "var"),
        "CAMAI_DATABASE_URL": "sqlite:///" + (ROOT / "var/monitoring.db").as_posix(),
        "CAMAI_DETECTOR_MODEL": "",
        "CAMAI_DETECTOR_CONFIG": str(ROOT / "models/detector.json"),
        "CAMAI_PROVIDER": "CUDAExecutionProvider",
    }
    print(f"[session] {directory}; {len(table)} cameras; live window {seconds:.3f}s", flush=True)
    log = (directory / "launcher.log").open("w", encoding="utf-8")
    launcher = subprocess.Popen(
        [
            "powershell",
            "-NoProfile",
            "-File",
            str(ROOT / "scripts/run-bench.ps1"),
            "-Port",
            str(port),
            "-Config",
            str(config_path),
        ],
        cwd=ROOT,
        env=environment,
        stdout=log,
        stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    try:
        deadline = time.monotonic() + 120
        with httpx.Client(timeout=3) as client:
            while True:
                if launcher.poll() is not None:
                    raise RuntimeError("Launcher stopped; inspect " + str(directory / "launcher.log"))
                try:
                    ready = client.get(f"http://127.0.0.1:{port}/api/health").status_code == 200
                except httpx.HTTPError:
                    ready = False
                if ready:
                    if not owned_by_launcher(port, launcher):
                        raise RuntimeError("Server identity does not belong to this launcher")
                    break
                if time.monotonic() >= deadline:
                    raise TimeoutError("Benchmark server did not become ready")
                time.sleep(0.5)
        started = time.monotonic()
        while time.monotonic() - started < seconds:
            if launcher.poll() is not None:
                raise RuntimeError("Benchmark server exited before collection completed")
            time.sleep(max(0, min(30, seconds - (time.monotonic() - started))))
            logs = list((directory / "hooks").glob("*/*.jsonl.gz"))
            print(
                f"[live] {time.monotonic() - started:.0f}/{seconds:.0f}s; {len(logs)} camera logs; {sum(f.stat().st_size for f in logs)} bytes",
                flush=True,
            )
    finally:
        if owned_by_launcher(port, launcher):
            subprocess.run([sys.executable, "-m", "ai_monitoring.control", "--port", str(port)], cwd=ROOT, check=True)
        try:
            launcher.wait(timeout=30)
        finally:
            log.close()
    if launcher.returncode:
        raise RuntimeError("Launcher returned nonzero; inspect " + str(directory / "launcher.log"))
    until = datetime.now(timezone.utc).isoformat()
    cohort = {
        "run_id": run_id,
        "since": since,
        "until": until,
        "camera_count": len(table),
        "database_backup": str(backup),
    }
    save_json(directory / "collection.json", cohort)
    commands = [
        ["live"],
        ["collect", "--since", since, "--until", until],
        ["replay"],
        ["rules"],
        ["report"],
    ]
    for command in commands:
        print(f"[phase] {command[0]}", flush=True)
        run_command(
            [sys.executable, "-m", "mai_bench", *command, "-c", str(config_path)],
            directory / (command[0] + ".log"),
            ROOT / "mai-bench",
        )
    compatibility_outputs(directory, cohort, manual)
    print(f"[complete] {directory / 'report/results.md'}", flush=True)


if __name__ == "__main__":
    main()
