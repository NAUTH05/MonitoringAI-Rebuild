# Môi trường ngày 14/12/2026

- Windows 11 x64, Core i5-11400H, 12 luồng, RAM 15,78 GiB. GeForce RTX 3050 Laptop 4.096 MiB, driver 621.47. Chrome 158.0.8127.108.
- Python 3.12, ONNX Runtime 1.23.2 CUDAExecutionProvider, model người và xe FP16, đầu vào 640, cấu hình `models/detector.json`. Giữ nguyên trọng số. API và worker chạy cùng tiến trình. Hai nguồn HEVC của máy demo cùng chia tải máy trong loạt đo. Các lượt thử có DB, khóa và bằng chứng riêng.
- Nhánh `codex/presentation-readiness`. Mốc mã `6424dc4ecdf39563c3baf4738616c1f38b9adb65` và bản lưu công việc trước tích hợp `157ca174f5e4943c08fd685160fe58daaa4b82b1`. Dùng mã trích từ mốc sau làm đối chứng. Xem bản hoàn thiện bằng `git rev-parse presentation-go2rtc-20261214^{commit}`.
- Bản phát hành [AlexxIT/go2rtc v1.10.0](https://github.com/AlexxIT/go2rtc/releases/tag/v1.10.0), mã nguồn `e220416fd477324be6d4e85491b1b2903a8bf4ee`. Kiểm tra SHA-256 của ZIP Windows và tệp thực thi sau giải nén. Các giá trị tham chiếu cho Windows và Linux x64 nằm ở [gateway_release.py](../../ai_monitoring/gateway_release.py). Chỉ Windows được chạy thử.
- File gốc `file-mxac0ewi` 2688×1520 và `file-mxagakmg` 2560×1440, HEVC khoảng 25 FPS. Nguồn phát thử RTSP dùng bản ghi đã chuẩn bị H.264 1280×724, 25 FPS, GOP 25, không B-frame và có bộ đếm trong ảnh. Cũng thử thay bằng 640×480, HEVC 640×362 và file MP4/H.264 riêng 1280×720, 30 FPS.

[Chạy lại ứng dụng và kiểm tra](../../docs/PRESENTATION_READINESS.md) · [Điều kiện đo](test-results.md) · [Đường dẫn trên máy thử](artifacts-inventory.md).
