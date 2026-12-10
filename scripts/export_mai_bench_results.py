"""Collect existing MAI-BENCH artifacts without running inference or changing measurements."""

import argparse
import csv
import hashlib
import json
import shutil
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCAL_TIME = timezone(timedelta(hours=7))


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


def write_csv(path, records):
    if not records:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)


def exclude_reason(path):
    if "__pycache__" in path.parts or path.suffix == ".pyc":
        return "Python cache; not a measurement artifact"
    if path.name in ("secret.key", ".env"):
        return "Private credentials/encryption key; existing CSV exports are included"
    if path.suffix in (".db", ".sqlite", ".sqlite3") or path.name.endswith((".db-shm", ".db-wal")):
        return "Private operational database; existing event/evidence/delivery CSV exports are included"
    return None


class Archive:
    def __init__(self, destination):
        self.destination = destination
        self.files = []
        self.excluded = []
        self.destinations = set()

    def copy(self, source, relative):
        source = source.resolve(strict=True)
        target = self.destination / relative
        assert target.resolve().is_relative_to(self.destination)
        if relative in self.destinations:
            raise ValueError(f"Duplicate archive destination: {relative}")
        self.destinations.add(relative)
        before = digest(source)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        assert digest(target) == before == digest(source), f"Copy/source changed: {relative}"
        self.files.append({"path": relative, "source": str(source), "bytes": target.stat().st_size, "sha256": before})

    def tree(self, source, relative):
        files = sorted(path for path in source.rglob("*") if path.is_file())
        for path in files:
            reason = exclude_reason(path)
            if reason:
                self.excluded.append({"source": str(path), "reason": reason})
            else:
                self.copy(path, relative + "/" + path.relative_to(source).as_posix())


def campaign_index(runs, smoke):
    records = []
    for run in runs:
        relative = "02_CHIEN_DICH/" + run.name
        if (run / "telegram_result.json").is_file():
            result = load(run / "telegram_result.json")
            status, kind, rule = result["status"], "TELEGRAM", "all / 1s"
            note = "Giữ FAILED gốc và receipt phục hồi; không gộp mẫu toàn phiên với mẫu sau warmup."
            entry = relative + "/telegram_result.json"
        elif (run / "completed.json").is_file():
            progress = load(run / "progress.json")
            status, kind, rule = progress["status"], "LOAD", "all / 1s"
            note = f"{len(load(run / 'completed.json'))} lượt tải; 5 lần x 600 giây cho mỗi mức 1/2 luồng."
            entry = relative + "/table7.csv"
        else:
            status = load(run / "verification.json")["status"]
            kind, rule = "MANUAL_COLLECTION", "person / 0s (cũ)"
            note = "446 cảnh báo; 143 video có, 303 thiếu; đã replay offline nhưng chưa có GT."
            entry = relative + "/report/results.md"
        records.append(
            {
                "run_id": run.name,
                "kind": kind,
                "status": status,
                "rule": rule,
                "accuracy": "NOT_MEASURED_NO_INDEPENDENT_GT",
                "entry": entry,
                "notes": note,
            }
        )
    for run in smoke:
        verification = load(run / "verification.json")
        records.append(
            {
                "run_id": run.name,
                "kind": "INTEGRATION_SMOKE",
                "status": "RECORDED_INTEGRATION_CHECK_ONLY",
                "rule": "Cấu hình tại thời điểm kiểm tra; xem data/*-camera.json",
                "accuracy": "NOT_MEASURED_NO_INDEPENDENT_GT",
                "entry": "03_KIEM_TRA_TICH_HOP/" + run.name + "/verification.json",
                "notes": f"Kiểm tra ngắn CUDA ONNX thật; {verification['production_events']} cảnh báo trong cohort.",
            }
        )
    return records


def copy_manual_evidence(archive, run):
    """The first campaign kept its media outside runs/, in the main evidence directory."""
    evidence_rows = rows(run / "live/evidence_db.csv")
    with sqlite3.connect((ROOT / "var/monitoring.db").as_uri() + "?mode=ro", uri=True) as database:
        locations = {
            row[0]: {"IMAGE": row[1], "VIDEO": row[2]}
            for row in database.execute(
                "SELECT e.id,e.image,c.path FROM events e LEFT JOIN evidence_clips c ON c.event_id=e.id"
            )
        }
    mapped = []
    copied = set()
    for row in evidence_rows:
        relative = ""
        present = row["file_exists"].lower() == "true"
        if present:
            filename = locations[row["event_id"]][row["type"]]
            source = (ROOT / "var/evidence" / filename).resolve(strict=True)
            assert source.is_relative_to((ROOT / "var/evidence").resolve())
            assert digest(source) == row["sha256"], f"Historical evidence changed: {row['event_id']}"
            relative = "02_CHIEN_DICH/" + run.name + "/evidence/" + filename
            if relative not in copied:
                archive.copy(source, relative)
                copied.add(relative)
        mapped.append(
            {
                "event_id": row["event_id"],
                "type": row["type"],
                "historical_status": row["storage_status"],
                "original_file_exists": present,
                "archive_path": relative,
                "sha256": row["sha256"] if present else "",
                "copy_status": "COPIED_HASH_VERIFIED" if present else "MISSING_IN_ORIGINAL_MEASUREMENT",
            }
        )
    write_csv(archive.destination / "00_TONG_HOP/ban_do_bang_chung_phien_cu.csv", mapped)
    return {"copied": len(copied), "historical_missing": sum(not r["original_file_exists"] for r in mapped)}


def reference_inputs(runs):
    inputs = {}
    for run in runs:
        for path in sorted(run.rglob("provenance/runtime-*.json")):
            manifest = load(path)
            for dataset in manifest.get("datasets", []):
                name = dataset.get("video")
                if name:
                    inputs[("video", name)] = {"kind": "original_video", "path": name, "sha256": dataset.get("sha256")}
            for model in manifest.get("model_checkpoints", {}).get("models", {}).values():
                inputs[("model", model["path"])] = {
                    "kind": "ONNX_model",
                    "path": model["path"],
                    "sha256": model["sha256"],
                }
    return {
        "note": "Đầu vào được tham chiếu, không phải kết quả đầu ra; không chép video nguồn hoặc trọng số model. "
        "SHA-256 lấy từ manifest của phiên đo, không tự cập nhật theo file hiện tại.",
        "inputs": list(inputs.values()),
    }


def make_readme(destination, index, operational, evidence_map):
    lines = [
        "# Tổng hợp kết quả MAI-BENCH — AI_Monitoring",
        "",
        f"Ngày đóng gói: {datetime.now(LOCAL_TIME).isoformat(timespec='seconds')} (Asia/Saigon).",
        "",
        "Gói này tập hợp các kết quả đã có trong dự án AI_Monitoring: 3 chiến dịch và 3 phiên kiểm tra "
        "tích hợp ngắn. Chỉ sao chép/kiểm tra SHA-256; không chạy lại AI, đo tải hay gửi Telegram. "
        "Các kết quả thuộc luật và phiên bản khác nhau được giữ nguyên, không cộng gộp thành một phép đánh giá.",
        "",
        "## Đọc trước",
        "",
        "- [Báo cáo vận hành all/1s mới nhất](00_TONG_HOP/ket_qua_van_hanh_all_1s.md).",
        "- [Danh mục mọi chiến dịch/phiên kiểm tra](00_TONG_HOP/danh_muc_phien.csv).",
        "- [Bảng đo tải 1/2 luồng](00_TONG_HOP/do_tai/table7.csv) và "
        "[tài nguyên từng lượt](00_TONG_HOP/do_tai/load_trial_metrics.csv).",
        "- [Telegram toàn phiên](00_TONG_HOP/telegram/telegram_result.json) và "
        "[cohort sau warmup](00_TONG_HOP/telegram/cohort_sau_warmup.json).",
        "- [Báo cáo đợt cũ person/0s](00_TONG_HOP/phien_cu/results.md).",
        "- [Giao thức và hướng dẫn nhãn độc lập](05_TAI_LIEU/intrusion-all-1s-protocol.md).",
        "",
        "## Kết quả chính đã đo",
        "",
        "| Mức tải | Lần hợp lệ | FPS xử lý/luồng, trung bình ± SD | p95 ONNX trung bình (ms) |",
        "|---|---:|---:|---:|",
    ]
    for row in operational["load_aggregate"]:
        lines.append(
            f"| {row['cameras']} | {row['valid_trials']} | {float(row['fps_mean']):.2f} ± "
            f"{float(row['fps_std']):.2f} | {float(row['task_p95_mean_ms']):.2f} |"
        )
    telegram = operational["telegram_result"]["telegram_summary"]
    evidence = operational["load_evidence"]["totals"]
    lines += [
        "",
        f"Đo tải: {evidence['events']} sự kiện có ảnh/video ready; "
        f"{evidence['unique_video_files_decoded']}/{evidence['unique_video_files']} clip vật lý giải mã đến hết. "
        f"Có {evidence['events_with_partial_video']} tham chiếu partial; đây không phải video bị thiếu. "
        "Số sự kiện bao gồm warmup/khép clip, bảng tài nguyên chỉ dùng cửa sổ đo.",
        "",
        f"Telegram toàn phiên: {telegram['eligible_deliveries']} lượt đủ điều kiện, "
        f"{telegram['photo_sent']} ảnh và {telegram['video_sent']} video được Bot API ACK; "
        f"{telegram['policy_skipped']} lượt cooldown. "
        "ACK không chứng minh điện thoại đã hiển thị/đọc. Cửa sổ sau warmup là tập con, không cộng mẫu với toàn phiên. "
        "Giữ trạng thái FAILED gốc cùng receipt MEASURED_RECOVERED và mô tả lỗi khóa progress.json.",
        "",
        "FPS nguồn khoảng 25, không giới hạn cố định 15 FPS. Khi quá tải, worker bỏ khung cũ; "
        "tài nguyên là toàn máy. Có ghi nhận SW Thermal Slowdown tại một thời điểm; không kết luận "
        "FPS ổn định dài hạn hoặc quy toàn bộ dao động FPS cho nhiệt.",
        "",
        "**Độ chính xác: NOT MEASURED.** Chưa có GT độc lập đủ điều kiện; bảng TP/FP/FN/F1/PR/McNemar "
        "trống hoặc ghi thiếu bằng chứng là chủ ý, không phải 0% hoặc 100%. Các phiên smoke không dùng "
        "thay cho 5 lần đo tải hay đánh giá độ chính xác.",
        "",
        "## Danh mục phiên",
        "",
        "| Phiên | Loại | Trạng thái | Luật / lưu ý |",
        "|---|---|---|---|",
    ]
    for row in index:
        lines.append(f"| [{row['run_id']}]({row['entry']}) | {row['kind']} | {row['status']} | {row['rule']} |")
    lines += [
        "",
        "## Cấu trúc thư mục",
        "",
        "- `00_TONG_HOP/`: báo cáo, bảng thường dùng, danh mục và bản đồ bằng chứng đợt cũ.",
        "- `02_CHIEN_DICH/`: toàn bộ đầu ra 3 chiến dịch: report, CSV/JSON, hooks gzip, "
        "cache replay, monitor, provenance, cấu hình/ROI và ảnh/video.",
        "- `03_KIEM_TRA_TICH_HOP/`: 3 phiên kiểm tra ngắn, giữ báo cáo và bằng chứng riêng.",
        "- `04_DU_LIEU_NHAN/`: snapshot danh mục video/ROI, nhãn và readiness tại lúc đóng gói; "
        "đây là bộ chưa hoàn thành, không phải GT đã nghiệm thu.",
        "- `05_TAI_LIEU/`: báo cáo diễn giải, README adapter, hướng dẫn Word của thầy và nguồn upstream.",
        "- `06_CONG_CU/`: script thu/kiểm tra/đóng gói và dependency/config hỗ trợ tại lúc đóng gói. "
        "Snapshot mã dùng lúc chạy vẫn nằm trong từng chiến dịch; code hiện tại không thay thế snapshot lịch sử.",
        "- `07_LOG_LAUNCHER/`: log khởi chạy và các file con trỏ phiên gốc.",
        "",
        "## Tính toàn vẹn và phạm vi",
        "",
        f"Đợt person/0s lưu ảnh/video ngoài runs/: đã chép {evidence_map['copied']} file đúng SHA-256 "
        f"vào `02_CHIEN_DICH/manual-03d-20261205-210413/evidence/`. "
        f"{evidence_map['historical_missing']} video đã thiếu từ lần đo cũ được giữ nguyên trạng thái thiếu; "
        "không lấy clip chiến dịch mới để bù. Tra `00_TONG_HOP/ban_do_bang_chung_phien_cu.csv`.",
        "",
        "DB vận hành, secret.key và cache Python không được đóng gói; từng file loại được liệt kê trong "
        "`excluded_files.csv`. Các CSV xuất sự kiện/bằng chứng/phân phối được giữ nguyên. "
        "Video nguồn và trọng số ONNX là đầu vào, được ghi đường dẫn/hash ở "
        "`00_TONG_HOP/dau_vao_tham_chieu.json`; ảnh/video bằng chứng đầu ra được chép đầy đủ phần hiện có. "
        "Gói này phục vụ đọc/đối chiếu kết quả, không phải bản sao môi trường sẵn chạy.",
        "",
        "Báo cáo/log/cấu hình gốc giữ nguyên nội dung và đường dẫn tuyệt đối cũ để bảo toàn hash. "
        "Các đường dẫn cũ hoặc hash file trong provenance có thể trỏ về dự án gốc; "
        "dùng danh mục này, bản đồ bằng chứng và `manifest.json` để tìm bản sao trong gói. "
        "plan.json có thể còn RUNNING từ lúc lập kế hoạch: trạng thái cuối lấy từ progress.json/receipt/verification, "
        "không sửa ngược kế hoạch gốc.",
        "",
        "`manifest.json` ghi nguồn, kích thước và SHA-256 từng bản sao. "
        "`CHECKSUMS.sha256` kiểm tra mọi file gói (trừ chính CHECKSUMS); "
        "`archive_verification.json` ghi kết quả đối chiếu. Dữ liệu gốc được giữ nguyên tại vị trí cũ.",
        "",
    ]
    (destination / "README.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path)
    args = parser.parse_args()
    destination = (
        args.destination or ROOT / "output" / datetime.now(LOCAL_TIME).strftime("mai-bench-results-%Y-%m-%d")
    ).resolve()
    if destination.exists():
        raise SystemExit("Destination already exists; choose a new folder to preserve the existing archive.")
    runs = sorted(path for path in (ROOT / "mai-bench/runs").iterdir() if path.is_dir())
    smoke = sorted((ROOT / "var").glob("bench-verification-*"))
    for run in runs:
        if (run / "progress.json").is_file() and load(run / "progress.json")["status"] == "RUNNING":
            raise SystemExit("A measurement is still running; wait for its final artifacts.")
    needed = sum(path.stat().st_size for base in runs + smoke for path in base.rglob("*") if path.is_file())
    if shutil.disk_usage(ROOT).free < needed * 2 + 512 * 2**20:
        raise SystemExit("Insufficient free space for copied results and evidence.")
    destination.mkdir(parents=True)
    archive = Archive(destination)
    for run in runs:
        archive.tree(run, "02_CHIEN_DICH/" + run.name)
        print("Copied campaign:", run.name, flush=True)
    for run in smoke:
        archive.tree(run, "03_KIEM_TRA_TICH_HOP/" + run.name)
    manual = next(run for run in runs if run.name.startswith("manual-03d-"))
    evidence_map = copy_manual_evidence(archive, manual)
    archive.tree(ROOT / "mai-bench/studies", "04_DU_LIEU_NHAN/studies")
    archive.tree(ROOT / "mai-bench/data", "04_DU_LIEU_NHAN/current-export")
    for path in sorted((ROOT / "docs").glob("*.md")):
        if "bench" in path.name or "intrusion-all-1s" in path.name:
            archive.copy(path, "05_TAI_LIEU/" + path.name)
    for name in ("README.md", "UPSTREAM.json", "compatibility.json"):
        archive.copy(ROOT / "mai-bench" / name, "05_TAI_LIEU/adapter/" + name)
    teacher = Path("C:/Work/PROJECTS/viet-bao/viet-bao/soft/Huong_dan_su_dung_mai-bench.docx")
    archive.copy(teacher, "05_TAI_LIEU/huong_dan_thay/" + teacher.name)
    for path in sorted((ROOT / "mai-bench/upstream/docs").glob("*.docx")):
        archive.copy(path, "05_TAI_LIEU/upstream/" + path.name)
    for path in sorted((ROOT / "scripts").iterdir()):
        if path.is_file() and ("bench" in path.name or "study" in path.name):
            archive.copy(path, "06_CONG_CU/scripts/" + path.name)
    for relative in (
        "mai-bench/config.yaml",
        "mai-bench/config.example.yaml",
        "mai-bench/requirements.txt",
        "mai-bench/requirements.lock",
        "models/detector.json",
        "requirements.lock",
        "requirements-gpu.lock",
    ):
        archive.copy(ROOT / relative, "06_CONG_CU/" + relative)
    archive.copy(ROOT / "var/hardware-report.json", "06_CONG_CU/hardware-report.json")
    for path in sorted((ROOT / "var").iterdir()):
        if path.is_file() and ("bench" in path.name or "study" in path.name):
            archive.copy(path, "07_LOG_LAUNCHER/" + path.name)
    operational_run = next(run for run in runs if (run / "operational_results.json").is_file())
    telegram_run = next(run for run in runs if (run / "telegram_result.json").is_file())
    for name in (
        "table7.csv",
        "scale.csv",
        "load_trial_metrics.csv",
        "load_evidence_verification.json",
        "final_verification.json",
        "operational_results.json",
    ):
        archive.copy(operational_run / name, "00_TONG_HOP/do_tai/" + name)
    archive.copy(telegram_run / "telegram_result.json", "00_TONG_HOP/telegram/telegram_result.json")
    archive.copy(
        telegram_run / "telegram-2cam/measurement_window/cohort.json", "00_TONG_HOP/telegram/cohort_sau_warmup.json"
    )
    for path in sorted((manual / "report").iterdir()):
        if path.is_file() and path.suffix in (".csv", ".json", ".md"):
            archive.copy(path, "00_TONG_HOP/phien_cu/" + path.name)
    archive.copy(ROOT / "docs/intrusion-all-1s-operational-results.md", "00_TONG_HOP/ket_qua_van_hanh_all_1s.md")
    index = campaign_index(runs, smoke)
    write_csv(destination / "00_TONG_HOP/danh_muc_phien.csv", index)
    write_json(destination / "00_TONG_HOP/dau_vao_tham_chieu.json", reference_inputs(runs))
    write_csv(destination / "excluded_files.csv", archive.excluded)
    operational = load(operational_run / "operational_results.json")
    make_readme(destination, index, operational, evidence_map)
    write_json(
        destination / "manifest.json",
        {
            "created_at": datetime.now(LOCAL_TIME).isoformat(timespec="seconds"),
            "scope": "Existing MAI-BENCH outputs in AI_Monitoring only",
            "files": archive.files,
        },
    )
    for file in archive.files:
        assert digest(destination / file["path"]) == file["sha256"]
    verification = {
        "status": "PASS",
        "campaigns": len(runs),
        "integration_checks": len(smoke),
        "load_trials": len(operational["load_progress"]["completed_trials"])
        if isinstance(operational["load_progress"]["completed_trials"], list)
        else operational["load_progress"]["completed_trials"],
        "copied_files_sha256_verified": len(archive.files),
        "copied_bytes": sum(file["bytes"] for file in archive.files),
        "excluded_files": len(archive.excluded),
        "manual_evidence": evidence_map,
        "accuracy": "NOT_MEASURED_NO_INDEPENDENT_GT",
        "inference_runs_started": 0,
        "telegram_messages_sent": 0,
        "source_files_modified": 0,
        "manifest_sha256": digest(destination / "manifest.json"),
    }
    write_json(destination / "archive_verification.json", verification)
    checksums = []
    for path in sorted(destination.rglob("*")):
        if path.is_file():
            checksums.append(f"{digest(path)}  {path.relative_to(destination).as_posix()}")
    (destination / "CHECKSUMS.sha256").write_text("\n".join(checksums) + "\n", encoding="utf-8")
    print(json.dumps({"destination": str(destination), **verification}, ensure_ascii=True), flush=True)


if __name__ == "__main__":
    main()
