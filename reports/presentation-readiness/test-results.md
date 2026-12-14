# Kết quả thử trên Windows ngày 14/12/2026

**Đã xác nhận phát video trên Chrome.** Với nguồn RTSP phát lại 25 FPS và AI đặt 6 FPS, trung vị từ lúc FFmpeg đưa khung vào bộ phát tới khi Chrome vẽ giảm từ 490,56 xuống 32,12 ms. Nhịp hiển thị đã sát nhịp nguồn từ trước khi thêm gateway. WebRTC mất bốn số khung trong cửa sổ đo bật AI. Xem [CSV từng trường hợp](performance-before-after.csv) và [môi trường](environment.md).

| Nguồn và chế độ | FPS thu | FPS vẽ | FPS AI | Khung khác nhau / thiếu | p50 / p95 (ms) | CPU / GPU (%) | VRAM (MiB) | RAM Python + gateway (MiB) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| H.264 JPEG trước, tắt AI | 25,05 | 25,00 | 0 | 434 / 0 | 490,39 / 493,38 | 35,56 / 14,12 | 1971 | 176 + 0 |
| H.264 WebRTC, tắt AI | nghỉ | 24,85 | 0 | 433 / 2 | 25,50 / 43,31 | 23,46 / 17,06 | 1808 | 102 + 28 |
| H.264 JPEG trước, bật AI | 25,06 | 25,00 | 5,86 | 435 / 0 | 490,56 / 497,25 | 35,76 / 21,69 | 2212 | 1446 + 0 |
| H.264 WebRTC, bật AI | 25,02 | 24,79 | 5,83 | 434 / 4 | 32,12 / 38,56 | 34,73 / 29,50 | 2077 | 1388 + 30 |
| H.264 MSE, tắt AI | nghỉ | 24,95 | 0 | 433 / 0 | 35,81 / 39,72 | 27,64 / 16,94 | 1796 | 104 + 19 |
| H.264 JPEG dự phòng | 24,98 | 24,98 | 0 | 435 / 1 | 53,42 / 68,08 | 32,98 / 13,44 | 1946 | 123 + 19 |
| H.265 JPEG dự phòng | 24,99 | 24,99 | 0 | 433 / 0 | 47,60 / 50,48 | 27,28 / 14,44 | 2032 | 116 + 18 |
| MP4 gốc trước / sau | 29,97 | 29,97 | 0 | 520 rồi 521 / NOT MEASURED | NOT MEASURED | xem CSV | xem CSV | xem CSV |

## Nguyên nhân và phạm vi cải thiện

- Rebuild ban đầu đã có JPEG liên tục qua WebSocket, cơ chế giới hạn khung chờ và phát MP4/H.264 trực tiếp. Ở đợt tối ưu trước, trên file HEVC 25 FPS, hai lượt tắt/bật AI tăng từ 19,98/19,96 ở `faef6bd` lên 25,02/24,98 ở `6424dc4`. Đây là đợt riêng, không gán mức tăng này cho go2rtc.
- Đường RTSP cũ phải giải mã ở máy chủ, tạo JPEG và giải mã lại trong trình duyệt. Bộ giải mã FFmpeg nhiều luồng giữ thêm khung trước khi trả kết quả. Tuổi khung VideoHub ở lượt có AI chỉ 16 ms dù tổng độ trễ gần nửa giây vì timestamp này bắt đầu sau khi đọc khung. Giới hạn bộ giải mã RTSP ở một luồng và đi qua restream giúp chính đường JPEG dự phòng cũng giảm trễ. Chưa tách riêng mức đóng góp của từng thay đổi.
- WebRTC và MSE truyền video nén, không cần Python đọc từng khung khi chỉ xem. Với AI bật, VideoHub nhận restream nội bộ. Vòng suy luận lấy khung mới nhất theo nhịp riêng. Mọi viewer chia sẻ cùng nguồn. GPU toàn máy tăng ở lượt WebRTC có AI. Không suy rộng mức sử dụng từ một lần chạy ngắn.

## Cách đo lại

1. Dùng hai checkout tương ứng các mốc trong [môi trường](environment.md), build web từng bản. Dùng DB thử riêng, sao chép đúng đa giác người dùng vào camera thử, không tạo bot. Dùng cùng phiên bản Chrome, bật tab trước màn hình và giữ nguyên tải nền.
2. Chuẩn bị bản ghi H.264 25 FPS với số thứ tự 12 bit dưới dạng các ô sáng tối trên mép khung. Phát bằng FFmpeg với `-re -stream_loop -1 -debug_ts -i counter.mp4 -an -c:v copy -rtsp_transport tcp -f rtsp` đến máy nhận RTSP thử trên loopback. Ghi đồng hồ máy theo PTS đầu ra. Đo trong khoảng không lặp bộ đếm.
3. Để hình ổn định rồi ghi khoảng 17,3–17,5 giây mỗi ca. Đọc bộ đếm từ canvas tại lần vẽ, tính số ID khác nhau chia thời gian thật. Khung thiếu bằng khoảng ID đầu tới cuối trừ số ID khác nhau. Với MP4 dùng các thời điểm mediaTime khác nhau. Không đếm số lần làm mới màn hình. Tính p50/p95 bằng hiệu thời điểm vẽ và bộ phát của cùng ID trên cùng máy. Độ trễ từ cảm biến IP tới màn hình **NOT MEASURED**.
4. Đối chiếu bộ đếm nguồn VideoHub, tuổi khung trung vị, tổng lượt ONNX hoàn thành theo thời gian. Thu khoảng 16 mẫu cách nhau gần một giây. CPU, GPU và VRAM là trung bình toàn máy, RAM Python là RSS trung bình của tiến trình thử, RSS gateway lấy cuối lượt. Dòng lưới lặp lại số tài nguyên toàn máy, không cộng bốn lần. `idle` biểu thị không có bộ giải mã Python đang chạy cho nguồn này.

## Kiểm tra luồng thực tế

| Tình huống | Kết quả |
|---|---|
| Hai trình phát WebRTC cùng tài khoản, AI bật | Mỗi trình phát có 162 thời điểm hình khác nhau trong 6,50 giây, khoảng 24,92 FPS. Có một kết nối tới nguồn RTSP. AI khoảng 5,8 FPS. |
| Bốn ô hiển thị đồng thời | Bốn camera logic phát cùng bản ghi. Mỗi ô 24,86–24,97 FPS, thiếu 0–2 khung, AI tắt. |
| Ngắt nguồn 5 giây rồi đổi từ 1280×724 sang 640×480 | Lượt đầu bộ giải mã giữ thông số cũ và chỉ đạt 4–6 FPS. Sau sửa, khung đúng kích thước mới hiện sau 5,58 giây kể từ lúc phát lại. Ổn định khoảng 25 FPS và AI 5,8 FPS. Cả bốn đỉnh ROI khớp trên hai tỷ lệ ảnh. |
| Dừng đột ngột tiến trình con ở môi trường thử | Có hình lại sau 4,76 giây. Một nguồn phía trên. Dừng và mở lại ứng dụng với cùng DB khôi phục camera và vùng. |
| Ép mất WebRTC hoặc cả hai giao thức | Đã phát MSE, JPEG/H.264 và JPEG/H.265 trong trình duyệt. H.265 thử bằng bản ghi nhỏ và tắt khả năng HEVC trên trình duyệt. |
| MP4 | Phát trực tiếp 29,97 FPS cả hai bản. Tạm dừng, tua tới giây 7, phát tiếp, bắt đầu lại và chuyển JPEG khi không dùng được native đều hoạt động. Chế độ lặp bật. |
| Sự kiện ONNX qua RTSP | Trong DB thử, 5 sự kiện hiện trên UI, có 1 clip thiếu một phần ngữ cảnh. Sự kiện người ở `qa-0`, vùng `z-mxac1yhd` xác nhận sau khoảng 1,039 giây. Chrome mở được JPEG và phát MP4 636×360, dài 9,75 giây. Giải mã đủ 78 khung riêng biệt ở 8 FPS. |
| Chạy trên dữ liệu đang lưu | Dừng sạch bằng PowerShell, các cổng TCP được nhả, khởi động lại và kiểm tra API, web, ROI cùng ảnh và clip 8 FPS trên cả hai camera. So khớp trước và sau bằng SQLite chỉ đọc. Kiểm tra worker có đăng nhập trên DB chính **NOT MEASURED**. Worker CUDA đã chạy trong DB thử. |
| Telegram | Kiểm thử cách xử lý ảnh, video, gửi lại, thiếu bằng chứng và kết quả chưa xác định bằng phản hồi giả lập. Gửi tin qua mạng tới người nhận **NOT MEASURED**. |

## Kiểm thử tự động

`python -m pytest -q` đạt 83, gồm vòng đời với tệp go2rtc thật. Có một cảnh báo thư viện Starlette về TestClient/httpx. `npm.cmd --prefix web test` đạt 8. `python -m pytest -q` trong mai-bench đạt 14. Bản dựng web, Ruff check và kiểm tra định dạng đều đạt. Không có ca tự động thất bại trong lượt cuối. Các lượt thử chẩn đoán trước sửa được lưu riêng. Xem [giới hạn](known-limitations.md) trước khi diễn giải số liệu.
