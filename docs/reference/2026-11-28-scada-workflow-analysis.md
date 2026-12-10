# Phân tích workflow dự án scada-camera-ai

Ngày khảo sát: 28/11/2026 (Asia/Saigon).
Nguồn người dùng chỉ định: D:/WORK2/CLONE/scada-camera-ai/scada-camera-ai.
Đích áp dụng: C:/Work/PROJECTS/AI_Monitoring.
Mục đích: học trình tự/ngữ cảnh thao tác để bổ sung kế hoạch, thiết kế giao diện riêng.

## 1. Phương pháp và giới hạn

Đã đọc các trang React, thành phần cấu hình/vẽ vùng/video, các đoạn API, worker và engine liên quan. Số dòng là bản nguồn đọc ngày khảo sát, không phải vị trí bảo đảm cho phiên bản tương lai.

Không có công cụ GitNexus được cung cấp trong phiên khảo sát; thư mục nguồn không có Git repository hoặc .gitnexus được phát hiện tại đường dẫn này. Áp dụng hướng dẫn gitnexus-exploring bằng khảo sát nguồn trực tiếp. Không có commit pin, đồ thị hoặc index freshness để xác nhận; SHA-256 cuối tài liệu nhận diện snapshot tệp, không thay lịch sử Git.

Đây là kiểm chứng tĩnh, chưa chạy UI/API/AI, kết nối camera, đo độ mượt hoặc kiểm thử đầu-cuối. Tách rõ quan sát nguồn, đề xuất cho sản phẩm mới và nội dung chưa xác minh ở thời gian chạy. Không đọc .env, khóa riêng, chứng chỉ hoặc dữ liệu camera; không cài gói/chạy dịch vụ/chỉnh sửa/sao chép tệp tham khảo.

## 2. Bản đồ điều hướng quan sát

Đăng nhập → Xem trực tiếp / Xem lại / Vi phạm / Biển số / Thống kê / Camera & AI / Hệ thống / Người dùng. Menu cấu hình và người dùng có điều kiện admin; thông báo toàn cục chuyển đến sự kiện theo query id.

Bằng chứng: web/src/App.tsx:72–116, :118–128, :164–174. Ẩn menu không tự chứng minh đầy đủ quyền; sản phẩm mới kiểm tra cả API.

Đề xuất: nhóm nhiệm vụ Giám sát, Sự kiện, Biển số, Báo cáo, Camera & AI, Hệ thống và Người dùng. Xem lại có lối vào riêng hoặc trong camera tùy wireflow, clip luôn truy cập từ sự kiện. Dùng Sự kiện làm thuật ngữ chung cho giao thông/phòng/xưởng/gia đình; Vi phạm là quy tắc lọc hoặc kết luận sau xác minh.

Không bắt buộc sao chép menu ngang, modal/drawer, thư viện thành phần hoặc hình thức trình bày của nguồn.

## 3. WF-01 — Lưới giám sát và camera tập trung

Quan sát: chọn 1/4/9/16 ô; khung đối tượng/ID/main stream; kéo đổi thứ tự; lưu theo tài khoản; mở rộng camera thấy video và cảnh báo liên quan; chọn cảnh báo sang /events?id=... .

Bằng chứng: web/src/pages/Live.tsx:15–20, :46–56, :61–69, :77–86, :91–115.

Áp dụng P0: lưới → camera → cảnh báo → bằng chứng → trở về. Lưu bố cục/camera đang chọn, không reset ngữ cảnh. 1/4 ô là mức thử ban đầu; không mang mặc định 9/16 ô sang máy 4 GB. Lưới ưu tiên luồng nhẹ; số luồng xem khác số camera AI.

Nghiệm thu: đăng nhập lại giữ bố cục; đóng camera giữ lưới; đóng cảnh báo giữ camera/vị trí. Khi quyền thay đổi, bỏ camera không còn quyền và thông báo rõ.

## 4. WF-02 — Thêm camera rồi cấu hình AI

Quan sát: danh sách → thêm/sửa → lưu; chọn tên hoặc nút tinh chỉnh → trang camera. Form có main/sub, tài khoản, nhóm/vị trí, FPS, bật và ghi hình. Camera có tab Module AI, Vùng, Thông tin, Mẫu và Lịch sử.

Bằng chứng: web/src/pages/Cameras.tsx:12–45, :63–71, :80–100; web/src/pages/CameraConfig.tsx:129–181.

Áp dụng P0: thêm bước kiểm tra nguồn/ảnh mẫu/codec/kích thước và lỗi đăng nhập/mạng khi phân biệt được. Sau lưu mở cấu hình trong ngữ cảnh, không buộc tìm lại. Tách nguồn camera, AI và ghi hình. Kiểm tra kết nối là đề xuất mới; chưa thấy thao tác đó trong form đã đọc.

Nghiệm thu: chưa có model vẫn xem được nguồn phù hợp; tắt AI không tắt xem/ghi ngoài ý muốn; không lộ mật khẩu khi đọc lại cấu hình.

## 5. WF-03 — Vẽ vùng/vạch/làn và hướng

Quan sát: ảnh nền → chọn polygon/line/lane → thêm điểm → xong điểm → hướng với lane → tên → lưu. Có bỏ điểm, kéo đỉnh, sửa, chụp lại nền và xóa xác nhận. Điểm chuẩn hóa theo kích thước ảnh.

Bằng chứng: web/src/components/ZoneEditor.tsx:23–39, :41–70, :73–85, :98–106, :116–145.

Áp dụng P0: cùng trình tự, thêm kiểm tra hình và phụ thuộc. Module bắt buộc vùng phải chọn rõ; Toàn khung là lựa chọn chủ đích, không dùng trống cho cả chưa cấu hình lẫn tất cả. Nháp/hủy/cảnh báo rời trang; chỉ áp dụng khi hợp lệ. Đổi góc camera cần xác nhận vùng. Vùng riêng tư khác vùng loại trừ AI.

Nghiệm thu: hướng ảnh khớp quy tắc; resize không lệch điểm; khác tỷ lệ/góc nhìn main-sub phải được xử lý, không âm thầm suy đoán ánh xạ.

## 6. WF-04 — Form module theo metadata

Quan sát: camera tải danh mục /modules và cấu hình riêng; lọc vùng theo loại; form sinh từ config_schema; enabled, test_mode, lịch và nút lưu. UI lịch có ngày trong tuần và khung qua đêm.

Bằng chứng: web/src/pages/CameraConfig.tsx:16–32, :37–80, :98–105; web/src/components/SchemaForm.tsx:4–39; core/base.py:235–245; api/routers/cameras.py:254–285.

Áp dụng P0: metadata/schema dựng form cho kiểu được hỗ trợ; kiểu phức tạp có renderer đăng ký riêng. Không hứa mọi schema tùy ý đều tự hiển thị đúng. Nhóm Cơ bản/Nâng cao; nhãn tiếng Việt, đơn vị, giới hạn, mặc định, ví dụ/lỗi. Lịch qua ngày/ngày ngoại lệ phải kiểm thử backend, không suy ra từ nhãn UI.

Nghiệm thu: thêm module đơn giản theo hợp đồng không sửa màn camera trung tâm; frontend/backend kiểm tra cùng quy tắc và schema version.

## 7. WF-05 — Chạy thử rồi áp dụng

Quan sát: test_mode có giải thích overlay debug không tạo vi phạm thật; engine đưa test flag vào overlay và bỏ qua nhánh bằng chứng với sự kiện thử. API tăng version, ghi ConfigHistory, commit và notify; UI nói đã lưu/áp dụng sau vài giây. Engine có reload theo tín hiệu hoặc chu kỳ.

Bằng chứng: web/src/pages/CameraConfig.tsx:46–63, :140–142; core/engine.py:225–259, :403–435, :440–448; api/routers/cameras.py:269–285.

Áp dụng P0: chỉnh → thử → quan sát → áp dụng. Bổ sung nháp / đang thử / đã lưu chờ áp dụng / đã áp dụng / lỗi, với config_version và ACK từ worker đúng phiên bản. Lưu DB thành công không đồng nghĩa đã áp dụng; các đoạn nguồn đã đọc chưa chứng minh xác nhận đầu-cuối này.

Thử không gửi kênh thật, không lẫn lịch sử/báo cáo thật; lưu thử nếu cần phải tách riêng, có nhãn/hết hạn. Preview dùng chung ngân sách, không nhân đôi model. Thay đổi qua cùng validation/audit; nháp không được âm thầm tác động quy tắc vận hành.

Nghiệm thu: engine offline thì báo chờ; từ chối có lý do/cấu hình còn hiệu lực; reconnect đối soát phiên bản, không báo thành công giả.

## 8. WF-06 — Cảnh báo và xác minh giữ ngữ cảnh

Quan sát: popup camera/ảnh/mức độ → sự kiện theo id. Events có lọc, bảng/lưới, chi tiết ảnh/clip/thuộc tính, sửa biển/OCR gốc/ghi chú, xác nhận hoặc báo nhầm. API lưu người/thời gian/audit và plate_original.

Bằng chứng: web/src/App.tsx:77–105; web/src/pages/Events.tsx:47–65, :91–143, :148–205; api/routers/events.py:114–157.

Áp dụng P0: nhận → mở đúng → kiểm tra → xác minh → quay lại. Không bắt buộc drawer giống nguồn. Giữ lọc/trang/vị trí; deep-link và cùng màn chi tiết từ live, biển, báo cáo, xem lại. Thêm không đủ bằng chứng; tách vòng đời và xử lý, mở không đồng nghĩa xác nhận.

Nguồn ở một số trường hợp suy ra Clip đang được tạo từ thiếu URL; bản mới cần trạng thái chờ/lỗi/hết hạn/không cấu hình bền vững. App nguồn đếm alerts.length của phiên; bản mới phải có trạng thái chưa đọc bền vững theo người dùng.

Nghiệm thu: quyền đúng, danh sách/chi tiết/thống kê cập nhật nhất quán; OCR gốc còn; sự kiện mới không làm nhảy vị trí người đang đọc.

## 9. WF-07 — Xem lại theo thời gian

Quan sát: camera/ngày → đoạn ghi và sự kiện → timeline hai loại dữ liệu → chọn thời điểm/mốc → video và chi tiết sự kiện.

Bằng chứng: web/src/pages/Playback.tsx:21–39, :44–76.

Áp dụng: clip sự kiện P0; timeline bản ghi khi bật ghi liên tục là lựa chọn. Tách bản ghi/sự kiện/gián đoạn; có mốc không bảo đảm còn video. Thống nhất timezone, thử qua nửa đêm, không bỏ âm thầm mốc vượt giới hạn tải.

Nghiệm thu: đúng camera/thời điểm; không ghi, đã dọn, lỗi truy vấn và mất nguồn hiển thị khác nhau. Đóng chi tiết giữ vị trí đang xem lại.

## 10. WF-08 — Biển số và chuỗi xuất hiện

Quan sát: Tra cứu/hành trình, Lượt đọc, Danh sách đen/trắng. Tìm gần đúng có nhãn; chọn biển xem timeline lượt đọc và sự kiện; danh sách có hết hạn.

Bằng chứng: web/src/pages/Plates.tsx:12–68, :73–110, :117–153.

Áp dụng: P0 chính xác/một phần/lượt xuất hiện; P1 gần đúng. Gọi chuỗi lượt ghi nhận theo biển, không coi là chứng minh chắc chắn cùng xe liên camera. Gợi ý gần đúng không tự biến thành kết luận hoặc sửa OCR.

Miễn trừ cần thiết kế khác: label whitelist nguồn nói bỏ qua vi phạm; worker on_event gắn whitelisted rồi không broadcast/notify. Bằng chứng: worker/main.py:148–163. Bản mới miễn trừ theo camera/module/lịch, vẫn lưu lý do; không mặc định miễn mọi cảnh báo an toàn.

Nghiệm thu: phân biệt lượt đọc thường và cảnh báo, sửa giữ gốc/audit, truy vấn/bằng chứng đúng quyền.

## 11. WF-09 — Preset và khôi phục

Quan sát: lưu camera thành mẫu; áp mẫu có xác nhận; lịch sử old/new có khôi phục. API remap vùng khi áp preset và notify sau restore.

Bằng chứng: web/src/pages/CameraConfig.tsx:119–125, :150–179; api/routers/cameras.py:359–395, :407–447.

Áp dụng: audit P0, preset/restore UI P1. Tách tham số/lịch khỏi hình học; mặc định không chép tọa độ sang góc khác. Nếu chọn hình học phải xem trước/chạy thử. Hiển thị thêm/ghi đè, giữ cấu hình trước; khôi phục tạo phiên bản mới và validate phụ thuộc/schema, không xóa lịch sử.

Nghiệm thu: không gán nhầm ID vùng, không chép RTSP/mật khẩu/quyền khi áp mẫu AI; có đường phục hồi nếu áp dụng lỗi.

## 12. WF-10 — Báo cáo và xuất nền

Quan sát: Reports lọc thời gian/camera; tổng/chưa xử lý/xác nhận/báo sai trên tập đã xác minh; biểu đồ ngày/loại/giờ/camera và điểm nóng. Events tạo job xuất theo lọc/ID, theo dõi trạng thái/tải. API lưu ExportJob; worker pending → running → done/error.

Bằng chứng: web/src/pages/Reports.tsx:28–37, :68–70, :89–141; web/src/pages/Events.tsx:67–84; api/routers/reports.py:108–136; worker/main.py:298–316.

Giới hạn: tab lưu lượng có trạng thái cần module giai đoạn sau khi thiếu dữ liệu; có UI không chứng minh tính năng hoàn chỉnh. Reports đã đọc chưa có handler click biểu đồ chuyển Events; drill-down là bổ sung cho sản phẩm mới.

Áp dụng: P0 báo cáo → danh sách cùng lọc → chi tiết; CSV/job nền theo quy mô; P1 XLSX/PDF. Có lịch sử job để rời màn vẫn tìm lại; chờ/lỗi/thử lại/hết hạn rõ. Phân biệt xuất ID chọn với mọi kết quả bộ lọc. Không tải cả DB vào trình duyệt để xuất.

Nghiệm thu: tổng/danh sách nhất quán theo định nghĩa; quyền ở lúc tạo/tải; ghi mẫu số báo sai; không trộn thử; khôi phục trạng thái job khi worker restart theo chính sách.

## 13. WF-11 — Chẩn đoán và kênh thông báo

Quan sát: System có engine, số camera, latency detector/OCR, hàng đợi, nhiệt/VRAM/đĩa và camera FPS/trạng thái/lỗi. Admin thêm kênh, chọn loại/mức tối thiểu, gửi thử.

Bằng chứng: web/src/pages/System.tsx:9–54, :61–109.

Áp dụng: chẩn đoán P0, kênh ngoài P1. Từ camera suy giảm mở đúng chẩn đoán; tách FPS yêu cầu/thực, nguồn/AI, gửi/chờ/thất bại. Báo cáo khoảng gián đoạn. Gửi thử có nhãn, không tạo vi phạm.

Nghiệm thu: phân biệt decode/GPU/model/đĩa/ngoài lịch khi có dữ liệu; API online không đủ để báo camera/AI online.

## 14. Ma trận kế thừa và điều chỉnh

| Khía cạnh | Kế thừa | Điều chỉnh |
| --- | --- | --- |
| Giám sát | Lưới → camera → cảnh báo | 1/4 ô trước; giữ ngữ cảnh/quyền |
| Cấu hình | Camera làm trung tâm, preview/form module | Nháp, validate, test tách, worker ACK |
| Vùng | Polygon/line/lane/hướng | Phạm vi rõ, phụ thuộc, khác FOV/đổi góc |
| Xác minh | Ảnh/clip/sửa OCR | Không đủ bằng chứng và trạng thái bền vững |
| Biển số | Lượt đọc tách cảnh báo, timeline | Không khẳng định danh tính; miễn trừ có phạm vi |
| Xem lại | Đoạn ghi và mốc | Mặc định theo sự kiện, khoảng trống trung thực |
| Báo cáo | Lọc/tổng hợp/xuất nền | Drill-down mới, job bền vững, mẫu số rõ |
| Tái dùng | Preset/history | P1, preview/diff, không chép vùng mặc định |
| Video lỗi | Thử phương thức phát khác | Hiển thị chế độ/độ mới, không giả live |
| Công nghệ | Học ranh giới chức năng | Benchmark lại cho 4 GB, không sao stack |

VideoPlayer.tsx:74–119 có nhánh WebRTC → HLS → snapshot; :167–168 bỏ overlay khi metadata cũ. Đây là nhánh trong nguồn, không chứng minh mọi codec/trình duyệt đều chạy được. Bản mới giữ phục hồi/trung thực, chọn gateway qua benchmark.

Nguồn AI: core/config_store.py:78–82 lấy rtsp_main hoặc proxy tương ứng; Cameras cũng gắn main với AI/ghi hình. Bản mới vẫn ưu tiên sub cho phân tích thường, main cho biển/bằng chứng và đo đồng bộ. README.md:3–4 mô tả server Ubuntu 24.04 + RTX 5060 Ti, không phải cấu hình đã thử trên RTX 3050 Laptop.

## 15. Backlog đặc tả trước lập trình

| ID | Đầu ra | Mức | Điều kiện hoàn tất |
| --- | --- | --- | --- |
| UX-01 | Wireflow thêm camera/cấu hình | P0 | Có lỗi nguồn, thiếu vùng, chưa lưu |
| UX-02 | Trạng thái cấu hình/ACK/thử | P0 | Saved khác applied, thử khác thật |
| UX-03 | Giám sát/sự kiện/xác minh | P0 | Ngữ cảnh, quyền và deep-link |
| UX-04 | Bằng chứng/playback | P0 | Chờ/lỗi/hết hạn/không ghi/gián đoạn |
| UX-05 | Biển số/miễn trừ | P0/P1 | Gốc/sửa, lượt/cảnh báo, phạm vi |
| UX-06 | Báo cáo/xuất | P0/P1 | Bộ lọc, quyền tải, job |
| UX-07 | Preset/restore | P1 | Preview/diff, remap vùng, version mới |
| PERF-01 | Ma trận benchmark | P0 | 1 → 2 → tùy tải 4 cam, OCR burst/clip/lưới |
| QA-01 | Ca nghiệm thu workflow | P0 | Gắn WF-01…WF-11, chưa đánh dấu đã chạy |

Wireflow/prototype, hợp đồng API chi tiết, benchmark và thực thi QA là công việc tương lai; phiên này mới có tài liệu kế hoạch và đối chiếu nguồn.

## 16. Snapshot bằng chứng

Tệp dưới đây được băm để nhận diện bản tham khảo, không sao chép nội dung. Khi nguồn đổi phải đọc lại đoạn liên quan; dòng cũ có thể không còn đúng.

| Tệp tương đối trong dự án tham khảo | SHA-256 |
| --- | --- |
| README.md | 5ea7984a25875ed031bc097a4d1187547e3d8a17a4fdc76609cff5cd39cddead |
| web/src/App.tsx | 7a8a8648dbfee2d30e28543fc98c3e66344a1d4184afb64e82f72d298d494430 |
| web/src/pages/Live.tsx | 8121cf192a02fad028f383dcc09fdbfc3446ff9cd33982f65afd360f3b4ebc17 |
| web/src/pages/Cameras.tsx | 3758412bccdd108620b8b9e869d9591eb3257c8383a99c7aabc79985f3d6c230 |
| web/src/pages/CameraConfig.tsx | 576d77568f58b9629baebec86c6f4188dbeac1489ca2d00c619c87c74d5621dd |
| web/src/pages/Events.tsx | c74198d1f5bd857e9e8e29186c14c60fc14c1300f811c8530a1a0e7f3d77d97d |
| web/src/pages/Playback.tsx | 3502865e6c0218972feaa7165475f53ef22dfc7219458098e3bf82183fe58562 |
| web/src/pages/Plates.tsx | ecf5b59b3242dac3bb61d6cf4135259d2048756f0113bc51111da2cde4f0b53f |
| web/src/pages/Reports.tsx | c0534bdcb44ed0027b8445ad46f51442257cff81ec90fc8c6ecafec98c31f0bc |
| web/src/pages/System.tsx | 951cf803b3e1002279474d5062cdd8c639557cf1d54652b508ab08ac8e559c94 |
| web/src/pages/Users.tsx | 94e9bd94f8c02575df1bd90744d2e06d5c03fa7539d6a25064bb854c857eb386 |
| web/src/components/ZoneEditor.tsx | 5faeb275937b29aaeadbb9b9eb2bbe7bb6cea52425c58a92756feefe8227d80c |
| web/src/components/SchemaForm.tsx | fd225dbea9d0bf03868d79addc2af13d01a09cc9bee4dbd76f21a6730eb495d8 |
| web/src/components/VideoPlayer.tsx | 33aaa87f75ad301922cc70417c00a4e1f116e128b655ff466f3476604818d0f3 |
| api/routers/cameras.py | 033f4fdea0df88d8d3e3977d93c984a2ce01f3b41dc38427b90687facd98d6de |
| api/routers/events.py | d4f74136d417aad88ab39b9b6ef084131f0ddd9ade15dc5819f4d9ab15628734 |
| api/routers/reports.py | abac15c5fc894f3f5604cb54e385a105d38c54e60054ecb1a4b8d003d6533f8b |
| core/base.py | e6a259ea79895e27bedbafbe64a76acbf6a7e61c3bbce51613d7110289118d15 |
| core/config_store.py | 8c4ad22d6446c7ecc2d5b8caf5c3ec4fb0a2175708e131dbb4d664c30739b73b |
| core/engine.py | 1e6ce97be706be93a50766549c26d0231adb95f6ad65bdf901e6f21372385469 |
| worker/main.py | 502e7715cc103bf59c10bfcd060587d37132ac68e045cf765ee7655c3ef7d120 |

Kết quả: đã phân tích qua nguồn; chưa xác minh runtime/hiệu năng. Chưa có mã triển khai trong dự án đích.
