# Tệp trên máy kiểm thử

Các đường dẫn dưới đây thuộc máy demo Windows. Mã và báo cáo tổng hợp nằm trong Git. Thư mục `output`, dữ liệu vận hành và tệp thực thi được giữ tại máy. Mở theo từng tệp đã chỉ rõ vì thư mục thử có DB và khóa riêng.

| Nội dung | Đường dẫn tuyệt đối |
|---|---|
| Gateway đang chạy | `C:\Work\PROJECTS\AI_Monitoring\bin\go2rtc.exe` |
| Cấu hình thực tế | `C:\Work\PROJECTS\AI_Monitoring\var\gateway\go2rtc-1984.yaml` |
| Mẫu không chứa camera | `C:\Work\PROJECTS\AI_Monitoring\config\go2rtc.yaml` |
| Log khởi động, dừng sạch | `C:\Work\PROJECTS\AI_Monitoring\output\gateway-20261214\boot1.err.log` |
| Log server đang chạy | `C:\Work\PROJECTS\AI_Monitoring\output\gateway-20261214\app.err.log` và `C:\Work\PROJECTS\AI_Monitoring\output\gateway-20261214\app.out.log` |
| Kiểm tra trên DB vận hành | `C:\Work\PROJECTS\AI_Monitoring\output\gateway-20261214\smoke.log` |
| Camera thử, lỗi mạng, đổi độ phân giải, nhiều người xem, khôi phục | `C:\Work\PROJECTS\AI_Monitoring\output\gateway-20261214\cycle5\result.json` |
| FPS trước gateway, bật AI | `C:\Work\PROJECTS\AI_Monitoring\output\gateway-20261214\before-ai-final\raw.json` |
| FPS sau gateway, bật AI | `C:\Work\PROJECTS\AI_Monitoring\output\gateway-20261214\after-ai\raw.json` |
| Xác nhận ROI và sự kiện trong Chrome | `C:\Work\PROJECTS\AI_Monitoring\output\gateway-20261214\after-ai\extra.json` |
| Ảnh sự kiện RTSP thử | `C:\Work\PROJECTS\AI_Monitoring\output\gateway-20261214\after-ai\evidence\f7c137d9-a683-48f6-aa8e-aafc82a4c876.jpg` |
| Clip dùng chung của sự kiện trên | `C:\Work\PROJECTS\AI_Monitoring\output\gateway-20261214\after-ai\evidence\06b4cfd8-d83f-4d57-afb4-f1aedc57569c.mp4` |
| Điều khiển MP4 30 FPS | `C:\Work\PROJECTS\AI_Monitoring\output\gateway-20261214\after-file\extra.json` |
| Ảnh từ file có sẵn | `C:\Work\PROJECTS\AI_Monitoring\output\presentation-20261214\verified-on\evidence\f4bd7535-14fc-4cc0-8c9b-bf0520acec81.jpg` |
| Clip 8 giây từ file có sẵn | `C:\Work\PROJECTS\AI_Monitoring\output\presentation-20261214\verified-on\evidence\f4bd7535-14fc-4cc0-8c9b-bf0520acec81.mp4` |
| Dữ liệu ROI để đối chiếu | `C:\Work\PROJECTS\AI_Monitoring\output\presentation-20261214\roi-pre.json` và `C:\Work\PROJECTS\AI_Monitoring\output\presentation-20261214\roi-post.json` |
| Kết quả backend | `C:\Work\PROJECTS\AI_Monitoring\output\presentation-20261214\pytestGateway.log` |
| Kết quả trình duyệt và build | `C:\Work\PROJECTS\AI_Monitoring\output\presentation-20261214\gwWeb.log` và `C:\Work\PROJECTS\AI_Monitoring\output\presentation-20261214\gwBuild.log` |
| Kiểm thử mai-bench | `C:\Work\PROJECTS\AI_Monitoring\output\presentation-20261214\bench.log` |

Trong `C:\Work\PROJECTS\AI_Monitoring\output\gateway-20261214`, mỗi tên thử ở cột `trial` của [CSV](performance-before-after.csv) tương ứng một thư mục, gồm `raw.json`, `server.log` và với RTSP có thêm `sent.json`. Các tệp `trial.py`, `measure.js`, `cycle.py` và `summary.py` phục vụ máy thử này. Dữ liệu vận hành dùng thư mục riêng `C:\Work\PROJECTS\AI_Monitoring\var\evidence`.
