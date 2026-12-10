# Phiên thu dữ liệu theo hướng dẫn MAI-BENCH 03d — 05/12/2026

Đã chạy ứng dụng thật trên hai video file đang được bật trong DB vận hành. Phiên đo đồng thời dài khoảng 310 giây sau khi server sẵn sàng; sau đó replay đầy đủ hai video, chạy các biến thể luật và xuất báo cáo. Đây là đợt thu dữ liệu đầu tiên theo tài liệu hướng dẫn, chưa phải bộ số liệu đủ điều kiện nghiệm thu khoa học.

- Phiên: `manual-03d-20261205-210413`.
- Hướng dẫn nguồn: `C:/Work/PROJECTS/viet-bao/viet-bao/soft/Huong_dan_su_dung_mai-bench.docx`, bản 0.1.0 ngày 25/11/2026, bản thảo 03d.
- [Báo cáo kết quả](../mai-bench/runs/manual-03d-20261205-210413/report/results.md).
- [Đối chiếu với hướng dẫn](../mai-bench/runs/manual-03d-20261205-210413/report/manual-contract.json).
- [Kiểm tra dữ liệu đã thu](../mai-bench/runs/manual-03d-20261205-210413/verification.json).
- DB được sao lưu trước khi chạy tại `var/backups/before-manual-03d-20261205-210413.db`.

## Kết quả vận hành

| Camera | FPS nguồn | FPS AI đồng thời | Khung AI xử lý | ONNX p95 (ms) | Khung nguồn bị bỏ |
|---|---:|---:|---:|---:|---:|
| `file-mxac0ewi` / test | 25,000 | 21,549 | 6.671 | 24,009 | 1.070 |
| `file-mxagakmg` / đường | 25,001 | 21,325 | 6.595 | 24,157 | 1.137 |

Hai log telemetry đóng đầy đủ, không mất bản ghi. Khung nguồn bị bỏ do cơ chế lấy frame mới nhất được đếm riêng; không được diễn giải "không mất log" thành "xử lý đủ mọi frame". Replay offline kiểm tra đủ 7.500 + 7.550 = 15.050 frame nguồn, nhưng tốc độ replay không được dùng làm FPS vận hành.

Thu được **446 cảnh báo intrusion**: 413 ở lượt phát đầu, 33 ở lượt lặp tiếp theo. Đây là bản ghi do AI tạo, chưa phải 446 tình huống xâm nhập độc lập. Cả 446 sự kiện đều có `is_test=false`; tổng lịch sử tăng từ 6.152 lên 6.598. Camera, ROI, module, ngưỡng và lịch không đổi so với DB sao lưu. Ngưỡng thời gian intrusion vẫn là 0 giây theo cấu hình hiện có.

Ảnh bằng chứng: 446/446 tồn tại và đọc được. Video bằng chứng: 143/446 tồn tại, tương đương 32,06%; 303 cảnh báo thiếu clip với lỗi lưu "Hàng đợi clip đầy hoặc chưa có khung hình". Trong 143 clip hiện có, 13 clip mang cờ `partial`, 130 clip không mang cờ này. Kiểm tra bổ sung đọc được toàn bộ số khung khai báo của cả 143 clip; điều này không chứng minh nội dung đã bao phủ toàn bộ tình huống. Hash của 589 file ảnh/video hiện có đã được đối chiếu với bản xuất.

Tài nguyên thô là số đo **toàn máy**, không phải mức dùng riêng của ứng dụng: CPU trung bình 55,74%, GPU trung bình 48,23%, VRAM lớn nhất 1.817 MiB. Không dùng một đợt đo ngắn để kết luận khả năng mở rộng hoặc vận hành dài ngày.

## Đối chiếu đầu ra

Đã xuất `report/results.md`, `results.json`, `table6.csv`, `table6_strata.csv`, `mcnemar.csv`, `table7.csv`; các bảng native và `evidence-map.json` vẫn được giữ. `report/operational-summary.json` tổng hợp sự kiện, bằng chứng và đồng hồ. Log gốc, cadence, latency, sự kiện DB, trạng thái clip và tài nguyên nằm dưới `hooks/`, `live/`, `monitor/` của phiên.

Hai ảnh `fig5_candidate_*.jpg` được tạo bằng snapshot từ cache có hash hợp lệ và đã được xem lại. Đường tím là ROI cấu hình, các hộp/ID là kết quả replay. Ký hiệu O là tỷ lệ diện tích hộp chồng ROI của công cụ nghiên cứu gốc; luật native dùng điểm giữa đáy hộp. Làm mờ tự động còn có thể bỏ sót khuôn mặt; chưa xác minh vùng tại hiện trường. Ảnh giữ trạng thái candidate, cần duyệt trước khi công bố.

Baseline hiện tại được ghi đúng là `AI_MONITORING_EXPORTED` với ONNX + CentroidTracker + RuleEngine. Không đổi tên baseline cũ `C2_default` thành kết quả native. Không áp dụng patch YOLO PT/PostgreSQL của dự án cũ vào ứng dụng mới.

## Các phần còn thiếu theo hướng dẫn

- Nhãn ground truth độc lập, phủ đủ sự kiện và khoảng âm tính; hai người gán nhãn trên ít nhất 20% dữ liệu và kiểm tra kappa theo hướng dẫn. Không dùng cảnh báo AI làm nhãn.
- Đủ cỡ mẫu và phân tầng: ít nhất 139 tình huống test, che khuất/âm tính/nền theo protocol; chia validation/test theo phiên quay, không chia cùng một video sang hai tập.
- 5 lượt × 10 phút tại mỗi mức số camera để điền bảng khả năng mở rộng.
- Telegram chưa đo vì bot đang tắt. Không có mốc gửi thành công để công bố độ trễ Telegram.
- Máy báo nguồn giờ Local CMOS Clock chưa đồng bộ. Chỉ dùng đồng hồ monotonic cho FPS/thời gian suy luận; chưa có độ trễ camera vật lý đầu-cuối.
- Chưa đủ điều kiện tính Precision/Recall/F1, khoảng tin cậy, McNemar hoặc tạo đường PR từ validation. Các mục này ghi rõ chưa đo.
- Cần khắc phục hoặc chấp nhận và giải thích tỷ lệ thiếu clip trước một đợt nghiệm thu bằng chứng video.

Trạng thái cuối: **đã thu dữ liệu vận hành; dữ liệu khoa học chưa đầy đủ**. `output-check.json` tách rõ tính toàn vẹn của phiên thu khỏi điều kiện nghiệm thu. File Word hướng dẫn không bị sửa.

## Chạy lại có kiểm soát

Từ `C:/Work/PROJECTS/AI_Monitoring`:

```powershell
.\.venv\Scripts\python.exe scripts\collect_manual_bench.py
```

Mỗi lần chạy tạo thư mục phiên mới và bổ sung sự kiện thật vào lịch sử. `var/manual-bench-latest.txt` trỏ tới phiên mới nhất. Script yêu cầu cổng 8100 trống; nếu server đang chạy, `run-bench.ps1` báo lỗi trước khi tạo monitor, không tự dừng hoặc chạy chồng server. Script thu dữ liệu chỉ dừng server do chính nó tạo. Chi tiết tiền điều kiện và quy trình gán nhãn nằm trong `mai-bench/README.md`.
