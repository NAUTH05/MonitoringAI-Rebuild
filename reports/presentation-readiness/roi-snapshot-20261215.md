# Ảnh nền vùng xâm nhập trên CAMERA_IP · 15/12/2026

Đã tái hiện lỗi và kiểm tra bản sửa trên camera IP vật lý qua go2rtc. Mã gốc trên nhánh `dev` ở commit `584dd93`. Thư mục làm việc sạch trước khi sửa. Các thao tác vẽ, lưu và bật AI dùng bản sao cấu hình có cơ sở dữ liệu riêng.

## Nguyên nhân

Mở **Vùng** gửi `GET http://localhost:8100/api/cameras/test-camera-ip/snapshot?t=0`. Trình duyệt đã gửi cookie `camai_session` cùng nguồn. ID camera đúng và camera đang bật. Cả lần mở và lần bấm **Ảnh nền mới** đều trả HTTP 503, `application/json`, 99 byte. API báo đã đạt giới hạn luồng giải mã và yêu cầu đóng camera khác hoặc chờ 20 giây. Console ghi nhận 503, ảnh có kích thước tự nhiên 0 × 0. Không có lỗi CORS hay lỗi xác thực. go2rtc đã đăng ký luồng phụ và Live View vẫn phát WebRTC 352 × 288 ở khoảng 8,44 FPS.

Hai MP4 đang chạy AI đã dùng hết hai bộ giải mã của VideoHub. Trong `ai_monitoring/api/cameras.py`, `snapshot_frame()` chỉ gọi `VideoHub.get()` một lần. Khi hết chỗ hoặc chưa có khung hình đầu tiên, API trả lỗi ngay. `ZoneEditor` trong `web/src/pages/CameraConfig.tsx` gán URL trực tiếp cho thẻ ảnh nên trình duyệt hiển thị biểu tượng ảnh hỏng khi nhận JSON.

## Các tệp đã thay đổi

| Tệp | Thay đổi |
| --- | --- |
| `ai_monitoring/video.py` | `Source.recent_frame()`, `VideoHub._source()` và `snapshot()` dùng chung khung hình theo camera, giữ vị trí MP4 tạm dừng, chờ tối đa 12 giây và bỏ khung đơn lẻ sau gián đoạn RTSP. Khi hết chỗ, chỉ cấp thêm tối đa một bộ giải mã cho ảnh tĩnh và thu hồi sau 20 giây không dùng. |
| `ai_monitoring/api/cameras.py` | `snapshot_frame()` kiểm tra quyền và nguồn, nhả kết nối cơ sở dữ liệu khi chờ, kiểm tra lại quyền và phiên bản cấu hình trước khi mã hóa JPEG ngoài khóa AI. Trả `no-store`, từ chối ảnh rỗng và ẩn thông tin kết nối khi lỗi. |
| `ai_monitoring/api/preview.py` | `stream()` xử lý việc trình duyệt đóng WebSocket khi chuyển sang tab Vùng, tránh đóng kết nối lần thứ hai. |
| `web/src/snapshot.ts` | `fetchSnapshot()` và `useZoneSnapshot()` gửi cookie cùng nguồn, kiểm tra HTTP, loại dữ liệu, nội dung và kích thước ảnh. Hủy yêu cầu cũ, giới hạn 15 giây, thu hồi URL tạm. |
| `web/src/pages/CameraConfig.tsx` | `CameraConfig` và `ZoneEditor` gắn ảnh với đúng camera, hiển thị tiến trình và nút Thử lại. Chỉ nhận điểm khi ảnh hợp lệ. Làm mới hoặc lỗi tải giữ nguyên bản vẽ. |
| `web/src/styles.css` | Giữ tỉ lệ tự nhiên của ảnh và để lớp SVG phủ đúng ảnh trên màn hình hẹp lẫn rộng. |
| `tests/test_snapshot.py` | Kiểm tra quyền, nguồn, JPEG, tải đồng thời, giới hạn bộ giải mã, mất kết nối, khôi phục và vị trí MP4. |
| `web/src/snapshot.test.ts` | Kiểm tra cách gửi yêu cầu và xử lý mã lỗi, dữ liệu rỗng hoặc sai định dạng. |
| `scripts/roi_snapshot_e2e.js` | Kiểm tra bằng Playwright trên hai camera mô phỏng ở cổng 8111, bao gồm lưu, tải lại, đổi camera, ảnh hỏng và hủy yêu cầu chậm. |
| `docs/PRESENTATION_READINESS.md` | Cập nhật hướng dẫn lấy ảnh, giới hạn AI và cách thử lại khi đổi nguồn. |

Ứng dụng vẫn xác thực bằng `current_user()` trong `ai_monitoring/api/deps.py` và phân quyền bằng `find_camera()`. Hàm `capture_args()` trong `ai_monitoring/media.py` ưu tiên luồng go2rtc đã đăng ký. ROI lưu dưới dạng JSON trong `Camera.zones` ở `ai_monitoring/db.py`. Tải ảnh chỉ đọc dữ liệu. Nút lưu mới gửi `PUT /api/cameras/{id}/zones`.

## Kết quả trên phần cứng thật

Trong lúc hai MP4 vẫn chạy, trình duyệt nhận `GET /api/cameras/test-camera-ip/snapshot` với `Cache-Control: no-store`. Các số đo dưới đây thuộc cùng một lượt vẽ và lưu. Thời gian tính từ khi bấm nút đến khi ảnh hiển thị.

| Thao tác | HTTP và loại ảnh | Kích thước | Byte | Số khung | Thời gian |
| --- | --- | --- | ---: | ---: | ---: |
| Mở Vùng | 200 image/jpeg | 352 × 288 | 10.243 | 1 | 4.243 ms |
| Ảnh nền mới | 200 image/jpeg | 352 × 288 | 10.712 | 34 | 86 ms |
| Tải lại và mở Vùng | 200 image/jpeg | 352 × 288 | 10.719 | 38 | 469 ms |

- Trình duyệt hiển thị đúng ảnh. Vẽ 4 đỉnh, giữ vùng, làm mới và lưu thành công với HTTP 200. Sau khi tải lại, JSON khớp hoàn toàn với dữ liệu vừa lưu. Các đỉnh lệch dưới 1 pixel ở chiều rộng 1.420 và 390 pixel. Ảnh minh chứng lưu riêng trên máy tại `output/roi-20261215/roi-reloaded.png`.
- Sáu yêu cầu lấy ảnh trong khoảng 20 giây đều trả 200, số khung tăng từ 1 lên 156 và thế hệ nguồn giữ nguyên. Live View sau khi lưu vẫn phát WebRTC khoảng 8,05 FPS, hiển thị đúng 4/4 đỉnh và hai MP4 tiếp tục chạy.
- Để kiểm tra AI, đã tạm tắt một MP4 trong bản sao, bật chế độ chạy thử xâm nhập trên IP và chọn vùng vừa lưu. Worker áp dụng đúng ID vùng và đạt khoảng 6,82 FPS với cùng tham số. Chưa thử tạo sự kiện xâm nhập thực tế.
- Đã đối chiếu phiên bản cùng mã băm JSON của cả ba camera gốc trước và sau thử nghiệm. Hai MP4 vẫn giữ vùng đã lưu. CAMERA_IP gốc vẫn chưa có vùng. Không thay đổi ngưỡng hay mô hình AI.

## Kiểm tra bổ sung và giới hạn

- Hai MP4 thực tế trả JPEG 955 × 540 và 960 × 540. Lấy ảnh khi tạm dừng giữ nguyên vị trí, số khung và nguồn. Video chạy tiếp sau khi bấm phát.
- Thử ngắt luồng trên máy bằng FFmpeg và go2rtc riêng. Nguồn thử trả 502 sau 12,02 giây, không trả ảnh cũ. H.264 có ảnh lại sau 4,27 giây. Khi chuyển sang H.265, API tạm trả 503 trong lúc bộ giải mã cũ dừng, sau đó trả 200 với JPEG 640 × 362. Chưa ngắt mạng camera vật lý.
- Backend đạt 91/91 với một cảnh báo Starlette về thư viện kiểm thử. Frontend đạt 20/20. Bản dựng TypeScript/Vite, Ruff và Playwright đều đạt. Kịch bản Playwright độc lập dùng camera mô phỏng và đã kiểm tra cả lỗi 503, JPEG hỏng, bản vẽ chưa đủ điểm, thử lại và thu hồi URL.
- Khi hai nguồn đã dùng hết hai bộ giải mã AI, có thể lấy ảnh IP và vẽ vùng. Muốn phân tích AI trên IP cùng lúc cần giải phóng một chỗ. Nếu bộ giải mã ảnh bổ sung đang phục vụ camera khác hoặc vừa đổi nguồn, đợi ít giây rồi bấm **Thử lại**.

## Mở ứng dụng

Khi ứng dụng đã chạy, đăng nhập ở [CAMERA_IP](http://localhost:8100/cameras/test-camera-ip) và chọn **Vùng**. Nếu cần khởi động lại, chạy các lệnh sau trong PowerShell từ thư mục dự án.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\stop.ps1 -Port 8100
npm.cmd --prefix web run build
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\run.ps1 -Port 8100
```

Khi máy chủ đang tắt và giao diện đã được dựng, chỉ cần lệnh cuối. Sau khi chuyển về dữ liệu gốc, `/api/health` báo `ok`, trang camera trả 200 và yêu cầu lấy ảnh thiếu phiên đăng nhập trả 401.
