# Kiểm chứng tích hợp MAI-BENCH — 05/12/2026

## Phạm vi

Đã sao chép và điều chỉnh `C:\Work\PROJECTS\monitoringAI\mai-bench` vào `mai-bench/`. Dấu vết nguồn, commit và hash bản gốc được ghi trong `mai-bench/UPSTREAM.json`; phần `mai-bench/upstream/` lưu tài liệu và patch chỉ dành cho ứng dụng cũ. Không sao chép cấu hình tài khoản, token bot hoặc dữ liệu cũ. Adapter đang dùng detector ONNX, tracker, RuleEngine và SQLite hiện tại của AI_Monitoring; không nạp một pipeline detector thứ hai khi benchmark live.

Ứng dụng hiện coi video file là nguồn vận hành: module đã bật chạy cùng worker khi khởi động server và sự kiện được ghi vào lịch sử/báo cáo bình thường. Camera mô phỏng vẫn tách dữ liệu thử. FPS camera mặc định là `0` (theo cadence/timestamp nguồn); số dương là giới hạn tùy chọn riêng camera, không còn trần 15 FPS. Migration chính sách chạy một lần và giữ nguyên cờ của sự kiện lịch sử; trước đó đã sao lưu DB tại `var/backups/before-source-policy-20261205-200408.db`.

## Kiểm tra tự động

| Nhóm | Kết quả |
|---|---|
| Backend | 51 passed; 1 cảnh báo deprecation từ Starlette/httpx |
| MAI-BENCH adapter | 12 passed, gồm parity RuleEngine, cadence/VFR, collector SQLite readonly, tính metric khi fixture có nhãn đầy đủ và từ chối cohort chưa đầy đủ |
| Frontend | 4 passed; production build thành công |
| Lint/format/dependencies | Ruff check và format check đạt; `pip check` không phát hiện dependency lỗi |
| Script Windows | Các script `*bench*.ps1` parse được bằng PowerShell |

## Đo live với model thật

Smoke test dùng video tại `C:\New_System_Content_Folder\Videos\MonitoringAI\2026-11-30_05-09-09-108640.mp4` (25 FPS, 300 giây), detector ONNX thật chạy bằng `CUDAExecutionProvider` trên thiết bị RTX 3050 Laptop. Đây là một đoạn tích hợp ngắn, không phải benchmark tải dài ngày:

| Chỉ số | Giá trị trong đoạn đo |
|---|---:|
| Thời gian được ghi nhận | 9,407 giây / 231 khung đã ghi telemetry |
| FPS nguồn / capture / AI | 25,000 / 25,053 / 24,450 |
| Độ trễ inference ONNX p50 / p95 | 20,074 / 27,012 ms |
| Khoảng nhảy sequence nguồn quan sát được | 7 |
| Khung telemetry bị mất khi ghi | 0 — trạng thái `COMPLETE` |
| Sự kiện intrusion vận hành thu cuối phiên | 7 |

Khoảng đo chưa chạy hết video và cấu hình `complete_playback=false`; vì vậy **không** dùng nó để báo cáo precision, recall, F1, false-positive rate trên toàn video hoặc độ chính xác thực địa. Dataset đã xuất ở trạng thái `UNLABELLED`. Báo cáo chỉ đánh dấu accuracy `NOT MEASURED` cho đến khi có nhãn ground truth độc lập và lượt phát hoàn chỉnh được xác nhận. Thời gian suy luận cũng không đại diện cho độ trễ end-to-end Telegram; collector không bịa thời điểm gửi khi DB chưa có xác nhận tương ứng.

Chi tiết và CSV của lần chạy hiện tại nằm tại `var/bench-verification-20261205-201223/`, gồm `verification.json`, `runs/live/frames_summary.csv`, `runs/live/events_db.csv` và các bảng `runs/report/table3_dataset.csv` đến `table8_*.csv`. Đây là artifact runtime local, không phải ground truth hay dữ liệu được đưa vào Git. Script tái lập: `scripts/verify_bench.py`.

## Kiểm tra giao diện và trạng thái

Trên server QA với SQLite tạm riêng, đã thêm video từ đường dẫn server, đặt giới hạn `29.97`, lưu camera, mở cấu hình module và xác nhận checkbox “Chạy thử” không được chọn theo mặc định, đồng thời liên kết sự kiện dùng `is_test=false`. Bảng Hệ thống có cột FPS nguồn/thu/AI và trạng thái từng module. Ở viewport 390 px, `document.scrollWidth` bằng 390 px, không có tràn ngang. Ảnh giao diện lưu tại `output/playwright/mai-bench-camera-desktop.png` và `output/playwright/mai-bench-camera-mobile.png`.

Môi trường QA giao diện không nạp model ONNX, nên yêu cầu snapshot riêng cho camera QA trả HTTP 503. Đây không phải lượt kiểm chứng preview có AI. Việc pipeline nhận khung hình và detector thật đã được xác nhận riêng ở smoke test CUDA phía trên. Server QA cổng 8111 và server xác minh cổng 8112 đã được đóng; không gửi Telegram thật và không khởi chạy ứng dụng production mới trong lượt kiểm chứng này.

## Giới hạn và cách tiếp tục

- Để tính precision/recall/F1, cần gán nhãn người/đối tượng xâm nhập theo thời điểm hoặc đoạn video, kiểm tra độc lập, rồi phát đủ một lượt liên tục với cùng snapshot camera/model/ROI.
- Để báo cáo hiệu năng, lặp theo protocol nhiều lần, ghi tải GPU/CPU/VRAM và nhiệt độ, thử số camera đồng thời, và tách thời gian warm-up khỏi thời gian đo. Kết quả smoke ngắn không khẳng định chạy bền 24/7.
- Cấu hình hiện dùng hỗ trợ collector SQLite; adapter chưa hỗ trợ PostgreSQL. Công cụ không tự sửa file Word. Xem hướng dẫn tái lập, ánh xạ bảng sang báo cáo và lệnh chạy/dừng tại [mai-bench/README.md](../mai-bench/README.md).
