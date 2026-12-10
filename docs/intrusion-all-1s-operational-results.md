# Kết quả vận hành: xâm nhập tất cả đối tượng, 1 giây

Cập nhật: 2026-12-06T00:03:53+07:00 (Asia/Saigon).

## Phạm vi và quy tắc

Mọi người/phương tiện thuộc tập lớp đều được tính, không lọc người ngồi xe máy. Một đối tượng hiện diện liên tục trong ROI ít nhất 1,0 giây là một lượt; người và phương tiện được đếm riêng. Target=all, confidence=0.45, FPS=0 theo nguồn.

Model ONNX FP16 hiện có person/motorcycle/car/bus/truck. Chưa có lớp bicycle riêng; phải ghi xe đạp trong GT nếu xuất hiện để bộc lộ FN. Không suy đoán người bị che hoàn toàn trong xe.

Hai video hiện có chạy ở chế độ thật, ghi sự kiện thật; chỉ dùng làm dữ liệu exploratory/đo tải. Lặp video không tạo mẫu GT độc lập. Máy RTX 3050 Laptop 4096 MiB, hai model được bật; không chạy OCR.

## Telegram thật và bằng chứng

Chiến dịch: `C:\Work\PROJECTS\AI_Monitoring\mai-bench\runs\operations-all-1s-20261205-220137`. Trạng thái: MEASURED_RECOVERED. Cửa sổ tài nguyên được phục hồi: 299.974 giây; thống kê gửi bao gồm toàn bộ phiên server riêng, kể cả warmup.

| Chỉ số | Kết quả |
|---|---:|
| Sự kiện/lượt phân phối được lưu | 132 |
| Cooldown/chính sách bỏ qua | 115 |
| Lượt đủ điều kiện gửi | 17 |
| Ảnh được Bot API xác nhận | 17 |
| Video được Bot API xác nhận | 17 |
| Ảnh/video còn chờ | 0/0 |
| Tỷ lệ ảnh/video trên lượt đủ điều kiện | 100.00% / 100.00% |
| Tỷ lệ ảnh/video trên toàn bộ lượt đã lưu | 12.88% / 12.88% |

| Thời gian xác nhận luật → Bot API ACK | p50 (giây) | p95 (giây) | n |
|---|---:|---:|---:|
| Ảnh | 2.91 | 9.67 | 17 |
| Video | 8.58 | 14.83 | 17 |

| Bot API request round-trip | p50 (ms) | p95 (ms) |
|---|---:|---:|
| Ảnh | 1893.27 | 5201.27 |
| Video | 1532.04 | 3535.04 |

Đã giải mã 132/132 ảnh và 71/71 file video vật lý tới hết file. 132/132 sự kiện có video ready; 9 tham chiếu clip partial, 0 sự kiện thiếu video ready. Nhiều cảnh báo gần nhau cùng camera có thể tham chiếu chung clip. Clip ngữ cảnh 2 FPS không âm thanh.

ACK là Telegram Bot API chấp nhận, chưa đo lúc hiển thị/đọc trên điện thoại. Khoảng xác nhận luật→ACK dùng đồng hồ máy; API round-trip dùng đồng hồ đơn điệu. Đồng hồ hệ thống chưa có bằng chứng đồng bộ NTP, không diễn giải thành độ trễ camera vật lý→điện thoại. Mẫu gửi nhỏ và giữ cooldown 30 giây; đây không phải thử nghiệm năng lực gửi cực đại của Telegram.

Sai lệch giao thức đã lưu: lần ghi progress.json cuối bị Windows khóa file. Server đóng nhẹ nhàng; không có post-roll/drain 6 giây như kế hoạch. Đã đối chiếu log logger COMPLETE, 0 bản ghi rơi, hash mã nguồn giữ nguyên, hàng đợi gửi trống và giải mã bằng chứng trước khi phục hồi. Giữ nguyên trạng thái FAILED gốc và receipt MEASURED_RECOVERED; không gửi lại tin khi phục hồi.

### Cửa sổ Telegram sau warmup

Phân tích riêng 299.974 giây sau warmup: 116 lượt phân phối, 101 cooldown, 15 đủ điều kiện; 15 ảnh và 15 video được xác nhận. Trung vị xác nhận luật→ACK: ảnh 2.86 giây, video 8.29 giây; p95 lần lượt 10.33/15.18 giây. File gốc: telegram-2cam/measurement_window/live/delivery_summary.json. Các bảng phía trên dùng toàn phiên có warmup; không gộp hai mẫu như các phép thử độc lập.

Cấu hình Telegram đo riêng nâng mức intrusion lên High để qua bộ lọc bot. Cấu hình chính vẫn Medium, trong khi bot lọc từ High: muốn gửi mọi xâm nhập ở hệ thống chính, hãy đặt severity camera >= ngưỡng bot trong giao diện. Không thay token/đích gửi/bộ lọc bot.

## Đo tải máy

Chiến dịch: `C:\Work\PROJECTS\AI_Monitoring\mai-bench\runs\operations-all-1s-20261205-221039`. Trạng thái MEASURED; đã khép 10/10 lần đo tải. Mỗi lần khởi động server mới, warmup 30 giây và đo ít nhất 600 giây. Luân phiên 1/2 luồng, 5 lần cho mỗi mức. Đợt một luồng luân phiên chọn hai video hiện có (3 lần video A, 2 lần video B).

| Luồng | Lần hợp lệ | Trạng thái | FPS/luồng trung bình ± SD | p95 ONNX trung bình (ms) |
|---|---:|---|---:|---:|
| 1 | 5 | MEASURED | 22.60 ± 3.55 | 50.11 |
| 2 | 5 | MEASURED | 12.19 ± 2.52 | 58.98 |

Tài nguyên đo trên toàn máy, bao gồm hệ điều hành và các tiến trình đồng thời; không gọi là tài nguyên riêng tiến trình AI. FPS là tốc độ xử lý đạt được, không gán cứng 15 FPS. p95 ONNX lấy camera chậm nhất mỗi lần, sau đó trung bình giữa các lần. Không suy diễn đã đo hơn 2 luồng trên capture_limit=2.

| Lần đo | Luồng | CPU trung bình (%) | GPU trung bình (%) | RAM trung bình (GiB) | VRAM đỉnh (MiB) |
|---|---:|---:|---:|---:|---:|
| cams1-r1 | 1 | 25.19 | 34.96 | 13.51 | 1763 |
| cams2-r1 | 2 | 38.61 | 37.67 | 12.90 | 1692 |
| cams1-r2 | 1 | 24.92 | 35.34 | 12.72 | 1684 |
| cams2-r2 | 2 | 57.58 | 37.37 | 12.27 | 2516 |
| cams1-r3 | 1 | 60.25 | 51.67 | 13.73 | 2672 |
| cams2-r3 | 2 | 78.79 | 46.47 | 14.21 | 2596 |
| cams1-r4 | 1 | 74.40 | 55.59 | 13.11 | 2855 |
| cams2-r4 | 2 | 58.20 | 43.89 | 11.59 | 2822 |
| cams1-r5 | 1 | 38.62 | 40.67 | 11.30 | 1948 |
| cams2-r5 | 2 | 45.59 | 45.69 | 10.32 | 1821 |

| Lần đo | FPS/luồng thấp nhất–cao nhất | Khung xử lý | Capture bỏ qua | Tỷ lệ bỏ qua quan sát (%) |
|---|---:|---:|---:|---:|
| cams1-r1 | 25.00–25.00 | 15010 | 1 | 0.01 |
| cams2-r1 | 14.84–14.96 | 17896 | 12119 | 40.38 |
| cams1-r2 | 24.99–24.99 | 15008 | 4 | 0.03 |
| cams2-r2 | 12.18–12.23 | 14657 | 15345 | 51.15 |
| cams1-r3 | 21.67–21.67 | 13015 | 1994 | 13.29 |
| cams2-r3 | 8.21–8.21 | 9860 | 20113 | 67.10 |
| cams1-r4 | 16.75–16.75 | 10060 | 4954 | 33.00 |
| cams2-r4 | 11.95–11.96 | 14358 | 15656 | 52.16 |
| cams1-r5 | 24.60–24.60 | 14774 | 237 | 1.58 |
| cams2-r5 | 13.66–13.68 | 16418 | 13589 | 45.29 |

Bản chụp chẩn đoán riêng trong cams2-r4: GPU 85.62 °C, SW Thermal Slowdown Active. Đây là quan sát tại một thời điểm, không phải chuỗi nhiệt độ cho cả chiến dịch và không đủ quy toàn bộ độ giảm FPS cho nhiệt. Giữ tất cả lần đo và độ lệch chuẩn; kết quả phản ánh điều kiện máy thực tế trong phiên này, chưa chứng minh FPS ổn định khi chạy dài. File đối chiếu: gpu-diagnostic-during-cams2-r4.txt/.csv.

Kiểm tra bằng chứng sau khi đóng toàn bộ phép đo: PASS. 1831/1831 ảnh đọc được; 1831/1831 sự kiện có video ready; 1052/1052 clip vật lý được giải mã đến hết và lưu SHA-256. Có 162 tham chiếu clip được đánh dấu partial (thiếu ngữ cảnh trước/sau, ngắt quãng khung hoặc bị đóng đoạn). Giải mã thành công không đồng nghĩa đủ toàn bộ ngữ cảnh 3 giây trước + 5 giây sau; giữ cờ partial riêng với clip lỗi/thiếu. Số liệu bằng chứng bao gồm toàn bộ 10 phiên server (cả warmup và thời gian khép clip), không chỉ cửa sổ tài nguyên 600 giây; tách khỏi phiên Telegram. File gốc: load_evidence_verification.json và evidence_verification.json trong từng lần đo.

Kiểm tra kết thúc: PASS; 15 log camera đóng COMPLETE, 0 bản ghi logger rơi. Đã đối chiếu model/config, video gốc và ROI bằng SHA-256; hash runtime/benchmark được kiểm tra riêng trong load_evidence_verification.json. Lịch sử hệ thống chính giữ 6739/6739 sự kiện; phát sinh thêm 0 sự kiện trong DB chính. Cổng 8100/8101 đang lắng nghe tại lúc kiểm tra: False/False. Biên bản: final_verification.json.

Capture bỏ qua là chênh lệch bộ đếm khung không được worker xử lý trong cửa sổ đo, không phải mất gói mạng. Tỷ lệ quan sát = bỏ qua/(đã xử lý + bỏ qua), tổng qua các camera. Nguồn vẫn phát theo FPS gốc; khi worker không theo kịp, nó lấy khung mới thay vì làm chậm video. Vì vậy F1 realtime cần được đo riêng trên GT, kể cả các tình huống bị bỏ khung.

## Độ chính xác và việc bàn giao nhãn

Độ chính xác: WAITING_FOR_INDEPENDENT_DATA / NOT MEASURED. Chưa có nhãn thật nên chưa có TP/FP/FN/F1 hay kết luận độ chính xác. Số cảnh báo thật và gửi thành công không chứng minh phát hiện đúng.

Khi có GT, tách đánh giá offline đủ khung khỏi đánh giá server realtime một lượt đầy đủ. Replaying đủ khung không thay thế phép đo F1 realtime khi hai luồng bị bỏ khung. MAI-BENCH đã có kiểm tra generation/PTS/phiên logger đóng cho nhánh live; chưa chạy nhánh này với GT.

Bạn phụ trách phần 3: video nguyên gốc, ROI chốt trước, VAL/TEST theo phiên, nhãn A/B độc lập và phân xử cuối. Hướng dẫn và phím gán nhãn ở docs/intrusion-all-1s-protocol.md; bộ dữ liệu ở mai-bench/studies/intrusion-all-1s-v1. Tôi kiểm tra readiness/kappa và chạy đánh giá khi bạn bàn giao; không dùng kết quả AI làm ground truth.

Các file DB/secret.key trong state chứa cấu hình riêng: không đưa vào gói số liệu công khai. Dùng CSV/JSON tổng hợp đã kiểm tra và các bản export cấu hình/ROI không chứa token.
