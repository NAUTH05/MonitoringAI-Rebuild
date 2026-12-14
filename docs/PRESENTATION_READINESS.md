# Vận hành MonitoringAI-Rebuild cho buổi báo cáo 18/12/2026

Đã kiểm tra trên Windows ngày 14/12 với Chrome, MP4 thật và máy phát RTSP cục bộ. Camera IP vật lý và gửi tin đến Telegram thật còn cần xác nhận riêng. [Số đo và phương pháp](../reports/presentation-readiness/test-results.md) · [Kịch bản demo](../reports/presentation-readiness/demo-checklist.md) · [Bài nói một phút](REBUILD_VS_ORIGINAL_PRESENTATION.md).

## Chạy trên máy đã cài

Tại PowerShell, chạy từ thư mục dự án. Máy demo đã bật go2rtc trong `.env` và có bản web đã build. Chỉ chạy một server.

```powershell
Set-Location C:\Work\PROJECTS\AI_Monitoring
.\scripts\run.ps1 -Port 8100
```

Mở [Dashboard](http://127.0.0.1:8100). Ở cửa sổ PowerShell thứ hai trong cùng thư mục, lệnh đầu kiểm tra API, bản web, ROI đang bật và bằng chứng hiện có. Lệnh thứ hai hỏi mật khẩu trong terminal để kiểm tra thêm model, gateway và worker bằng tài khoản có quyền xem camera. Kiểm tra bằng chứng cần ít nhất một sự kiện có clip sẵn sàng đúng phiên bản cấu hình.

```powershell
.\.venv\Scripts\python.exe scripts\presentation_smoke.py
.\.venv\Scripts\python.exe scripts\presentation_smoke.py --username TEN_DANG_NHAP --camera-id file-mxac0ewi --camera-id file-mxagakmg
```

Dừng đúng ứng dụng và tiến trình con của nó bằng lệnh sau. Chờ báo dừng xong trước khi chạy lại.

```powershell
.\scripts\stop.ps1 -Port 8100
```

## Cài đặt hoặc khôi phục gateway

Trên Windows x64 có Python 3.12 và Node.js 24, chạy `.\scripts\setup.ps1 -Gpu -Gateway` để dựng môi trường CUDA và web. Bỏ `-Gpu` cho CPU và đặt `CAMAI_PROVIDER=CPUExecutionProvider`. Nếu chỉ thiếu gateway, chạy `.\.venv\Scripts\python.exe -m ai_monitoring.gateway_release` khi đã dừng ứng dụng. Trình cài lấy bản v1.10.0 từ kho AlexxIT/go2rtc và xác minh SHA-256. Dùng `scripts/install_reference_models.py --source` trỏ đến thư mục trọng số tương thích khi máy mới chưa có model.

Sửa từng dòng cần thiết trong `.env` ở gốc dự án, giữ nguyên các cấu hình khác. Bản mẫu mặc định tắt gateway.

```dotenv
CAMAI_MEDIA_GATEWAY_ENABLED=true
CAMAI_MEDIA_GATEWAY_API_URL=http://127.0.0.1:1984
CAMAI_MEDIA_GATEWAY_RTSP_URL=rtsp://127.0.0.1:8554
CAMAI_MEDIA_GATEWAY_WEBRTC_PORT=8555
```

Mẫu `config/go2rtc.yaml` được chép thành `var/gateway/go2rtc-1984.yaml` lúc chạy. Tên tệp sử dụng cổng API. Khóa quản trị ngẫu nhiên chỉ cấp cho tiến trình con. Backend đăng ký nguồn trong bộ nhớ sau khi kiểm tra phiên bản, API và RTSP. Cấu hình camera mã hóa nằm trong SQLite. Khi sao lưu cần giữ cả DB, `var/secret.key`, video và bằng chứng. Tránh sao chép riêng tệp DB khi SQLite đang ghi.

## Thêm và kiểm tra camera

1. Vào **Hệ thống** xem trạng thái go2rtc, ba cổng, lần lỗi gần nhất và ONNX. Có thể mở **Vùng** và lấy ảnh IP trong lúc cả hai file đang phân tích. Để chạy AI trên IP khi cả hai bộ giải mã đang bận, tạm tắt một nguồn file trong **Camera & AI**.
2. Thêm camera RTSP, nhập URL vào biểu mẫu, lưu và kiểm tra nguồn. Ưu tiên H.264. Nếu khai báo luồng phụ, cả trình phát và AI dùng luồng phụ. Chọn cùng góc nhìn với vùng đã vẽ. Mã hóa ký tự đặc biệt trong thông tin URL, ví dụ `%23` cho dấu thăng. Không dán URL chứa mật khẩu vào báo cáo.
3. Mở **Live View**, chọn một ô, phóng to rồi trở lại lưới. Chờ hình chuyển động và xem tên giao thức. WebRTC dành cho trình duyệt cùng máy. Trình phát thử MSE/fMP4 khi phù hợp, rồi JPEG qua WebSocket nếu hai cách trước không phát được. Với H.265, chọn luồng phụ H.264 nếu JPEG gây quá tải. Không chuyển mã liên tục.
4. Tại **Vùng**, vẽ đa giác theo ảnh, giữ vùng và lưu tất cả. Tại **Module AI**, chọn đúng vùng xâm nhập, lưu và áp dụng. Nếu chưa có vùng hợp lệ, người dùng phải tự vẽ. Kiểm tra tên camera, phiên bản, ID track, độ tin cậy, trạng thái xâm nhập và vị trí các đỉnh. Dùng chế độ chạy thử khi chưa muốn phát cảnh báo thật.
5. So sánh khi tắt và bật AI riêng trên camera thử. FPS nguồn là nhịp của video. FPS thu đo VideoHub. FPS AI đếm lượt suy luận hoàn thành. FPS render đếm thời điểm video mới vẽ vào canvas. Chỉ số drop của WebRTC phản ánh khoảng trống giữa các callback trình duyệt. MSE và MP4 trực tiếp dùng bộ đếm khung bị bỏ của trình phát. Thời gian nhận đến vẽ, tuổi khung ở server và độ lệch timeline của file là ba số khác nhau. Có thể mở `http://127.0.0.1:8100/?fpsDebug=1` để xem thêm số đo trong DOM.
6. Thử ngắt và nối lại nguồn thử, kiểm tra hình và vùng sau khi đổi độ phân giải, rồi khởi động lại app. Khi thay camera, kiểm tra lại góc nhìn trước khi bật cảnh báo. Mở **Sự kiện**, đối chiếu đúng nguồn, vùng, giờ, ảnh và clip. Phân biệt dữ liệu chạy thử và vận hành.

## Khắc phục tại chỗ

| Dấu hiệu | Cách xử lý |
|---|---|
| Gateway lỗi SHA-256 hoặc thiếu tệp | Dừng app, chạy trình cài gateway, khởi động lại. Web vẫn có đường JPEG trực tiếp qua VideoHub. |
| Cổng bận | Chọn ba cổng khác nhau còn trống, giữ nguyên địa chỉ loopback. Không dừng dịch vụ của ứng dụng khác. |
| Gateway sẵn sàng nhưng camera đen | Xem lỗi từng camera. Kiểm tra kết nối, thông tin đăng nhập và codec. Chờ keyframe và khoảng thử lại tăng dần, tối đa 30 giây mỗi lần với supervisor. |
| Tab Vùng đang chờ ảnh | Máy chủ chờ tối đa 12 giây để lấy khung hình. Khi vừa đổi nguồn hoặc codec, chờ bộ giải mã cũ dừng rồi bấm **Thử lại**. **Ảnh nền mới** giữ các điểm đang vẽ. |
| Video chạy nhưng thiếu khung AI | Xem giới hạn bộ giải mã, model, lịch, vùng được chọn, chế độ thử và FPS AI. Overlay cũ tự biến mất. |
| Mất mạng hoặc IP chưa ổn định | Bật lại nguồn file, chọn phát lại hoặc lặp. MP4/H.264 dùng trình phát gốc, file không tương thích dùng JPEG. Dùng vùng đã lưu của chính file đó. |

Để quay lại đường phát cũ, đặt `CAMAI_MEDIA_GATEWAY_ENABLED=false` rồi dừng và chạy lại app. Không cần thay DB. Mốc mã trước tích hợp là `presentation-pre-go2rtc-20261214`. Mốc đã kiểm tra là `presentation-go2rtc-20261214`. Khi đổi phiên bản mã cần dựng lại web tương ứng.

## Linux x86_64 và truy cập từ xa

Quy trình tham khảo cho Linux, kết quả chạy thực tế **NOT MEASURED**. Tại gốc checkout, chuẩn bị model, dùng một worker và tài khoản dịch vụ có quyền đọc mã, thực thi `bin/go2rtc` và ghi thư mục dữ liệu.

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -e '.[cpu]'
.venv/bin/python -m ai_monitoring.gateway_release
npm --prefix web ci
npm --prefix web run build
export CAMAI_PROVIDER=CPUExecutionProvider
export CAMAI_MEDIA_GATEWAY_ENABLED=true
.venv/bin/python -m ai_monitoring.cli --port 8100
```

Dừng từ cùng thư mục bằng `.venv/bin/python -m ai_monitoring.control --port 8100`. Khi dùng reverse proxy, công bố duy nhất Dashboard và API ứng dụng qua HTTPS cùng tên miền, đặt `CAMAI_SECURE_COOKIE=true`, giữ Host và Origin, chuyển tiếp WebSocket Upgrade/Connection qua WSS, giữ Range cho MP4 và tắt buffering cho video. Không công bố cổng 1984/TCP, 8554/TCP hoặc 8555/UDP. Phiên bản này chỉ bật ICE loopback. Máy từ xa dùng MSE hoặc JPEG. WebRTC qua NAT cần cấu hình đường truyền ICE, STUN/TURN và kiểm tra quyền riêng trước khi triển khai.
