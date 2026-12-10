# Workflow Telegram tham khảo

Ngày đối chiếu: 05/12/2026, giờ Việt Nam. Dự án đọc để tham khảo: `C:\Work\PROJECTS\monitoringAI`. Không chỉnh sửa dự án đó, không sao chép token, dữ liệu hoặc giao diện.

## Nguồn đã đọc

- `docs/telegram-evidence-camera-activation.md`
- `backend/src/services/telegram/telegram.client.ts`
- `backend/src/services/telegram/telegram.dispatcher.ts`
- `backend/src/services/telegram/telegram.evidence.ts`
- `frontend/src/components/settings/telegram/TelegramBotsPanel.tsx`

## Áp dụng vào AI Monitoring

| Workflow tham khảo | Triển khai hiện tại |
| --- | --- |
| Quản lý bot và xác minh trước khi kích hoạt | Trang Telegram dành cho admin; token mã hoá, `getMe`, đổi token phải verify lại |
| Chọn người nhận và phạm vi | Chat ID nhập thủ công, toàn bộ/chọn camera, module, mức độ tối thiểu và cooldown |
| Gửi thử có chủ đích | Nút xác nhận gửi tin kết nối tới các Chat ID đã lưu; không tự gửi khi mở màn hình |
| Tách tạo sự kiện khỏi gửi thông báo | Hàng đợi DB và worker riêng, không chờ mạng Telegram trong luồng AI |
| Gửi bằng chứng bằng nội dung tệp | JPEG qua multipart `sendPhoto`; mở rộng thêm H.264 MP4 qua `sendVideo`, không gửi URL localhost |
| Retry và theo dõi kết quả | Trạng thái ảnh/video riêng, lưu message ID, retry có hạn, tuân thủ `retry_after`, nhật ký lỗi không chứa token |
| Kiểm soát camera và quy tắc | Kiểm tra khi xếp hàng và trước gửi; camera tắt/xoá hoặc đích không còn được phép thì bỏ qua |

Thư viện gốc gợi ý workflow gửi ảnh và quản lý đích. Phần video của AI Monitoring được bổ sung bằng ring buffer JPEG có giới hạn và encoder H.264 ngoài luồng AI. Không triển khai khám phá người nhận bằng `getUpdates`; người dùng nhập Chat ID. Không gửi tự động cho dữ liệu thử, mô phỏng và video có sẵn.

Ảnh đã gửi thành công không bị gửi lại chỉ vì video lỗi. Khi clip không khả dụng, nhật ký báo gửi một phần. Nếu server mất phản hồi trước khi lưu message ID, lần gửi lại vẫn có thể tạo tin trùng; hàng đợi không cung cấp bảo đảm exactly-once.

## Hợp đồng dịch vụ

- [Telegram sendPhoto](https://core.telegram.org/bots/api#sendphoto): triển khai giới hạn ảnh 10 MB.
- [Telegram sendVideo](https://core.telegram.org/bots/api#sendvideo): triển khai gửi MP4 và giới hạn nội bộ 45 MB.
- [Telegram giới hạn gửi](https://core.telegram.org/bots/faq#my-bot-is-hitting-limits-how-do-i-avoid-this): worker gửi tuần tự và xử lý phản hồi 429.
- [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg): cung cấp executable FFmpeg cho encoder.

Kiểm thử dùng HTTP mock và token tổng hợp. Chưa xác nhận bot/nhóm Telegram thực tế vì không có cấu hình người nhận thật trong phiên làm việc.
