# Kế hoạch ứng dụng giám sát AI bằng camera — v1.1

Ngày cập nhật: 28/11/2026 (Asia/Saigon).
Trạng thái: kế hoạch cơ sở đã được người dùng duyệt; v1.1 bổ sung yêu cầu tham khảo workflow, chưa triển khai.
Phạm vi hiện tại: khảo sát và tài liệu kế hoạch; chưa lập trình, cài gói, chạy dịch vụ hoặc huấn luyện mô hình.

## 1. Mục tiêu và nguyên tắc

Ứng dụng web giám sát camera, AI chạy tại máy chủ local, một kho mã nguồn chia module bật/tắt riêng từng camera. Hoạt động cốt lõi trong LAN, không bắt buộc Internet. Máy mục tiêu ban đầu: RTX 3050 Laptop 4 GB VRAM. Chưa benchmark và chưa cam kết số camera tối đa.

Môi trường sử dụng: đường/cổng/bãi xe, văn phòng, kho/xưởng/khuôn viên và hộ gia đình. Bản đầu: một địa điểm, một máy chủ; có đường mở rộng sau.

Kế thừa trình tự nghiệp vụ, cách giữ ngữ cảnh và vòng lặp cấu hình–chạy thử–xác minh từ dự án của thầy. Thiết kế riêng bố cục, màu sắc, kiểu chữ, biểu tượng và thành phần giao diện. Không sao chép mã nguồn, CSS, thương hiệu, tài sản, dữ liệu, trọng số hoặc bí mật của dự án tham khảo.

Đối chiếu nguồn: [Phân tích workflow](../reference/2026-11-28-scada-workflow-analysis.md).

## 2. Phạm vi theo ưu tiên

| Mức | Phạm vi |
| --- | --- |
| P0 | Quản lý/xem camera; vùng/vạch/làn; module/lịch riêng; chạy thử an toàn; bốn AI chính; bằng chứng; cảnh báo/xác minh; lịch sử/báo cáo cơ bản/CSV; phân quyền; vận hành/phục hồi |
| P1 | Preset; khôi phục cấu hình; biển gần đúng; XLSX/PDF; kênh ngoài mạng; đếm người/xe; lưu lại lâu; chặn lối đi; chẩn đoán ảnh nâng cao |
| P2 | Bảo hộ; ngã; khói/lửa nghi vấn; vật bỏ lại/di chuyển; kiểm soát ra vào; nhiều địa điểm/máy chủ |

Nhật ký thay đổi cấu hình là P0; UI khôi phục và preset là P1. Xem lại clip sự kiện là P0. Ghi liên tục/timeline bản ghi là tùy chọn, không bắt buộc bật để có lịch sử sự kiện.

Chưa đưa vào P0: nhận diện khuôn mặt diện rộng, suy đoán cảm xúc, liên kết danh tính liên camera, phân tích mọi video bằng mô hình ngôn ngữ lớn, đo tốc độ chính xác khi chưa hiệu chuẩn.

## 3. Kiến trúc và hợp đồng module

Camera → cổng video → nhánh xem/ghi và nhánh phân tích → điều phối → nhận diện dùng chung → theo dõi từng camera → module đã bật → sự kiện → bằng chứng/cảnh báo/báo cáo.

Các trách nhiệm trong một kho nguồn: web; API/quyền; video gateway/recorder; AI worker; event/evidence/export worker; giám sát. Đây là ranh giới chức năng, chưa bắt buộc mỗi phần là một dịch vụ. Ưu tiên tách tiến trình video/API/AI để phục hồi độc lập, tránh hệ thống phân tán phức tạp.

Module khai báo mã/phiên bản, loại sự kiện, schema/gợi ý nhập liệu, vùng bắt buộc, mô hình phụ thuộc, ngân sách tài nguyên, vòng đời, lỗi và bộ kiểm thử. Intrusion/parking/wrong-way dùng chung detection và tracking; không nạp một detector riêng cho từng quy tắc. Chỉ giải phóng mô hình khi không còn module sử dụng.

## 4. Camera, luồng video và cấu hình

- Nhập RTSP/tài khoản, kiểm tra kết nối và ảnh mẫu trước khi vận hành; ONVIF bổ sung khi thiết bị hỗ trợ.
- Nhóm theo địa điểm/khu vực; khai báo main/sub. Camera một luồng vẫn được hỗ trợ trong cấu hình đã đo tải.
- Main phục vụ chi tiết, ghi hình và ảnh rõ cho biển số; sub phục vụ AI thông thường và lưới nhẹ.
- Đo cả chi phí lấy ảnh rõ và đồng bộ main/sub. Nếu khác góc nhìn không được chỉ nhân tỷ lệ tọa độ để cắt ảnh; phải kiểm chứng ánh xạ hoặc phát hiện riêng trên ảnh rõ.
- Bắt đầu lưới 1/4 camera; kéo đổi thứ tự, lưu bố cục theo tài khoản, mở camera tập trung rồi trở về đúng ngữ cảnh. Lưới lớn hơn theo benchmark. Lưới hiển thị theo số lượng camera hiện có Không thể chỉ giới hạn số lượng hiển thị (tránh bị mất camera nếu số lượng nhiều)
- Overlay bật/tắt riêng, có timestamp và hết hạn. Phân biệt trạng thái nguồn video, AI, ghi hình và chế độ phát; ảnh cập nhật định kỳ phải ghi rõ.
- Cấu hình camera gồm thông tin/kết nối, vùng, module, lịch, bằng chứng, hiệu năng, riêng tư và lịch sử.
- Vùng/vạch/làn có tên, điểm chuẩn hóa, hướng và phiên bản. Không xóa vùng đang dùng mà chưa xử lý phụ thuộc.
- Bảo vệ thay đổi chưa lưu, có nháp/hủy/áp dụng. Khi đổi góc camera hoặc ánh xạ hình học không còn phù hợp, yêu cầu kiểm tra lại vùng.

## 5. Bốn module AI P0

### 5.1. Chụp xe và đọc biển số

Xe vào vùng/qua vạch → theo dõi → chọn ảnh tốt → phát hiện biển → OCR → tổng hợp nhiều ảnh → lưu một lượt xe. Ưu tiên biển Việt Nam một/hai dòng và xe máy/ô tô theo dữ liệu thử.

Có hướng vào/ra, ngưỡng tin cậy, chống trùng, ảnh toàn cảnh/xe/biển, OCR gốc và lịch sử sửa. Không đủ rõ thì ghi không đọc được/cần kiểm tra, không tự điền ký tự. Tra cứu chính xác/một phần là P0, gần đúng là P1 có nhãn gợi ý.

Tách lượt ghi nhận xe với cảnh báo. Danh sách theo dõi/được phép có phạm vi camera/module/lịch/hết hạn/lý do; không mặc định miễn trừ mọi cảnh báo an toàn vì xe được phép vào cổng.

### 5.2. Dừng đỗ theo quy tắc khu vực

Cấu hình vùng, lớp xe, thời gian đứng yên, sai số chuyển động, lịch và ngoại lệ như vùng chờ barie. Đủ điều kiện tạo một sự kiện đang diễn ra, cập nhật thời lượng, kết thúc khi rời vùng; không tạo sự kiện mỗi frame.

Quy định riêng mất dấu/che khuất/mất camera; không coi toàn bộ thời gian không quan sát được là đứng yên. Phân biệt dừng ngắn/ùn chờ/đỗ. Kết quả AI có bước người dùng xác minh.

### 5.3. Đi ngược chiều

Vùng/làn với mũi tên hướng cho phép hoặc cặp vạch A–B; lớp đối tượng, quãng di chuyển, thời gian/số quan sát tối thiểu và vùng quay đầu loại trừ. Dựa quỹ đạo nhiều quan sát, không kết luận từ một ảnh; lưu hướng/quỹ đạo và ảnh/clip dẫn tới cảnh báo.

### 5.4. Người vào vùng cấm

Đa giác/vạch, lịch, điều kiện vào/vượt/ở lại, thời gian tối thiểu. Chốt rõ dùng điểm chân hoặc mức giao với vùng. Áp dụng kho ngoài giờ, vùng máy chạy, sân nhà ban đêm. Không bắt buộc nhận diện khuôn mặt.

## 6. Module mở rộng

| Module | Môi trường | Mức |
| --- | --- | --- |
| Vượt vạch, đếm người/xe | Cổng, cửa phòng/kho | P1 |
| Lưu lại quá lâu | Cổng, hành lang, trước nhà | P1 |
| Mật độ/số người vượt ngưỡng | Sảnh, phòng họp, khu chờ | P1 |
| Vật chặn lối đi | Kho, lối xe, lối thoát | P1 |
| Mất camera/khung hình cũ | Mọi nơi | P0 cơ bản |
| Bị che/lệch góc/chất lượng giảm | Mọi nơi | P1 nâng cao |
| Thiếu bảo hộ | Xưởng/công trường | P2 |
| Ngã/nằm bất thường | Kho, hành lang, gia đình | P2 |
| Khói/lửa nghi vấn | Kho, xưởng, sân, gara | P2 |
| Vật bỏ lại/di chuyển | Kho, phòng tài sản, hiên | P2 |

P2 cần dữ liệu và nghiệm thu riêng. Ngã/khói/lửa là hỗ trợ xác minh, có quy trình xử lý báo sai/bỏ sót.

## 7. Workflow bắt buộc

1. Thiết lập: camera → thêm → kiểm tra nguồn/ảnh → lưu → cấu hình AI.
2. Cấu hình: camera → vùng/vạch/làn → module/phạm vi → tham số/lịch → chạy thử → áp dụng → engine xác nhận.
3. Chạy thử: overlay/sự kiện giả lập có nhãn; không lẫn dữ liệu/báo cáo/kênh thật. Nếu lưu thử thì tách riêng; cùng ngân sách tài nguyên, không nhân đôi mô hình.
4. Giám sát: lưới → camera → cảnh báo → bằng chứng → quay lại đúng ngữ cảnh.
5. Xác minh: lọc → chi tiết → ảnh/clip → đúng/báo sai/không đủ bằng chứng → ghi chú/sửa OCR → trở về giữ bộ lọc/trang/vị trí.
6. Biển: tra cứu → lượt xuất hiện → sự kiện liên quan; không coi chuỗi cùng biển là xác minh chắc chắn danh tính liên camera.
7. Xem lại: camera/ngày → đoạn có video hoặc mốc sự kiện → phát đúng thời điểm; phân biệt không ghi/hết hạn/lỗi/mất kết nối.
8. Báo cáo: thời gian/phạm vi → tổng hợp → danh sách cùng bộ lọc → chi tiết → xuất đúng quyền.
9. Chẩn đoán: trạng thái chung → camera/module lỗi → nguyên nhân/hướng xử lý → xác nhận phục hồi.

Trang cần thiết: Giám sát, Sự kiện, Biển số, Báo cáo, Camera & AI, Hệ thống, Người dùng; Xem lại có lối vào phù hợp dù tích hợp vào camera hay trang riêng. Wireflow cụ thể còn phải thiết kế, không coi tên trang là quyết định bố cục.

## 8. Sự kiện, bằng chứng và báo cáo

Lưu camera/khu vực/module; thời điểm bắt đầu/phát hiện/kết thúc; lớp/track trong camera; biển; vùng; độ tin cậy; dữ liệu quyết định; phiên bản model/cấu hình; bằng chứng.

Tách vòng đời đang diễn ra/đã kết thúc với xử lý chưa xem/đang kiểm tra/đúng/báo sai/không đủ bằng chứng. Mở chi tiết không đồng nghĩa xác nhận. Thay đổi có người sửa/thời điểm/giá trị cũ và mới.

Cảnh báo realtime, popup/âm thanh tùy chọn, gộp/cooldown/chống trùng và quyền theo camera. Số chưa đọc được lưu bền vững theo người dùng; không dùng số thông báo nhận trong phiên làm số chưa đọc. Kênh ngoài P1 có thử gửi/retry/chống trùng.

Mặc định bằng chứng theo sự kiện: bộ đệm video nén 5–10 giây trước và 10–20 giây sau để thử ban đầu. Lưu gốc và lớp chú thích; đối chiếu timestamp/keyframe/main-sub. Trạng thái clip: chờ/đang tạo/sẵn sàng/lỗi/hết hạn/không cấu hình; không chờ vô hạn.

Lọc lịch sử theo thời gian/camera/khu vực/module/biển/mức/xác minh. Báo cáo ngày/giờ/camera/loại, kết quả xác minh và thời gian mất dữ liệu. Không đồng nhất không có sự kiện với không có dữ liệu. Báo sai trên tập đã xác minh ghi mẫu số; không suy ra recall toàn bộ từ phản hồi vận hành.

CSV P0; XLSX/PDF P1. Xuất nhiều dữ liệu theo job nền, giữ bộ lọc tại lúc tạo, phân biệt ID chọn với tất cả theo lọc, kiểm tra quyền ở lúc tạo và tải; trạng thái chờ/đang xử lý/xong/lỗi/hết hạn.

## 9. Ngân sách máy local 4 GB

- Thử 1 camera → 2 → chỉ thử 4 khi còn đủ tài nguyên/chất lượng; đây không phải cam kết năng lực.
- Khởi điểm khoảng 5 FPS AI/camera, đầu vào 416–640 theo model; xe nhanh/biển xuất hiện ngắn đo riêng.
- Detector nhỏ dùng chung; OCR theo lượt có hạn ngạch/thời hạn; hàng đợi ảnh giữ mới nhất, không tăng vô hạn. Sự kiện cần lưu bền vững dùng cơ chế riêng.
- Điều phối công bằng/ưu tiên, giới hạn đồng thời; đo detector/tracker/OCR/decoder/ảnh main/clip/lưới, RAM và nhiệt, cả khi nhiều xe xuất hiện.
- Runtime/FP16/TensorRT chốt sau đo tương thích và độ chính xác. Không kế thừa cấu hình model/thiết bị lớn của tham khảo.
- Quá tải: giới hạn → giảm tác vụ ưu tiên thấp → báo thiếu năng lực → ghi khoảng gián đoạn → phục hồi có kiểm soát. CPU fallback không được coi luôn đủ nhanh.
- Đo khởi động/tải cao/khi nóng; dự phòng VRAM theo phép đo cho OS/video/tải đột biến. Chưa biết CPU/RAM/đĩa đầy đủ nên chưa chốt năng lực hệ thống.

## 10. Công nghệ dự kiến

| Lớp | Phương án cơ sở | Cần xác nhận |
| --- | --- | --- |
| Web | React + TypeScript | UI riêng; không bắt buộc thư viện UI nguồn |
| API/AI | Python + FastAPI | Tải và đóng gói |
| Gateway | go2rtc; so sánh MediaMTX khi playback cần | Chọn một ở benchmark, không mặc định dùng cả hai |
| Video/ảnh | FFmpeg + OpenCV | Decode, clip, codec, đồng bộ |
| Inference | ONNX Runtime; đánh giá TensorRT | GPU/driver/model và bộ nhớ |
| Detector/tracker/OCR | Model nhỏ và pipeline biển VN | Dữ liệu, tài nguyên, giấy phép |
| Metadata/media | PostgreSQL; tệp local có chỉ mục | Retention, backup, khôi phục |
| Realtime | WebSocket và snapshot trạng thái | Reconnect và đối soát sau gián đoạn |
| Nền tảng | Một môi trường chính trước | Windows trực tiếp/WSL2/Linux qua thử nghiệm |

Không khóa phiên bản hoặc chọn MySQL/Redis/MediaMTX chỉ vì nguồn dùng chúng. Kiểm tra giấy phép thư viện/trọng số/dữ liệu trước dùng sản phẩm; không sao chép .env, khóa hoặc chứng chỉ.

## 11. Vận hành, quyền và lưu trữ

Tự khởi động; reconnect/backoff; heartbeat; phát hiện ảnh cũ; restart thành phần lỗi; log giới hạn; theo dõi CPU/RAM/VRAM/FPS/độ trễ/hàng đợi/đĩa/nhiệt khi đọc được. Lưu sự kiện trước gửi thông báo, retry có idempotency. Camera online không đồng nghĩa AI chạy.

Vai trò quản trị/vận hành/tra cứu, quyền theo camera và thao tác xem/xác minh/sửa/xuất/cấu hình. API kiểm tra quyền; phạm vi tất cả và danh sách được chọn phải rõ, không mặc định danh sách rỗng thành toàn quyền. Bảo vệ tài khoản camera, không lộ token/bí mật trong log hoặc liên kết chia sẻ. Truy cập từ xa có phương án xác thực và kết nối riêng, mặc định không công khai dịch vụ ra Internet.

Retention ảnh/clip/metadata riêng; hạn mức; gần đầy cảnh báo/dọn hết hạn; giữ bằng chứng quan trọng theo quyền; không lưu được phải báo và đánh dấu thiếu bằng chứng. Sao lưu/khôi phục cấu hình/DB, thử mất điện. Vùng riêng tư khác vùng loại trừ AI; quy định rõ bản xem/xuất nào cần che.

## 12. Lộ trình

Ước lượng cơ sở đã duyệt: khoảng 11–16 tuần, một người toàn thời gian có kinh nghiệm web/backend/tích hợp AI, có camera và model sẵn; huấn luyện/dữ liệu bổ sung tính riêng. Giai đoạn có thể giao nhau, không cộng cứng mọi cận trên.

| Giai đoạn | Ước lượng | Đầu ra/cổng kiểm tra |
| --- | --- | --- |
| 0. Đặc tả | 3–5 ngày | Nguồn camera, wireflow, dữ liệu và tiêu chí; hiện mới có tài liệu, chưa prototype |
| 1. Khả thi | 1–2 tuần | Benchmark RTX 3050; chốt model/runtime/gateway/OS/cấu hình pilot |
| 2. Camera | 2 tuần | Kết nối, xem, bố cục, trạng thái, quyền nền |
| 3. AI chung/quy tắc | 2–3 tuần | Detector/tracker, vùng/schema form, test-mode/ACK, ba quy tắc |
| 4. Biển số | 2–3 tuần | Ảnh rõ/OCR, chống trùng, tìm kiếm và sửa có log |
| 5. Sự kiện/báo cáo | 1–2 tuần | Bằng chứng, xác minh giữ ngữ cảnh, lịch sử, CSV/job |
| 6. Vận hành | 2–3 tuần | Retention/backup/recovery/soak/pilot |

Workflow P0 được đưa vào giai đoạn tương ứng. Ước lượng lại sau wireflow/benchmark; không bảo đảm giữ thời hạn khi yêu cầu chi tiết tăng. P1 preset/restore/fuzzy/XLSX/PDF không tự cộng vào cam kết P0.

## 13. Nghiệm thu

Chức năng: bật/tắt module/lịch/vùng đúng, không tắt model còn phụ thuộc; không áp cấu hình thiếu vùng; test không lẫn thật; config_version được engine ACK mới hiện đã áp dụng; giữ bộ lọc/trang/vị trí khi đóng chi tiết; OCR gốc/sửa/audit còn đủ; thiếu bằng chứng/gián đoạn rõ; xem/AI/ghi trạng thái riêng; xuất đúng quyền; restart và backup/restore giữ dữ liệu.

Hiệu năng mục tiêu, chưa đo: live LAN P95 khoảng ≤2 giây; cảnh báo P95 khoảng ≤3 giây sau đủ điều kiện nghiệp vụ trong cấu hình chốt. Quy tắc đỗ 60 giây không tính thời gian chờ 60 giây là độ trễ xử lý. Soak 72 giờ rồi pilot 7 ngày; không tăng bộ nhớ vô hạn/OOM; thử reconnect, worker crash, đầy đĩa, mất điện mô phỏng. Ghi cấu hình máy/camera/model/runtime/nhiệt để tái lập.

AI: tập thử tách hiệu chỉnh, có ngày/đêm/ngược sáng/đèn/mưa theo hiện trường; xe máy/ô tô/biển một-hai dòng; dừng ngắn/ùn chờ/quay đầu/che khuất; người sát vùng; camera rung/lệch/mất mạng/ảnh đứng. Đo precision/recall cấp sự kiện theo quy tắc ghép rõ; báo giả/camera/ngày; trùng; OCR đúng toàn chuỗi/không đọc được/bao phủ mọi lượt; bằng chứng dùng được. Chốt ngưỡng riêng từng module sau khả thi, không dùng một con số chính xác chung.

## 14. Đối chiếu yêu cầu và điểm chưa chốt

| Yêu cầu | Phần đáp ứng |
| --- | --- |
| Hiển thị stream | 4, 7, 9 |
| AI server/cảnh báo/đề xuất | 3, 5, 6, 8 |
| Report/lịch sử | 7, 8, 13 |
| Module trên một source | 3, 10 |
| Bật/tắt riêng camera | 4, 7, 13 |
| Local RTX 3050 4 GB | 9, 12, 13 |
| Chỉ kế hoạch chưa code | Trạng thái đầu tài liệu |
| Học workflow dự án thầy, UI riêng | 1, 7 và tài liệu đối chiếu |

Cần xác nhận trước lập trình: số/hãng/model/codec/RTSP/ONVIF/substream; CPU/RAM/đĩa/OS; xe chậm hay nhanh; ảnh biển ngày/đêm; thời gian giữ; xem từ xa/kênh ngoài; dùng cá nhân/nội bộ/sản phẩm. Chưa có dữ liệu thì giữ là giả định, không tự nhận đã khảo sát hiện trường.

## 15. Quyết định bổ sung v1.1

- Giữ bốn AI P0 và phạm vi kế hoạch đã duyệt.
- Camera làm trung tâm cấu hình, giám sát làm điểm vào vận hành.
- Bổ sung schema form, chạy thử an toàn, saved/applied có ACK vào đặc tả P0.
- Giữ ngữ cảnh giữa live/cảnh báo/chi tiết/lịch sử; tách sự kiện với vi phạm đã xác nhận.
- Học timeline, chuỗi lần xuất hiện, preset/history và xuất nền theo ưu tiên; không chép UI hoặc cấu hình triển khai nguồn.
- Khảo sát tham khảo chỉ qua mã nguồn; chưa chạy UI/AI, benchmark hoặc xác nhận mọi tính năng đầu-cuối.
