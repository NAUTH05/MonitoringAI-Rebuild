# AI Monitoring

Ứng dụng giám sát camera chạy local, một kho mã nguồn chia module AI. Mục tiêu phần cứng ban đầu: RTX 3050 Laptop 4 GB VRAM.

**14/12/2026** · Live View RTSP hỗ trợ go2rtc tùy chọn. Xem [cài đặt, chạy và khôi phục](docs/PRESENTATION_READINESS.md), [số đo trên Chrome](reports/presentation-readiness/test-results.md) và [đối chiếu hai phiên bản](docs/REBUILD_VS_ORIGINAL_PRESENTATION.md).

## Khởi chạy trên máy hiện tại

Môi trường đã dùng kiểm thử: Windows, Python 3.12, Node.js 24. Các phụ thuộc đã được cài trong `.venv` và `web/node_modules`; bản web đã build.

Tại thư mục dự án:

```powershell
.\scripts\run.ps1
```

Mở `http://127.0.0.1:8100`. Lần đầu tự tạo tài khoản quản trị và mật khẩu từ 10 ký tự. **Không có tài khoản hoặc mật khẩu mặc định.**

Cách tương đương không qua PowerShell script:

```powershell
.\.venv\Scripts\python.exe -m ai_monitoring.cli
```

Dừng ứng dụng từ terminal khác:

```powershell
.\scripts\stop.ps1
# Nếu chạy cổng riêng:
.\scripts\stop.ps1 -Port 8111
```

Script chỉ dừng server khởi chạy bằng CLI của dự án, kiểm tra PID, thời điểm tạo và thư mục làm việc trước khi thao tác. Server được yêu cầu đóng bình thường; sau 15 giây mới dừng cưỡng bức đúng tiến trình đã xác minh cùng tiến trình con. Gọi lại khi đã dừng không gây lỗi. Không quét và tắt toàn bộ Python trên máy.

Cài lại môi trường từ các tệp khóa:

```powershell
.\scripts\setup.ps1 -Gpu
```

## Chạy thử workflow

1. Vào **Camera & AI → Nguồn mô phỏng**, tạo camera.
2. Mở camera → **Vùng** → vẽ vùng đa giác phủ đường đi của người → **Giữ vùng → Lưu tất cả vùng**.
3. Sang **Module AI → Người vào vùng cấm**, bật module, chọn vùng và giữ **Chạy thử**.
4. Chọn **Lưu và áp dụng**. Đợi worker xác nhận đúng phiên bản.
5. Mở **Xem sự kiện thử** để xem ảnh, ghi chú, sửa biển nếu có và xác minh.
6. Tắt bộ lọc dữ liệu thử để kiểm tra rằng sự kiện mô phỏng không xuất hiện trong dữ liệu vận hành.
7. Xuất CSV ở trang Sự kiện hoặc Báo cáo; trạng thái và tệp tải nằm trong **Báo cáo → Tệp xuất của bạn**.

Ảnh và track của camera mô phỏng do phần mềm tạo, luôn có nhãn. Không dùng chúng làm bằng chứng AI đã nhận diện được camera thật.

## Phát và phân tích video có sẵn

1. Vào **Camera & AI → Video từ máy**.
2. Bấm **Chọn file trên máy** để tải lên từ máy đang mở trình duyệt, hoặc nhập đường dẫn tuyệt đối của file trên **máy chạy server** rồi bấm **Thêm từ đường dẫn**.
3. Chọn video trong thư viện, đặt tên camera, chọn phát lặp nếu cần rồi lưu.
4. Mở camera để xem hình và dùng **Tạm dừng / Tiếp tục / Phát lại**. Điều khiển tác động lên cùng một phiên phát trên server cho mọi người xem.
5. Vẽ vùng và bật module AI như camera RTSP. Cần model ONNX tương thích để nhận diện; khi thiếu model, hệ thống báo chưa sẵn sàng.
6. Xem kết quả tại **Sự kiện** và **Báo cáo** với bộ lọc vận hành mặc định. Chỉ bật Chạy thử khi chủ động cần tách riêng phiên đó.

Hỗ trợ MP4, AVI, MKV, MOV, WEBM và M4V khi codec giải mã được; nên dùng MP4/H.264. Tải lên giới hạn 2 GB, lưu tại `var/videos/`. Nhập đường dẫn chỉ tham chiếu file gốc, không sao chép và không xoá file khi xoá camera; file phải còn tồn tại ở vị trí đó. Không nhận URL hoặc đường dẫn mạng UNC. Thư viện video chỉ dành cho quản trị viên.

Bộ giải mã phát theo timestamp gốc. **FPS AI = 0** mặc định bám theo nguồn, không có trần cố định 15 FPS; số dương là giới hạn do người dùng chọn cho từng camera. Trang Hệ thống hiển thị FPS nguồn/thu/AI thực đo và khung chưa xử lý khi quá tải. MP4/H.264 tương thích phát trực tiếp trên trình duyệt. RTSP qua go2rtc ưu tiên WebRTC trên máy local, sau đó MSE và cuối cùng là JPEG qua WebSocket. VideoHub dùng chung hạn mức mặc định **hai bộ giải mã** cho AI, ảnh xem trước và nguồn file. Xem RTSP qua WebRTC/MSE không cần mở thêm bộ giải mã Python. Phát lại, bật lại camera, sửa cấu hình camera hoặc khởi động lại server sẽ bắt đầu từ đầu; nguồn không được sử dụng có thể được thu hồi sau 20 giây. Khi hết file, hình cuối được giữ lại; có thể phát lại hoặc chọn phát lặp.

Video file mặc định chạy thật, tạo sự kiện vận hành và có thể tự gửi Telegram theo cấu hình bot, giống RTSP. Module đã bật chạy ngay khi khởi động server, không cần mở preview. Chỉ camera mô phỏng luôn được đánh dấu thử. Cấu hình file cũ được chuyển một lần sang chạy thật/FPS nguồn, có audit; sự kiện thử lịch sử giữ nguyên. Thời gian sự kiện là thời gian phân tích trên server, không suy đoán ngày quay gốc. `details.video_position` lưu số giây trong file và `details.video_generation` phân biệt lượt phát để tra cứu; tạm dừng/phát lại/phát lặp sẽ kết thúc trạng thái quy tắc cũ.

## Quản lý camera và Telegram

**Bật/tắt** giữ cấu hình camera, dừng giải mã và AI khi tắt. **Xoá camera** cần xác nhận, xoá cấu hình và module nhưng giữ sự kiện, ảnh/clip, audit, video gốc và quyền xem lịch sử đã cấp. ID camera đã xoá không được tái sử dụng. Cấu hình dùng phiên bản để tránh thao tác ghi đè từ một màn hình cũ.

Quản trị viên mở **Telegram** và thực hiện: thêm bot/token → lưu → kiểm tra token → điền Chat ID → chọn camera, module, mức độ và thời gian chống lặp → gửi tin kiểm tra nếu cần → bật tự động. Token được mã hoá trong DB và không trả lại cho trình duyệt. Đổi token phải kiểm tra lại. Người nhận cần mở bot hoặc thêm bot vào nhóm và cấp quyền gửi; Chat ID được nhập thủ công. Nút gửi thử có xác nhận và gửi tin nhắn kiểm tra kết nối tới các đích đã chọn.

Cảnh báo vận hành gửi ảnh trước, rồi gửi clip bằng tệp đính kèm; có hàng đợi DB, trạng thái riêng cho ảnh/video, chống lặp và thử lại khi bị giới hạn tốc độ. Khi đã xác nhận gửi ảnh, lỗi video không làm gửi lại ảnh. Thiếu clip được báo gửi một phần. Sự kiện chạy thử và mô phỏng không tự gửi ra ngoài; video file vận hành được gửi theo phạm vi bot đã bật. Nếu thiếu ảnh hợp lệ, bot có thể gửi văn bản. Khi chưa xác định Telegram đã nhận tin hay chưa, kiểm tra trạng thái `unknown` và đối chiếu với nhóm nhận trước khi thử lại.

Clip MP4/H.264 lấy mẫu từ nguồn video thật ở **8 FPS, tối đa 640×360, không âm thanh**, mục tiêu khoảng 3 giây trước và 5 giây sau sự kiện. Nguồn mô phỏng dùng 2 FPS. Khung hình thưa, khởi động nguồn, dừng camera hoặc hết file có thể làm thiếu ngữ cảnh; UI và tin Telegram ghi rõ clip thiếu một phần. Các sự kiện gần nhau của cùng nguồn có thể dùng chung clip để giảm tải mã hóa. Đây chưa phải lưu video gốc liên tục. FFmpeg được đóng gói qua `imageio-ffmpeg`, không cần cài hệ thống riêng.

Workflow Telegram tham khảo từ dự án `C:\Work\PROJECTS\monitoringAI`; xem [đối chiếu workflow](docs/reference/2026-12-05-telegram-workflow.md).

## Đã có

- Tạo tài khoản ban đầu, đăng nhập bằng phiên cookie HttpOnly, CSRF và ba vai trò; phạm vi camera được chọn rỗng không cấp quyền nào.
- Thêm/sửa/xoá, bật/tắt camera; mã hoá nguồn RTSP và đường dẫn video; import/upload, phát lặp và điều khiển video local.
- Kiểm tra nguồn đã lưu, đồng bộ RTSP khi sửa, tắt hoặc xóa camera. Xem FPS hiển thị và trạng thái gateway ở Hệ thống.
- Lưới 1/4/9/16 ô **theo trang**, truy cập được toàn bộ camera, tìm kiếm, đổi thứ tự và lưu bố cục theo tài khoản.
- Vẽ vùng/vạch/làn và hướng; kiểm tra hình học và vùng đang được module sử dụng.
- Module riêng cho phát hiện người/xe, xâm nhập, dừng đỗ, ngược chiều và tổng hợp lượt đọc biển; schema form, lịch UTC+7 qua đêm, chạy thử và phiên bản cấu hình có ACK từ worker.
- Hai detector người/xe ONNX FP16 từ dự án tham khảo, nhãn tùy biến/hash được khai báo rõ; tracker theo tâm đối tượng và quan hệ người có thể trên xe. OCR là tính năng tùy chọn, không cần cho người/xe. Trọng số local không đưa vào Git.
- Sự kiện có ảnh, clip lấy mẫu trước/sau, trạng thái xác minh, OCR gốc/sửa, audit; dữ liệu thử tách khỏi dữ liệu vận hành.
- Giao diện tối; cấu hình bot Telegram, xác minh token, gửi thử có chủ đích và hàng đợi cảnh báo ảnh/video.
- Tìm kiếm, báo cáo số liệu, số chưa đọc theo tài khoản; job CSV có kiểm tra quyền và chống công thức trong ô dữ liệu.
- Kiểm thử backend, frontend và kiểm tra workflow trên trình duyệt bằng cơ sở dữ liệu QA riêng.

## Phần chưa hoàn tất

- WebRTC xuyên NAT, HLS, chuyển mã H.265 tự động và ghi nguyên luồng liên tục.
- Ground truth độc lập, chất lượng AI tại hiện trường, model phân loại tư thế/rider chuyên biệt và kiểm chứng biển Việt Nam; benchmark tải dài ngày/nhiều camera.
- Tracker nâng cao, đồng bộ main/sub để đọc biển từ ảnh rõ; adapter hiện dùng ảnh của luồng phân tích.
- Retention, backup/restore sản phẩm, migration nâng cấp DB, supervisor tiến trình AI độc lập, kiểm thử 72 giờ/pilot 7 ngày.
- Timeline ghi liên tục, các kênh thông báo ngoài Telegram, whitelist theo phạm vi, preset/restore, xuất XLSX/PDF và các module P1/P2.

Không xem mốc này là hệ thống giám sát production đã nghiệm thu.

## Cấu hình

CLI đọc `.env` nếu có; biến môi trường hiện hữu được ưu tiên. Xem `.env.example`. Ví dụ:

```powershell
$env:CAMAI_DETECTOR_CONFIG = 'models/detector.json'
$env:CAMAI_PROVIDER = 'CUDAExecutionProvider'
.\scripts\run.ps1
```

Bộ model đã sao chép vào `models/` trên máy này. Khi dựng lại môi trường: chạy `scripts/setup.ps1 -Gpu` rồi dùng `scripts/install_reference_models.py --source` với thư mục model tham khảo. Không tự tải trọng số. Chỉ cài một biến thể ONNX Runtime CPU hoặc GPU trong cùng môi trường.

Xem [tích hợp ONNX và kiểm chứng](docs/onnx-integration-2026-12-05.md) để biết số đo, SHA256, ánh xạ lớp và cách đánh giá precision/recall/F1. Model hiện hỗ trợ người, xe máy, ô tô, xe buýt, xe tải; “có thể trên xe” là quan hệ hình học, chưa phải phân loại tư thế. Adapter OCR vẫn được giữ riêng. `CAMAI_DETECTOR_MODEL` cũ được ưu tiên khi có giá trị; để trống nếu dùng bundle.

Metadata mặc định dùng **SQLite/WAL cho phát triển local** để khởi chạy không cần dịch vụ DB. Có thể cài extra `postgres` và đặt `CAMAI_DATABASE_URL` cho PostgreSQL qua SQLAlchemy; **chưa kiểm thử tích hợp PostgreSQL**. Bản 0.2 thêm bảng thư viện video, clip, bot/hàng đợi và ID camera đã xoá, không đổi cột bảng 0.1; đã có migration chính sách FPS nguồn và video file vận hành, chạy một lần với audit; chưa có hệ thống migration tổng quát cho mọi thay đổi schema.

Dữ liệu nằm trong `var/`: DB, ảnh/clip, video tải lên, CSV, hồ sơ tiến trình và khóa mã hóa `secret.key`. Thư mục này bị loại khỏi Git. Khóa cần đi cùng DB khi sao lưu để còn giải mã được nguồn camera, video và token Telegram. Chỉ lắng nghe `127.0.0.1` theo mặc định.


## Đo số liệu khoa học bằng MAI-BENCH

Đã clone và chuyển adapter từ bộ công cụ của giáo viên sang ONNX, tracker, RuleEngine và DB hiện tại. Hướng dẫn đầy đủ, nhãn đối chiếu và ánh xạ bảng cho Word ở [mai-bench/README.md](mai-bench/README.md).

```powershell
.\scripts\setup-bench.ps1
# Dataset của camera file hiện có đã được xuất vào mai-bench/data (UNLABELLED).
.\scripts\run-bench.ps1
# Dừng ứng dụng và tiến trình monitor do wrapper tạo:
.\scripts\stop.ps1
```

Benchmark thu trực tiếp vòng xử lý thật, không nạp thêm detector song song. Video quay thật chưa có ground truth vẫn đo được FPS, độ trễ và số cảnh báo; precision/recall/F1 chỉ tính sau khi có nhãn độc lập được xác nhận. Chạy replay offline riêng sau phiên đo tải. Tham khảo [kiểm chứng tích hợp](docs/mai-bench-integration-2026-12-05.md).

## Phát triển và kiểm thử

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check ai_monitoring tests scripts
.\.venv\Scripts\python.exe -m ruff format --check ai_monitoring tests scripts
cd web
npm.cmd test
npm.cmd run build
```

Phát triển web: chạy API cổng 8100, sau đó `npm.cmd run dev` trong `web` (cổng 5173, proxy `/api`). Worker hiện nằm trong một tiến trình API; dùng một API worker để tránh nhân đôi model và sự kiện.

`scripts/qa_server.py` mở CLI con ở cổng 8111 với DB và dữ liệu tạm riêng; dùng `stop.ps1 -Port 8111` để đóng và dọn dữ liệu tạm. `scripts/hardware_report.py` chỉ lập danh mục phần cứng vào `var/hardware-report.json`, **không đo FPS suy luận**.

## Tài liệu

1. [Trạng thái triển khai và bước tiếp theo](docs/implementation-status.md).
2. [Kế hoạch v1.1 đã duyệt](docs/plans/2026-11-28-ai-monitoring-plan-v1.1.md).
3. [Phân tích 11 workflow tham khảo](docs/reference/2026-11-28-scada-workflow-analysis.md).
4. [Kết quả kiểm chứng mốc 0.1](docs/verification-2026-11-30.md).
5. [Kết quả kiểm chứng mốc 0.2](docs/verification-2026-12-05.md).
6. [Tích hợp detector ONNX và phương pháp đánh giá khoa học](docs/onnx-integration-2026-12-05.md).

Các tài liệu kế hoạch ngày 28/11 là bản chụp tại giai đoạn lập kế hoạch; trạng thái triển khai hiện tại theo tài liệu mốc 0.2 và bản tích hợp ONNX. Workflow tham khảo, giao diện và mã điều phối được viết riêng. Hai trọng số ONNX người/xe được tái sử dụng theo yêu cầu; nguồn/hash được lưu trong manifest.
