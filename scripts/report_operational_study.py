"""Summarize measured operational data without inferring labels or contacting Telegram."""

import csv
import json
import math
import re
import statistics
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read_rows(path):
    if not path.is_file():
        return []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def numeric(value):
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError):
        return None


def show(value, places=2):
    result = numeric(value)
    return f"{result:.{places}f}" if result is not None else "chưa đo đủ"


def main():
    campaign = Path((ROOT / "var/operations-study-latest.txt").read_text().strip())
    telegram_campaign = Path((ROOT / "var/telegram-study-latest.txt").read_text().strip())
    progress = json.loads((campaign / "progress.json").read_text(encoding="utf-8"))
    telegram = json.loads((telegram_campaign / "telegram_result.json").read_text(encoding="utf-8"))
    completed = json.loads((campaign / "completed.json").read_text(encoding="utf-8"))
    scale = read_rows(campaign / "table7.csv")
    now = datetime.now(timezone(timedelta(hours=7))).isoformat(timespec="seconds")
    summary, evidence = telegram["telegram_summary"], telegram["evidence"]
    window_file = telegram_campaign / "telegram-2cam/measurement_window/cohort.json"
    window = json.loads(window_file.read_text(encoding="utf-8")) if window_file.is_file() else None
    load_evidence_file = campaign / "load_evidence_verification.json"
    load_evidence = json.loads(load_evidence_file.read_text(encoding="utf-8")) if load_evidence_file.is_file() else None
    final_check_file = campaign / "final_verification.json"
    final_check = json.loads(final_check_file.read_text(encoding="utf-8")) if final_check_file.is_file() else None
    load_done = (
        progress["status"] == "COMPLETE"
        and {row["cameras"] for row in scale} == {"1", "2"}
        and all(row["status"] == "MEASURED" and int(row["valid_trials"]) >= 5 for row in scale)
    )
    lines = [
        "# Kết quả vận hành: xâm nhập tất cả đối tượng, 1 giây",
        "",
        f"Cập nhật: {now} (Asia/Saigon).",
        "",
        "## Phạm vi và quy tắc",
        "",
        "Mọi người/phương tiện thuộc tập lớp đều được tính, không lọc người ngồi xe máy. "
        "Một đối tượng hiện diện liên tục trong ROI ít nhất 1,0 giây là một lượt; "
        "người và phương tiện được đếm riêng. Target=all, confidence=0.45, FPS=0 theo nguồn.",
        "",
        "Model ONNX FP16 hiện có person/motorcycle/car/bus/truck. Chưa có lớp bicycle riêng; "
        "phải ghi xe đạp trong GT nếu xuất hiện để bộc lộ FN. Không suy đoán người bị che hoàn toàn trong xe.",
        "",
        "Hai video hiện có chạy ở chế độ thật, ghi sự kiện thật; chỉ dùng làm dữ liệu exploratory/đo tải. "
        "Lặp video không tạo mẫu GT độc lập. Máy RTX 3050 Laptop 4096 MiB, hai model được bật; không chạy OCR.",
        "",
        "## Telegram thật và bằng chứng",
        "",
        f"Chiến dịch: `{telegram_campaign}`. Trạng thái: {telegram.get('status', 'MEASURED')}. "
        f"Cửa sổ tài nguyên được phục hồi: {show(telegram.get('recorded_window_s', 300), 3)} giây; "
        "thống kê gửi bao gồm toàn bộ phiên server riêng, kể cả warmup.",
        "",
        "| Chỉ số | Kết quả |",
        "|---|---:|",
        f"| Sự kiện/lượt phân phối được lưu | {summary['delivery_denominator']} |",
        f"| Cooldown/chính sách bỏ qua | {summary['policy_skipped']} |",
        f"| Lượt đủ điều kiện gửi | {summary['eligible_deliveries']} |",
        f"| Ảnh được Bot API xác nhận | {summary['photo_sent']} |",
        f"| Video được Bot API xác nhận | {summary['video_sent']} |",
        f"| Ảnh/video còn chờ | {summary['photo_pending']}/{summary['video_pending']} |",
        f"| Tỷ lệ ảnh/video trên lượt đủ điều kiện | {show(100 * summary['photo_success_rate'])}% / "
        f"{show(100 * summary['video_success_rate'])}% |",
        f"| Tỷ lệ ảnh/video trên toàn bộ lượt đã lưu | "
        f"{show(100 * summary['photo_sent'] / summary['delivery_denominator'])}% / "
        f"{show(100 * summary['video_sent'] / summary['delivery_denominator'])}% |",
        "",
        "| Thời gian xác nhận luật → Bot API ACK | p50 (giây) | p95 (giây) | n |",
        "|---|---:|---:|---:|",
    ]
    for phase, title in (("photo", "Ảnh"), ("video", "Video")):
        prefix = phase + "_confirm_to_ack_s"
        lines.append(
            f"| {title} | {show(summary[prefix + '_p50'])} | {show(summary[prefix + '_p95'])} | "
            f"{summary[prefix + '_n']} |"
        )
    lines += ["", "| Bot API request round-trip | p50 (ms) | p95 (ms) |", "|---|---:|---:|"]
    for phase, title in (("photo", "Ảnh"), ("video", "Video")):
        prefix = phase + "_api_request_ms"
        lines.append(f"| {title} | {show(summary[prefix + '_p50'])} | {show(summary[prefix + '_p95'])} |")
    lines += [
        "",
        f"Đã giải mã {evidence['images_decoded']}/{evidence['events']} ảnh và "
        f"{evidence['unique_video_files_decoded']}/{evidence['unique_video_files']} file video vật lý tới hết file. "
        f"{evidence['events_with_ready_video']}/{evidence['events']} sự kiện có video ready; "
        f"{evidence['events_with_partial_video']} tham chiếu clip partial, "
        f"{evidence['events_without_ready_video']} sự kiện thiếu video ready. "
        "Nhiều cảnh báo gần nhau cùng camera có thể tham chiếu chung clip. Clip ngữ cảnh 2 FPS không âm thanh.",
        "",
        "ACK là Telegram Bot API chấp nhận, chưa đo lúc hiển thị/đọc trên điện thoại. "
        "Khoảng xác nhận luật→ACK dùng đồng hồ máy; API round-trip dùng đồng hồ đơn điệu. "
        "Đồng hồ hệ thống chưa có bằng chứng đồng bộ NTP, không diễn giải thành độ trễ camera vật lý→điện thoại. "
        "Mẫu gửi nhỏ và giữ cooldown 30 giây; đây không phải thử nghiệm năng lực gửi cực đại của Telegram.",
        "",
        (
            "Sai lệch giao thức đã lưu: lần ghi progress.json cuối bị Windows khóa file. Server đóng nhẹ nhàng; "
            "không có post-roll/drain 6 giây như kế hoạch. Đã đối chiếu log logger COMPLETE, 0 bản ghi rơi, "
            "hash mã nguồn giữ nguyên, hàng đợi gửi trống và giải mã bằng chứng trước khi phục hồi. "
            "Giữ nguyên trạng thái FAILED gốc và receipt MEASURED_RECOVERED; không gửi lại tin khi phục hồi."
            if telegram.get("status") == "MEASURED_RECOVERED"
            else "Phiên Telegram kết thúc theo bộ điều khiển; xem receipt và evidence_verification.json."
        ),
        "",
    ]
    if window:
        measured = window["summary"]
        lines += [
            "### Cửa sổ Telegram sau warmup",
            "",
            f"Phân tích riêng {show(window['window_s'], 3)} giây sau warmup: "
            f"{measured['delivery_denominator']} lượt phân phối, {measured['policy_skipped']} cooldown, "
            f"{measured['eligible_deliveries']} đủ điều kiện; "
            f"{measured['photo_sent']} ảnh và {measured['video_sent']} video được xác nhận. "
            f"Trung vị xác nhận luật→ACK: ảnh {show(measured['photo_confirm_to_ack_s_p50'])} giây, "
            f"video {show(measured['video_confirm_to_ack_s_p50'])} giây; "
            f"p95 lần lượt {show(measured['photo_confirm_to_ack_s_p95'])}/"
            f"{show(measured['video_confirm_to_ack_s_p95'])} giây. "
            "File gốc: telegram-2cam/measurement_window/live/delivery_summary.json. "
            "Các bảng phía trên dùng toàn phiên có warmup; không gộp hai mẫu như các phép thử độc lập.",
            "",
        ]
    lines += [
        "Cấu hình Telegram đo riêng nâng mức intrusion lên High để qua bộ lọc bot. "
        "Cấu hình chính vẫn Medium, trong khi bot lọc từ High: muốn gửi mọi xâm nhập ở hệ thống chính, "
        "hãy đặt severity camera >= ngưỡng bot trong giao diện. Không thay token/đích gửi/bộ lọc bot.",
        "",
        "## Đo tải máy",
        "",
        f"Chiến dịch: `{campaign}`. Trạng thái {'MEASURED' if load_done else progress['status']}; "
        f"đã khép {len([r for r in completed if not r['telegram']])}/10 lần đo tải. "
        "Mỗi lần khởi động server mới, warmup 30 giây và đo ít nhất 600 giây. Luân phiên 1/2 luồng, "
        "5 lần cho mỗi mức. Đợt một luồng luân phiên chọn hai video hiện có (3 lần video A, 2 lần video B).",
        "",
        "| Luồng | Lần hợp lệ | Trạng thái | FPS/luồng trung bình ± SD | p95 ONNX trung bình (ms) |",
        "|---|---:|---|---:|---:|",
    ]
    for row in scale:
        lines.append(
            f"| {row['cameras']} | {row['valid_trials']} | {row['status']} | {show(row['fps_mean'])} ± "
            f"{show(row['fps_std'])} | {show(row['task_p95_mean_ms'])} |"
        )
    trial_resources = []
    for row in completed:
        if row["telegram"]:
            continue
        samples = read_rows(campaign / "monitor" / (row["tag"] + ".csv"))
        resource = {"tag": row["tag"], "cameras": row["cameras"], "valid": row["valid"]}
        for metric in ("cpu_pct", "ram_used_gb", "gpu_util_pct", "gpu_mem_mb"):
            values = [value for sample in samples if (value := numeric(sample.get(metric))) is not None]
            resource[metric + "_mean"] = statistics.mean(values) if values else None
            resource[metric + "_max"] = max(values) if values else None
        frames = read_rows(campaign / row["tag"] / "live" / ("frames_summary_" + row["tag"] + ".csv"))
        resource["frames_processed"] = sum(int(frame["frames"]) for frame in frames)
        resource["capture_skipped_frames"] = sum(int(frame["capture_skipped_frames"]) for frame in frames)
        total = resource["frames_processed"] + resource["capture_skipped_frames"]
        resource["capture_skip_fraction"] = resource["capture_skipped_frames"] / total if total else None
        rates = [numeric(frame["f_eff"]) for frame in frames]
        resource["fps_camera_min"] = min(rates) if rates else None
        resource["fps_camera_max"] = max(rates) if rates else None
        trial_resources.append(resource)
    lines += [
        "",
        "Tài nguyên đo trên toàn máy, bao gồm hệ điều hành và các tiến trình đồng thời; không gọi là tài nguyên "
        "riêng tiến trình AI. FPS là tốc độ xử lý đạt được, không gán cứng 15 FPS. p95 ONNX lấy camera chậm nhất "
        "mỗi lần, sau đó trung bình giữa các lần. Không suy diễn đã đo hơn 2 luồng trên capture_limit=2.",
        "",
        "| Lần đo | Luồng | CPU trung bình (%) | GPU trung bình (%) | RAM trung bình (GiB) | VRAM đỉnh (MiB) |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for row in trial_resources:
        lines.append(
            f"| {row['tag']} | {row['cameras']} | {show(row['cpu_pct_mean'])} | {show(row['gpu_util_pct_mean'])} | "
            f"{show(row['ram_used_gb_mean'])} | {show(row['gpu_mem_mb_max'], 0)} |"
        )
    lines += [
        "",
        "| Lần đo | FPS/luồng thấp nhất–cao nhất | Khung xử lý | Capture bỏ qua | Tỷ lệ bỏ qua quan sát (%) |",
        "|---|---:|---:|---:|---:|",
    ]
    for row in trial_resources:
        lines.append(
            f"| {row['tag']} | {show(row['fps_camera_min'])}–{show(row['fps_camera_max'])} | "
            f"{row['frames_processed']} | {row['capture_skipped_frames']} | "
            f"{show(100 * row['capture_skip_fraction']) if row['capture_skip_fraction'] is not None else 'chưa đo'} |"
        )
    diagnostic_file = campaign / "gpu-diagnostic-during-cams2-r4.txt"
    if diagnostic_file.is_file():
        diagnostic = diagnostic_file.read_text(encoding="utf-8-sig")
        temperature = re.search(r"GPU Current Temp\s*:\s*([0-9.]+)", diagnostic)
        thermal_active = any(
            line.strip().startswith("SW Thermal Slowdown") and line.rsplit(":", 1)[-1].strip() == "Active"
            for line in diagnostic.splitlines()
        )
        lines += [
            "",
            "Bản chụp chẩn đoán riêng trong cams2-r4: "
            f"GPU {temperature.group(1) if temperature else 'N/A'} °C, "
            f"SW Thermal Slowdown {'Active' if thermal_active else 'không ghi nhận Active'}. "
            "Đây là quan sát tại một thời điểm, không phải chuỗi nhiệt độ cho cả chiến dịch và không đủ "
            "quy toàn bộ độ giảm FPS cho nhiệt. Giữ tất cả lần đo và độ lệch chuẩn; kết quả phản ánh "
            "điều kiện máy thực tế trong phiên này, chưa chứng minh FPS ổn định khi chạy dài. "
            "File đối chiếu: gpu-diagnostic-during-cams2-r4.txt/.csv.",
        ]
    if load_evidence:
        verified = load_evidence["totals"]
        lines += [
            "",
            f"Kiểm tra bằng chứng sau khi đóng toàn bộ phép đo: {load_evidence['status']}. "
            f"{verified['images_decoded']}/{verified['events']} ảnh đọc được; "
            f"{verified['events_with_ready_video']}/{verified['events']} sự kiện có video ready; "
            f"{verified['unique_video_files_decoded']}/{verified['unique_video_files']} clip vật lý "
            f"được giải mã đến hết và lưu SHA-256. Có {verified['events_with_partial_video']} tham chiếu "
            "clip được đánh dấu partial (thiếu ngữ cảnh trước/sau, ngắt quãng khung hoặc bị đóng đoạn). "
            "Giải mã thành công không đồng nghĩa đủ toàn bộ ngữ cảnh 3 giây trước + 5 giây sau; "
            "giữ cờ partial riêng với clip lỗi/thiếu. "
            "Số liệu bằng chứng bao gồm toàn bộ 10 phiên server (cả warmup và thời gian khép clip), "
            "không chỉ cửa sổ tài nguyên 600 giây; tách khỏi phiên Telegram. "
            "File gốc: load_evidence_verification.json và evidence_verification.json trong từng lần đo.",
        ]
    if final_check:
        history = final_check["main_history"]
        lines += [
            "",
            f"Kiểm tra kết thúc: {final_check['status']}; {final_check['camera_log_count']} log camera đóng "
            "COMPLETE, 0 bản ghi logger rơi. Đã đối chiếu model/config, video gốc và ROI bằng SHA-256; "
            "hash runtime/benchmark được kiểm tra riêng trong load_evidence_verification.json. "
            f"Lịch sử hệ thống chính giữ {history['preserved']}/{history['before']} sự kiện; "
            f"phát sinh thêm {history['new_events_since_prepare']} sự kiện trong DB chính. "
            f"Cổng 8100/8101 đang lắng nghe tại lúc kiểm tra: "
            f"{final_check['listening_ports']['8100']}/{final_check['listening_ports']['8101']}. "
            "Biên bản: final_verification.json.",
        ]
    lines += [
        "",
        "Capture bỏ qua là chênh lệch bộ đếm khung không được worker xử lý trong cửa sổ đo, "
        "không phải mất gói mạng. Tỷ lệ quan sát = bỏ qua/(đã xử lý + bỏ qua), tổng qua các camera. "
        "Nguồn vẫn phát theo FPS gốc; khi worker không theo kịp, nó lấy khung mới thay vì làm chậm video. "
        "Vì vậy F1 realtime cần được đo riêng trên GT, kể cả các tình huống bị bỏ khung.",
        "",
        "## Độ chính xác và việc bàn giao nhãn",
        "",
        "Độ chính xác: WAITING_FOR_INDEPENDENT_DATA / NOT MEASURED. Chưa có nhãn thật nên chưa có TP/FP/FN/F1 "
        "hay kết luận độ chính xác. Số cảnh báo thật và gửi thành công không chứng minh phát hiện đúng.",
        "",
        "Khi có GT, tách đánh giá offline đủ khung khỏi đánh giá server realtime một lượt đầy đủ. "
        "Replaying đủ khung không thay thế phép đo F1 realtime khi hai luồng bị bỏ khung. "
        "MAI-BENCH đã có kiểm tra generation/PTS/phiên logger đóng cho nhánh live; chưa chạy nhánh này với GT.",
        "",
        "Bạn phụ trách phần 3: video nguyên gốc, ROI chốt trước, VAL/TEST theo phiên, "
        "nhãn A/B độc lập và phân xử cuối. Hướng dẫn và phím gán nhãn ở docs/intrusion-all-1s-protocol.md; "
        "bộ dữ liệu ở mai-bench/studies/intrusion-all-1s-v1. Tôi kiểm tra readiness/kappa và chạy đánh giá "
        "khi bạn bàn giao; không dùng kết quả AI làm ground truth.",
        "",
        "Các file DB/secret.key trong state chứa cấu hình riêng: không đưa vào gói số liệu công khai. "
        "Dùng CSV/JSON tổng hợp đã kiểm tra và các bản export cấu hình/ROI không chứa token.",
        "",
    ]
    output = ROOT / "docs/intrusion-all-1s-operational-results.md"
    output.write_text("\n".join(lines), encoding="utf-8")
    payload = {
        "updated_at": now,
        "load_status": "MEASURED" if load_done else progress["status"],
        "load_campaign": str(campaign),
        "load_progress": progress,
        "load_aggregate": scale,
        "load_resources": trial_resources,
        "load_evidence": load_evidence,
        "final_verification": final_check,
        "telegram_campaign": str(telegram_campaign),
        "telegram_result": telegram,
        "telegram_after_warmup": window,
        "accuracy": "WAITING_FOR_INDEPENDENT_DATA",
    }
    (campaign / "operational_results.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8"
    )
    if trial_resources:
        with (campaign / "load_trial_metrics.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(trial_resources[0]))
            writer.writeheader()
            writer.writerows(trial_resources)
    print(json.dumps({"report": str(output), "load_status": payload["load_status"], "accuracy": payload["accuracy"]}))


if __name__ == "__main__":
    main()
