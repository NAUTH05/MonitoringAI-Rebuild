# Kiểm chứng bản 0.2.0

Ngày 05/12/2026, giờ Việt Nam. Windows, Python 3.12, Node.js 24. Dữ liệu thử dùng DB tạm; không gieo tài khoản/camera QA vào DB vận hành. Không tải model hoặc sử dụng token của dự án tham khảo.

## Kết quả tự động

| Lệnh | Kết quả |
| --- | --- |
| `.venv\Scripts\python.exe -m pytest -q` | 42 passed, 20,46 giây |
| `.venv\Scripts\python.exe -m ruff check ai_monitoring tests scripts` | Đạt |
| `.venv\Scripts\python.exe -m ruff format --check ai_monitoring tests scripts` | 41 file đã đúng định dạng |
| `npm.cmd test` trong `web` | 4 passed |
| `npm.cmd run build` trong `web` | TypeScript và Vite build thành công, phiên bản 0.2.0 |

Pytest có một cảnh báo deprecation từ Starlette TestClient về httpx, không làm thất bại kiểm thử. Editable package trong `.venv` đã cập nhật thành 0.2.0.

Các kiểm tra mới bao phủ:

- Bật/tắt và xoá camera: kiểm tra phiên bản, thao tác lặp, thu hồi decoder, không snapshot/probe khi tắt, giữ ảnh/sự kiện và xuất lịch sử, từ chối tái dùng ID đã xoá.
- Video local: nhập đường dẫn, tải binary lên server, kiểm tra codec, dọn file tải lỗi, loại URL/đường dẫn tương đối/UNC, ẩn đường dẫn khỏi API trả về.
- Bộ giải mã: FPS theo clock, tạm dừng, tiếp tục, EOF, phát lại và phát lặp; dừng thread sau dùng.
- Khung hình video thật qua detector giả lập và bộ quy tắc: lưu vị trí/lượt phát, tách dữ liệu thử, không tạo hàng đợi Telegram, đóng sự kiện khi tạm dừng và trước lượt lặp mới. Detector giả lập chỉ kiểm tra điều phối, không đánh giá độ chính xác AI.
- Encoder FFmpeg thật: tạo H.264, mở lại bằng OpenCV, xác nhận 2 FPS; mẫu AI 1 FPS vẫn giữ đúng thời gian clip. API video có xác thực, HTTP Range và kiểm tra đường dẫn bằng chứng.
- Telegram qua HTTP mock: token mã hoá/không lộ, xác minh và vô hiệu hoá sau đổi token, gửi thử/rate limit, ảnh rồi video multipart, retry 429 không gửi lại ảnh đã xác nhận, quy tắc mới áp dụng cả hàng đợi cũ, camera xoá thì bỏ qua, dữ liệu thử bị loại, clip thiếu báo một phần, lỗi token và đường dẫn không lộ bí mật.
- Tiến trình: chạy CLI thật trên cổng tạm và dừng bằng Windows PowerShell 5; không tắt tiến trình Python khác, từ chối PID không thuộc dự án và gọi stop lại an toàn.

## Kiểm tra trình duyệt

Playwright CLI dùng máy chủ QA cổng 8111, DB/thư mục dữ liệu tạm độc lập. Video QA tổng hợp 640×360, 10 FPS, 30 giây, có nhãn tổng hợp.

1. Tạo tài khoản QA và thêm nguồn file bằng đường dẫn tuyệt đối; metadata video xuất hiện trong thư viện.
2. Tạo camera với phát lặp, mở cấu hình và thấy preview thực từ video tổng hợp.
3. Tạm dừng tại khoảng giây 18/30; kiểm tra điều khiển tiếp tục/phát lại xuất hiện.
4. Tắt camera, xác nhận trạng thái đã tắt; xoá có xác nhận, camera biến mất khỏi danh sách.
5. Mở Telegram, biểu mẫu thêm bot và giao diện tối. Không lưu token thật, không verify/gửi thử ra mạng.
6. Kiểm tra viewport 390×844: chiều rộng tài liệu và viewport đều 390, biểu mẫu không tràn ngang.

Ảnh QA được lưu cục bộ, không đưa vào Git:

- `output/playwright/07-local-video-form.png`
- `output/playwright/08-local-video-paused.png`
- `output/playwright/09-telegram-dark.png`
- `output/playwright/10-telegram-mobile.png`

Snapshot ban đầu có thể trả 503 trong lúc decoder khởi tạo; preview đã phục hồi và phát sau đó. Không dùng video tổng hợp hoặc ảnh này làm bằng chứng nhận diện camera thật.

## Trạng thái sau kiểm tra và giới hạn

Đã đóng trình duyệt QA và gọi `scripts/stop.ps1 -Port 8111`; máy chủ tạm kết thúc bình thường và dọn dữ liệu. Kiểm tra cuối không có listener ở cổng 8100/8111, thư mục `var/run` không còn hồ sơ server. Demo chính không được khởi chạy lại.

Chưa có model ONNX và camera hiện trường để đánh giá AI/CUDA, RTX 3050 4 GB, tải liên tục hoặc độ chính xác biển số. Chưa gửi qua Telegram thật vì chưa có token/Chat ID được cấu hình. Preview là JPEG polling; clip lấy mẫu 2 FPS, không âm thanh, không thay thế video gốc liên tục. Cách sử dụng tại [README](../README.md), trạng thái đầy đủ tại [mốc 0.2](implementation-status.md).
