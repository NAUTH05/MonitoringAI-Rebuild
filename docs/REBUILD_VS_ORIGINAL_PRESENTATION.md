# Hai kiến trúc MonitoringAI

Đối chiếu mã ngày 14/12/2026. Bản gốc Monitoring_AI nhánh `dev` ở `675c1da31d13d4d537845688ea6b3b8599cf36c9`. Rebuild trước gateway ở `157ca174f5e4943c08fd685160fe58daaa4b82b1`. Kết quả dưới đây áp dụng cho Rebuild trên Windows ở mốc `presentation-go2rtc-20261214`.

| Thành phần | Monitoring_AI | MonitoringAI-Rebuild |
|---|---|---|
| Giao diện | Next.js 15, React 19, Socket.IO, Go2RtcPlayer | React, Vite, TypeScript, WebSocket cùng ứng dụng, hai canvas cho video và lớp đánh dấu |
| API và dữ liệu | Express 4, TypeScript, Prisma, PostgreSQL | FastAPI, SQLAlchemy, SQLite, tệp bằng chứng trên đĩa |
| RTSP | go2rtc v1.9.14, WebRTC/MSE | go2rtc v1.10.0 tùy chọn, WebRTC cục bộ, MSE, JPEG dự phòng. Bản Rebuild trước đó dùng JPEG WebSocket. |
| MP4 và nguồn AI | Dịch vụ AI Python tách riêng | MP4/H.264 phát trực tiếp trong trình duyệt. VideoHub đọc file hoặc RTSP nội bộ, giữ khung mới nhất cho worker. |
| Suy luận | Ultralytics, YOLO dùng chung, có xử lý tư thế | ONNX Runtime, chọn CPU hoặc CUDA, hai model FP16 cho người và xe trên máy thử |
| Theo dõi | ByteTrack theo camera, có liên kết người và xe | Ghép theo lớp và khoảng cách điểm chân qua thời gian. Nhãn người có thể đang đi xe là ước lượng hình học. |
| Vùng cấm | Kiểm tra tiếp xúc vùng và trạng thái người, người đi xe | Đa giác chuẩn hóa người dùng tự vẽ, chọn vùng theo module, kiểm tra thời gian hiện diện từng track và phiên nguồn |
| Sự kiện | Dịch vụ AI gửi ảnh và clip về backend | Worker tạo sự kiện, lưu ảnh và clip theo nguồn. Nhiều sự kiện gần nhau có thể dùng chung đoạn video. |
| Telegram | Dispatcher gửi ảnh, xử lý thử lại và văn bản | Hàng đợi SQLite, trạng thái ảnh và video riêng, chống lặp, xử lý 429 và trường hợp chưa biết kết quả gửi |
| Vận hành | PM2 điều phối go2rtc, API, web và AI | Một lệnh chạy API, web đã build, worker và tiến trình con go2rtc. Hạn mức VideoHub mặc định hai nguồn giải mã. |

Mã đối chiếu phía gốc nằm ở `frontend/src/components/cameras/Go2RtcPlayer.tsx`, `backend/src/routes/cameras.ts`, `backend/src/services/telegram/telegram.dispatcher.ts`, `ai-cam/app/tasks/intrusion/`, `ai-cam/app/core/pose_tracking.py`, `ai-cam/app/services/evidence_session.py` và `ecosystem.local.config.js`. Phía Rebuild có `web/src/gateway.ts`, `web/src/preview.ts`, `ai_monitoring/gateway.py`, `video.py`, `runtime.py`, `inference.py` và `telegram.py`.

Cả hai có xử lý RTSP, theo dõi, phát hiện xâm nhập, bằng chứng và cảnh báo. Rebuild thay nhiều dịch vụ bằng một tiến trình ứng dụng và thay ByteTrack bằng bộ ghép nhẹ hơn. Điều này giảm số dịch vụ cần khởi động. Chưa chạy thử đối đầu hai dự án trên cùng máy. Tốc độ, bộ nhớ và độ chính xác tương đối giữa hai dự án đều **NOT MEASURED**. [Các số đo](../reports/presentation-readiness/performance-before-after.csv) chỉ so sánh hai đường phát của Rebuild.

## Bài trình bày khoảng một phút

> Hệ thống của em tách việc xem camera và việc nhận diện thành hai đường xử lý. Khi thêm camera IP, máy chủ đăng ký nguồn RTSP với go2rtc. Trên máy trình diễn, trình duyệt nhận video qua WebRTC. Nếu trình duyệt không hỗ trợ, hệ thống có thể chuyển sang MSE hoặc JPEG. Cùng lúc đó, VideoHub lấy khung hình mới nhất từ luồng nội bộ để ONNX nhận diện người và xe. Người dùng tự vẽ vùng cấm. Khi một đối tượng ở trong vùng đủ lâu, hệ thống tạo sự kiện, lưu ảnh và clip rồi xử lý cảnh báo theo cấu hình Telegram. Trong phép thử phát lại RTSP 25 khung hình mỗi giây, trình duyệt hiển thị khoảng 24,8 khung hình mỗi giây dù AI chỉ xử lý khoảng 5,8. Độ trễ trung vị từ bộ phát thử đến lúc vẽ hình giảm từ 491 xuống 32 mili giây. Em cũng chuẩn bị video MP4 để trình diễn khi mạng không ổn định.
