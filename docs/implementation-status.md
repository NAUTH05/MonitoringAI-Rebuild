# Mốc triển khai 0.2 + detector ONNX — camera, video local và bằng chứng

Cập nhật ngày 05/12/2026, giờ Việt Nam. Tiếp tục kế hoạch v1.1 và bổ sung nguồn video có sẵn, quản lý vòng đời camera, giao diện tối, script dừng và Telegram. Bổ sung detector ONNX người/xe theo yêu cầu mới; xem [kiểm chứng ONNX](onnx-integration-2026-12-05.md). Không sửa nội dung bản kế hoạch lịch sử hoặc mã nguồn dự án tham khảo. Demo được giữ ở trạng thái dừng sau kiểm tra.

## 1. Kết quả theo lớp

| Lớp | Hiện có | Chưa xác nhận/hoàn tất |
| --- | --- | --- |
| Web | React/TypeScript, giao diện tối, camera/cấu hình/vùng/sự kiện/báo cáo/người dùng/hệ thống/Telegram | Kiểm thử đầy đủ trên nhiều trình duyệt và thiết bị |
| Camera | RTSP mã hoá, decoder chung, reconnect; bật/tắt/xoá giữ lịch sử | Camera thật, gateway WebRTC/HLS, đồng bộ main/sub |
| Video local | Import đường dẫn hoặc upload, thư viện, phát theo FPS gốc, lặp, tạm dừng/tiếp tục/phát lại, dùng chung module AI | Seek/tốc độ tuỳ chỉnh, phát đủ FPS/âm thanh trên trình duyệt |
| Module | Registry/schema, năm module (thêm người/xe), state theo camera/track, lịch, phiên bản và ACK | Ngưỡng hiện trường và tracker nâng cao |
| Model | Hai ONNX FP16 người/xe, nhãn tùy biến, SHA256, CUDA, OCR tùy chọn và tách lỗi | Ground truth, rider/tư thế chuyên biệt, chất lượng OCR/biển hai dòng |
| Sự kiện | Ảnh gốc, clip H.264 lấy mẫu trước/sau, trạng thái, sửa OCR, audit, dữ liệu thử riêng | Crop chuyên biệt, clip từ video nén gốc và đồng bộ main/sub |
| Telegram | Bot được mã hoá, verify/test, phạm vi/quy tắc, hàng đợi DB, ảnh rồi video, retry/chống lặp và nhật ký | Kiểm tra gửi thật với token/Chat ID được cấu hình |
| Báo cáo | Lọc, tổng hợp, phân biệt thử/thật, job CSV/quyền tải | Khoảng gián đoạn bền vững, báo cáo chất lượng hiện trường, XLSX/PDF |
| Vận hành | Heartbeat, DB local, hạn mức giải mã, trạng thái lỗi model, stop có xác minh tiến trình | Tách tiến trình AI, retention, backup/restore, migration và soak test |

Đã kiểm tra luồng bằng mô phỏng và video tổng hợp, mã hoá H.264 thực và Telegram qua HTTP mock. Đây là kiểm thử điều phối/quy tắc/UI, không phải đánh giá chất lượng nhận diện hoặc gửi Telegram thật.

## 2. Quyết định triển khai ban đầu

- Một kho mã nguồn; `ai_monitoring/modules` chứa module, `core` chứa geometry/state/schedule, `api` phục vụ web, `runtime.py` điều phối.
- Runtime dùng chung bundle detector và reader tùy chọn; khi chưa có model, camera thật không được ACK là đang phân tích thành công. ACK chỉ xác nhận phiên bản cấu hình đã nạp; không phải camera đã online hay mô hình đã đạt chất lượng.
- Camera mô phỏng luôn là dữ liệu thử. Video file mặc định là nguồn vận hành thật, dùng detector ONNX, tạo sự kiện/báo cáo/Telegram như RTSP; có thể chủ động bật Chạy thử. FPS mặc định 0 theo nguồn, bỏ trần 15 FPS; thông số thực đo và khung bị bỏ hiện ở trang Hệ thống.
- SQLite/WAL là lựa chọn phát triển local, khác PostgreSQL mục tiêu trong kế hoạch. SQLAlchemy giữ đường cấu hình PostgreSQL nhưng chưa kiểm thử dịch vụ này.
- Preview dùng giải mã CPU và JPEG polling. Giới hạn mặc định hai nguồn RTSP/file được giải mã đồng thời; camera khác vẫn có trong danh sách và hiển thị tình trạng giới hạn. Chưa có bộ điều phối nguồn vượt ngân sách cho vận hành nhiều camera.
- Video file phát theo PTS của decoder; AI bám theo nguồn hoặc giới hạn riêng nếu cấu hình FPS dương. Tạm dừng/phát lại/phát lặp xoá trạng thái theo dõi cũ; sự kiện giữ vị trí trong file và lượt phát. Điều khiển phiên phát dùng chung trên server. Khi tắt/xoá nguồn, decoder và trạng thái AI được thu hồi.
- Xoá camera giữ ảnh/clip, lịch sử, audit và quyền xem lịch sử; ID đã xoá không tái sử dụng. Xoá camera không xoá video gốc hoặc thư viện video.
- Clip lấy từ khung hình AI đã xử lý: tối đa 640×360, 2 FPS, không âm thanh, khoảng 3 giây trước/5 giây sau. Hàng đợi giới hạn bốn clip, một encoder; thiếu ngữ cảnh hoặc gián đoạn được ghi rõ. FFmpeg chạy ngoài luồng AI.
- Telegram dùng worker riêng và hàng đợi DB: gửi ảnh rồi chờ clip, lưu ID tin đã xác nhận, retry có hạn và tuân thủ 429. Thiếu clip báo gửi một phần. Trước mỗi lần gửi kiểm tra lại bot, người nhận, quy tắc và camera còn được phép. Mất phản hồi có thể gây tin trùng khi retry.
- Bản 0.2 chỉ thêm bảng, không thay cột hiện có của 0.1; chưa có hệ thống migration phiên bản đầy đủ.
- Lưới phân trang thay vì lấy cố định N camera đầu tiên. Đã có kiểm thử truy cập đủ 19 camera qua 5 trang ở mức 4 ô.
- Mất dấu không được cộng thành thời gian đứng yên. Khi đóng sự kiện, dùng mốc quan sát gần nhất; khi khởi động sau gián đoạn, không tự kéo dài sự kiện đến giờ khởi động.
- Thử nghiệm được gộp trong cùng runtime để tránh nhân đôi model. Tách tiến trình API/AI và supervisor còn ở mốc tiếp theo.

## 3. Hợp đồng model hiện hỗ trợ

Bộ ONNX người/xe được cài có chủ đích theo yêu cầu, manifest `models/detector.json`; không tải trọng số ngầm. Các số đo và giới hạn được ghi riêng trong [tích hợp ONNX](onnx-integration-2026-12-05.md).

### Detector

- File ONNX do người triển khai cung cấp; quyền sử dụng cần được xác minh.
- Đầu vào một tensor NCHW RGB, batch 1, kích thước theo input model, float32 hoặc float16, chuẩn hóa chia 255; adapter letterbox đầu vào.
- Đầu ra raw detection kiểu YOLOv8/v11: `[1, 4+C, N]`, không kèm NMS. Bốn giá trị đầu là tâm/kích thước theo pixel đầu vào.
- Bundle dùng nhãn khai báo riêng: person 0; model xe: motorcycle 0, car 1, bus 2, truck 3. Kiểm tra SHA256 và số lớp; không dùng mapping COCO cho bundle. Adapter single-model cũ vẫn hỗ trợ COCO.
- Quan hệ `rider_candidate` suy ra từ hộp người/xe hai bánh; không phải lớp tư thế được model học.
- ONNX phân loại/segmentation/pose/end-to-end NMS không nằm trong hợp đồng này.

### Biển số và OCR

- Detector biển ONNX cùng dạng raw trên, một lớp biển ở index 0.
- OCR RGB NCHW float32, đầu ra `[1,T,C]`, giải mã CTC greedy. File JSON cấu hình phải có `characters` là danh sách đúng thứ tự C lớp, bao gồm ký hiệu blank, và `blank_index`.
- Có thể khai báo `width`, `height`, `mean`, `std`; mặc định 160×48 và mean/std 0.5. Phải đối chiếu với model thật, không áp mặc định cho mọi mô hình.
- OCR hiện nhận ảnh cắt từ luồng phân tích, chưa có lấy ảnh main độ phân giải cao và đồng bộ với sub. Chưa nghiệm thu biển Việt Nam một/hai dòng hoặc tình huống xe nhanh.

Chọn `CAMAI_DETECTOR_CONFIG` (hoặc `CAMAI_DETECTOR_MODEL` cho model COCO đơn), `CAMAI_PLATE_MODEL`, `CAMAI_OCR_MODEL`, `CAMAI_OCR_CONFIG`, `CAMAI_PROVIDER` rồi khởi động lại. Khi thiếu runtime/provider/model, UI hiển thị lỗi hoặc chưa sẵn sàng; không tạo kết quả giả để lấp chỗ trống.

## 4. Kiểm chứng

Các lệnh ở README là nguồn kiểm tra tái lập. Bộ kiểm thử bao phủ:

- Điều kiện dwell, chuyển động, ngược chiều, consensus OCR, khoảng mất quan sát và reset phiên bản.
- Lịch qua đêm, hình tự cắt/không có diện tích, state tách camera.
- Khởi tạo tài khoản, CSRF/origin, mã hóa và che bí mật, quyền xem/xác minh/xuất.
- Camera nhiều hơn số ô, vùng đang sử dụng, xung đột phiên bản, saved khác applied và thiếu model không có ACK giả.
- Tách thử/thật, OCR gốc sau nhiều lần sửa, tìm biển có dấu phân cách, chưa đọc bền vững và idempotency.
- CSV chống công thức; phạm vi camera của export không mở rộng khi có cấp quyền mới.
- Frontend phân trang không làm mất camera, ưu tiên bố cục cũ vẫn giữ camera mới, bộ lọc và số trang không hợp lệ.
- Bật/tắt/xoá có kiểm tra phiên bản, giữ bằng chứng và xuất lịch sử sau xoá, không tái dùng ID.
- Import/upload, codec không hợp lệ, clock/pause/EOF/restart/loop, khung hình file qua detector giả lập và quy tắc, tách dữ liệu thử.
- Mã hoá H.264 thực, tải clip có xác thực/HTTP Range, chặn truy cập tệp ngoài thư mục bằng chứng.
- Telegram mã hoá token, scope/quyền, gửi ảnh/video multipart, retry 429 không gửi lại ảnh, lỗi clip/token, loại dữ liệu thử.
- Khởi chạy CLI thật, dừng bằng Windows PowerShell 5, giữ nguyên tiến trình Python khác và từ chối PID không khớp.

Kiểm tra trình duyệt ngày 05/12 trên DB QA tạm: tạo nguồn từ video có sẵn → preview phát → tạm dừng → tắt camera → xoá camera → mở Telegram và biểu mẫu bot. Đã xem giao diện desktop và viewport 390 px, không tràn ngang. Không nhập token thật hoặc gửi tin ra Telegram. Chi tiết ở [kiểm chứng 0.2](verification-2026-12-05.md); kết quả trước đó ở [kiểm chứng 0.1](verification-2026-11-30.md). Ảnh QA ở `output/playwright/`, không đưa vào Git.

## 5. Tồn đọng để hoàn thiện P0

1. Chọn gateway qua benchmark và hoàn tất live video/browser codec, preview đủ FPS.
2. Có camera/video và model hợp đồng rõ; đo 1 → 2 camera trên RTX 3050, tải OCR đột biến, nhiệt và VRAM; chốt FPS theo hiện trường.
3. Tracker phù hợp che khuất/đông xe, đồng bộ main/sub, ảnh/crop biển rõ và bộ dữ liệu nghiệm thu độc lập.
4. Clip trước/sau từ video nén gốc, retention/hết hạn, timeline và khoảng gián đoạn bền vững.
5. Migration DB, retention, backup/restore có kiểm chứng, tách tiến trình AI/supervisor và tái nạp model có kiểm soát.
6. Kiểm tra Telegram thật sau cấu hình bot; bổ sung cảnh báo vận hành/đẩy thông báo UI, hoàn tất workflow chưa lưu khi back/forward, chạy thử 72 giờ/pilot 7 ngày.

Đã chọn bộ ONNX người/xe theo yêu cầu và bổ sung công cụ benchmark/đánh giá. Chưa huấn luyện lại, đo camera thật hoặc có bộ ground truth độc lập; xem phạm vi kiểm chứng trong tài liệu ONNX. Không dùng kết quả kiểm thử phần mềm để suy ra độ chính xác AI.


## Bổ sung MAI-BENCH, 05/12/2026

Clone bộ công cụ của giáo viên vào `mai-bench/`, chuyển native adapter sang AI_Monitoring ONNX/CentroidTracker/RuleEngine và SQLite readonly. Có script cài/chạy benchmark, monitor tự đóng khi dừng server, xuất camera/ROI/dataset, đo live, thu sự kiện/bằng chứng, replay PTS/cadence và bảng cho Word. Các C0–C5 là quy tắc nghiên cứu lịch sử; baseline ứng dụng hiện tại có tên riêng. Xem [hướng dẫn](../mai-bench/README.md) và [kiểm chứng](mai-bench-integration-2026-12-05.md). Độ chính xác hiện trường chưa được xác lập khi chưa có nhãn ground truth độc lập.
