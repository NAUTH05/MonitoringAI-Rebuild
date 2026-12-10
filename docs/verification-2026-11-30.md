# Kết quả kiểm chứng mốc 0.1

Ngày: 30/11/2026, Asia/Saigon. Thư mục: `C:/Work/PROJECTS/AI_Monitoring`.

## Kiểm thử tự động

| Kiểm tra | Kết quả |
| --- | --- |
| Python pytest | 27 ca qua; không có ca thất bại |
| Vitest frontend | 4 ca qua |
| TypeScript và Vite production build | Thành công |
| Ruff | Đã sửa thứ tự import và kiểm tra lại |
| Prettier | Các tệp `web/src` đạt kiểm tra định dạng |
| `pip check` | Không có phụ thuộc hỏng |

Pytest có một cảnh báo deprecation từ bộ `Starlette TestClient`/`httpx` đã cài; kiểm thử vẫn chạy qua. Chưa chuyển test client hoặc bỏ cảnh báo để che lỗi.

## Kiểm tra trên trình duyệt

Playwright CLI, Chromium, API QA cổng 8111 và thư mục dữ liệu tạm. Không tạo tài khoản/mẫu/sự kiện trong DB sử dụng thật.

- Trước lần gián đoạn: tự tạo tài khoản QA, thêm camera mô phỏng, vẽ/lưu đa giác, bật intrusion chạy thử, worker ACK phiên bản 2, mở ảnh sự kiện, ghi chú và chọn báo nhầm. Đóng chi tiết vẫn giữ camera và chế độ dữ liệu thử. Tắt dữ liệu thử: không hiện sự kiện mô phỏng.
- Lần kiểm tra cuối ngày 30/11: đăng nhập, 7 camera mô phỏng. Trang 1 có camera 01–04; trang 2 có 05–07. Tổng 7 được giữ nguyên, không cắt mất camera ngoài số ô.
- Mở biểu mẫu thêm camera, nhập mã có dấu gạch ngang; HTML `checkValidity()` trả về `true`. Không còn lỗi biểu thức pattern của Chromium.
- Kiểm tra viewport 390×844: `scrollWidth` và `innerWidth` đều 390. Đã xem ảnh kết quả.
- Console của phiên cuối có một lỗi mạng 401 dự kiến tại `/api/auth/me` khi chưa đăng nhập; sau đó đăng nhập thành công. Không phát hiện thêm lỗi console trong luồng kiểm tra này.

Ảnh minh chứng local (không đưa vào Git):

- `output/playwright/01-setup.png`: thiết lập tài khoản.
- `output/playwright/02-zone-editor.png`: vẽ vùng.
- `output/playwright/03-event-review.png`: xác minh sự kiện thử.
- `output/playwright/04-live-page-one.png`: trang đầu lưới.
- `output/playwright/05-live-page-two.png`: trang cuối còn ba camera.
- `output/playwright/06-mobile-live.png`: viewport nhỏ.

Các ảnh 01–03 thuộc lần kiểm tra trước; 04–06 thuộc lần cuối. Chỉ dùng chúng cho các hành vi thực sự được kiểm tra, không làm bằng chứng AI camera thật.

## Giới hạn của kết quả

Không kết nối camera thật, không nạp model ONNX, không đo FPS inference/CUDA/VRAM, không chạy soak 72 giờ hoặc pilot 7 ngày. `var/hardware-report.json` chỉ ghi phần cứng và có `ai_benchmarked: false`.

Kết quả này xác nhận bản nền tảng và workflow đã mô tả, không xác nhận toàn bộ tiêu chí nghiệm thu P0 hay khả năng vận hành production. Xem danh sách tồn đọng trong `docs/implementation-status.md`.
