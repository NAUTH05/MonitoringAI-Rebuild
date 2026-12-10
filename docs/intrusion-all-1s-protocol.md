# Quy tắc nghiên cứu: intrusion-all-1s-v1

Ngày chốt: 05/12/2026 (Asia/Saigon). Văn bản này thay thế lựa chọn chỉ người ngồi xe máy.

## 1. Định nghĩa trước khi gán nhãn

- Mọi đối tượng trong phạm vi model đều có thể vi phạm; không miễn cho người đi bộ, người lái xe, người ngồi sau hay phương tiện. Model đang cài nhận diện person, motorcycle, car, bus, truck. Xe đạp chưa có lớp model riêng: vẫn ghi bicycle trong GT nếu quan sát được để sai sót không bị giấu; người trên xe đạp vẫn ghi person. Không tuyên bố phát hiện động vật hay mọi loại vật thể ngoài các lớp này.
- Đơn vị: một đối tượng quan sát được, một lần vào một ROI. Người và xe là các đối tượng riêng; hai người trên một xe = tối đa ba dòng GT nếu cả ba quan sát được. Không suy đoán người bị che hoàn toàn trong ô tô. Không gọi số cảnh báo là số người hay số xe nếu chưa phân lớp.
- Điểm vào ROI: đáy giữa hộp bao đối tượng do con người ước lượng trên ảnh gốc; người dùng hộp người, xe dùng hộp xe. Giữ nguyên polygon đã chốt trước khi xem kết quả AI. Không dùng điểm đáy của xe thay cho điểm người.
- Bắt đầu `t_start_s`: khung đầu tiên điểm đại diện nằm trong ROI. Kết thúc `t_end_s`: khung đầu tiên ra ngoài. Dùng giây PTS của video gốc. Chỉ ghi dương tính khi `t_end_s - t_start_s >= 1.0`; không cộng sẵn một giây vào thời điểm bắt đầu.
- Cảnh báo hợp lệ sớm nhất tại `t_start_s + 1.0`. Một đối tượng còn liên tục ở trong vùng chỉ tính một lượt; ra rồi vào lại là lượt mới. Đối tượng đã ở trong ROI ngay đầu video: đánh dấu left_censored trong ghi chú, không coi là lượt vào độc lập; nên quay thêm ít nhất 3 giây trước và 5 giây sau mỗi tình huống.
- Trong phần mềm, mất quan sát hoặc ra ngoài làm reset bộ đếm; một khoảng trống giữa các mẫu trên 2.5 giây cũng reset. ID tracker bị đổi có thể tạo cảnh báo lặp: tính là lỗi DUP so với một lượt GT, không tách GT theo ID của AI.
- Giao thức so khớp hiện tại của MAI-BENCH: ghép một-một theo video và khoảng thời gian, dung sai sau kết thúc 3 giây. Báo cáo cấp lượt theo thời gian, không phải mAP hộp bao hay định danh xuyên camera. Trường hợp nhiều đối tượng đồng thời cần người đánh giá kiểm tra thêm. Luật gốc AI_MONITORING_EXPORTED là kết quả triển khai; C0–C5 là đối chiếu luật nghiên cứu lịch sử, không đổi tên thành bản triển khai.
- Ranh giới ROI, ngưỡng confidence 0.45, dwell 1.0 giây và tập lớp phải được chốt trước TEST. Các ca sát ranh, che khuất, không đủ bằng chứng ghi vào ghi chú để hai người phân xử; không tra log AI để quyết định.

## 2. Bạn chuẩn bị phần 3: video độc lập

1. Quay/xuất video nguyên gốc, không overlay AI, không tua nhanh, không cắt chỉ giữ những lần hệ thống phát hiện. Giữ FPS/PTS gốc; file video là nguồn chạy thật. Không cần đổi xuống 15 FPS.
2. Có ít nhất hai vị trí camera thực, nhiều phiên quay khác nhau (khác thời điểm/điều kiện). Tạo tên rõ: `CONG01_P01_20261206_0800.mp4`. Nếu nhiều camera cùng một phiên thực địa, dùng cùng mã phiên để chúng luôn ở cùng split.
3. Chia theo phiên quay khoảng 30% VAL, 70% TEST trước khi gán nhãn và xem kết quả. Có ít nhất một phiên VAL và hai phiên TEST độc lập để tính khoảng tin cậy theo cụm phiên; nên có nhiều phiên hơn mức sàn này. Không cắt một bản quay thành hai tập, không dùng video lặp hoặc bản sao để tăng số mẫu. Hai video hiện tại được đánh dấu exploratory; chúng chưa đại diện tập TEST độc lập.
4. Mục tiêu tối thiểu theo hướng dẫn thầy: 139 lượt xâm nhập trong TEST; ít nhất 25% bị che khuất (`chan_che`); ít nhất 30 lượt đi ngoài vùng/không đủ một giây; ít nhất 10 giờ nền được xem và xác nhận đầy đủ. Tỷ lệ 30/70 tính theo thời lượng các phiên; số phiên phải được nêu riêng. Người/xe cùng một tình huống có tương quan: không gọi chúng là các phép thử thống kê độc lập chỉ vì có nhiều dòng GT. Benchmark dùng bootstrap theo cụm phiên và báo ICC/DEFF; 139 là sàn ban đầu, có thể cần thu thêm nếu hiệu ứng cụm lớn. Đủ cả sáng/tối, đông/thưa, người/xe, dừng trước ranh, đi song song ranh, vào rồi ra rồi vào.
5. Video âm tính vẫn phải có dòng trong videos.csv, thời lượng được xem đầy đủ và `annotations_complete=True` sau phân xử, dù labels không có dòng nào. Đoạn âm tính n phải không chồng lên bất cứ đối tượng xâm nhập đủ điều kiện nào.
6. Dùng `C:\Work\PROJECTS\AI_Monitoring\mai-bench\studies\intrusion-all-1s-v1\data` cho nhãn; video có thể nằm ở ổ khác. Giữ nguyên file đã đăng ký; SHA256 sẽ phát hiện thay đổi. Không lưu bot token hoặc chat ID vào dữ liệu nghiên cứu chia sẻ.

## 3. Gán nhãn A/B độc lập

Hai người dùng cùng video gốc và ROI, mỗi người tự xem; không xem snapshot phát hiện, sự kiện, video có hộp AI, nhãn của người kia hoặc kết quả benchmark. A xem toàn bộ tập; B xem độc lập ít nhất 20% thời lượng có cả dương/âm, các vị trí và điều kiện. Chọn các đoạn kiểm tra chéo trước khi chạy AI; không chỉ chọn đoạn dễ.

Cài môi trường GUI riêng một lần trong PowerShell, ở thư mục dự án:

```powershell
.\scripts\setup-bench-label.ps1
```

Mở video số 1 trong danh mục, A và B làm vào các lượt riêng:

```powershell
.\scripts\label-intrusion-study.ps1 -Annotator A -VideoIndex 1
.\scripts\label-intrusion-study.ps1 -Annotator B -VideoIndex 1
```

Phím: Space phát/dừng; a/d lùi/tiến một khung; j/l lùi/tiến 5 giây; [/] đổi tốc độ. 1 = rõ, 2 = che khuất. Chọn loại đối tượng: 4 người, 5 xe máy, 6 xe đạp, 7 ô tô, 8 xe buýt, 9 xe tải. s đặt lúc vào; e đặt lúc ra và lưu. n hai lần đánh dấu một đoạn âm tính; u bỏ dòng vừa thêm trong phiên đang mở; q lưu và thoát. Công cụ chỉ vẽ ROI, không vẽ kết quả AI. Chế độ này luôn một đối tượng mỗi dòng, không gộp bằng phím m. Quay lại cùng thời điểm để đánh dấu người/xe khác nếu có nhiều đối tượng đồng thời.

Không nhấn s ở lúc xuất hiện cảnh báo, mà ở lúc tự quan sát điểm đại diện đi vào ROI. Không lưu dương tính dưới một giây. Những lần băng ngang nhanh dưới một giây được ghi là tình huống âm tính, trừ khi có đối tượng khác đang xâm nhập đủ điều kiện.

Cấu trúc nhãn:

```text
video,event_id,t_start_s,t_end_s,tang,so_nguoi,annotator,object_label
```

`video` phải giống hoàn toàn giá trị trong videos.csv (kể cả đường dẫn); `event_id` duy nhất trong mỗi video; so_nguoi=1 là trường tương thích cũ, ở giao thức này mang nghĩa một đối tượng. Hai đối tượng có thể có khoảng thời gian y hệt nếu event_id khác nhau. `object_label`: person/motorcycle/bicycle/car/bus/truck. Ghi chú ngoài schema có thể thêm cột `note`.

A lưu labels_A.csv/negatives_A.csv, B lưu labels_B.csv/negatives_B.csv. Không sửa đè hai bộ nhãn gốc sau đối chiếu. Sau khi thực sự xem, ghi các khoảng đã xem vào review_coverage.csv:

```text
video,annotator,t_start_s,t_end_s
```

File mẫu đang để trống có chủ ý. Ví dụ định dạng chỉ để minh họa: một dòng A từ 0 đến 300 nghĩa là A đã xem hết 300 giây; không chép số này cho video khác. Thoát bằng q không tự chứng minh đã xem hết video.

Tôi sẽ tính Cohen kappa trên các cửa sổ 1 giây được cả A/B xem (nhãn hiện diện xâm nhập ở điểm giữa cửa sổ); yêu cầu kappa >= 0.80. Đây là đồng thuận hiện diện theo thời gian, không phải đồng thuận định danh từng đối tượng. Nếu chưa đạt, hai người làm rõ quy tắc rồi đánh giá lại trên đoạn độc lập, lưu cả lần trước. Sau đó phân xử bất đồng để tạo labels.csv và negatives.csv cuối; giữ nguyên A/B. Đặt annotations_complete=True cho các video đã xem đủ và phân xử xong; chỉ đổi data_kind sang EMPIRICAL khi toàn bộ dữ liệu dùng tính chỉ số đủ điều kiện. Các xác nhận trong annotation_attestation.json do người gán nhãn đánh dấu, không do AI suy ra.

## 4. Đăng ký video mới

Trong ứng dụng, thêm video file, vẽ một ROI vùng cấm đúng vị trí, bật intrusion ở chế độ thật, chọn đối tượng Tất cả và thời gian 1 giây. Camera FPS=0 để theo nguồn. Sau khi đóng ứng dụng, đăng ký từng phiên vào bộ nghiên cứu bằng lệnh trong README hướng dẫn hoặc gửi cho tôi danh sách video, mã camera, phiên, split và vị trí thực để đăng ký. Không tự chép ROI của camera khác sang video mới.

videos.csv gồm: video,phien,split,camera_id,roi_file,camera_config_file,annotations_complete,physical_location. split=val/test/exploratory. Các file camera export phải được xuất từ cấu hình đang chạy để giữ nguồn gốc; chỉ sửa nhãn không được sửa ngược file export.

## 5. Phần tôi thực hiện

- Cập nhật cấu hình thật và xuất baseline mới all/1s; giữ nguyên lịch sử cũ, không trộn các lượt person/0s vào nghiên cứu mới.
- Kiểm tra clip ảnh/video; clip ngữ cảnh 2 FPS, không âm thanh, mục tiêu 3 giây trước + 5 giây sau xác nhận. Cảnh báo cách nhau <=2 giây trên cùng camera có thể cùng tham chiếu một clip; số sự kiện và số file vật lý phải được báo riêng. Clip thiếu ngữ cảnh trước/sau, có khoảng trống giữa khung trên 1.1 giây hoặc bị đóng đoạn được gắn partial. Clip đọc được đến hết không đồng nghĩa đủ ngữ cảnh; phải báo riêng số partial và số clip lỗi/thiếu.
- Khi bạn giao nhãn, kiểm tra độc lập, nguồn gốc, split, số lượng, coverage và kappa; chạy native ONNX replay + các luật đối chiếu + báo cáo TP/FP/DUP/FN, Precision/Recall/F1, khoảng tin cậy và bảng của MAI-BENCH. Replay offline xử lý đủ khung là đánh giá thuật toán; để đánh giá triển khai thời gian thực, tôi sẽ chạy riêng một lượt phát đầy đủ trên server, so khớp sự kiện production bằng PTS và giữ cả ảnh hưởng của các khung không kịp xử lý. Hai kết quả được đặt tên riêng, không dùng F1 offline thay cho F1 realtime hai luồng. Chưa có GT thì độ chính xác là NOT MEASURED, không phải 0% hay 100%.
- Đo tải RTX 3050 ở 1 và 2 luồng: mỗi mức 5 lần độc lập, 30 giây làm nóng + ít nhất 600 giây đo/lần. Phát lặp video được dùng cho đo tải, không tạo thêm mẫu GT. Máy có capture_limit=2; không tuyên bố đã đo >2 luồng. Lưu FPS thật, độ trễ ONNX, CPU/RAM/GPU/VRAM và tình trạng logger; tài nguyên là toàn máy.
- Đo Telegram thật trong đợt riêng với bot/đích đang cấu hình, giữ cooldown; không gửi lại lịch sử. Tách ảnh/video, chính sách bỏ qua, hàng đợi, lỗi, thời gian API round-trip đơn điệu và thời gian xác nhận luật đến Bot API ACK (đồng hồ máy). Không gọi ACK là đã đọc hoặc đã hiện trên điện thoại. Đợt tải tắt Telegram để phân biệt ảnh hưởng mạng với giới hạn GPU.

Bạn chỉ cần giao lại thư mục nhãn A/B + cuối cùng, review coverage, danh mục video/ROI và video gốc còn đọc được. Tôi phụ trách chạy đánh giá, đo tải và xuất kết quả; bạn không cần tự tính F1.

Đăng ký một video mới sau khi cấu hình camera (thay ID, mã phiên và vị trí thực):

```powershell
.\.venv\Scripts\python.exe .\scripts\intrusion_study.py register --camera file-ID --session P01 --split val --physical-location CONG01
```

Dùng split test cho các phiên TEST độc lập. Xem danh mục đánh số video bằng `(Import-Csv .\mai-bench\studies\intrusion-all-1s-v1\data\videos.csv) | Format-Table video,phien,split,camera_id,physical_location`. Camera cũ exploratory không được đăng ký lại như video mới.

Kiểm tra sẵn sàng (chưa đủ nhãn sẽ trả mã 2 kèm danh sách thiếu):

```powershell
.\.venv\Scripts\python.exe .\scripts\intrusion_study.py check
```

Lệnh đánh giá tôi sẽ chạy sau khi bạn bàn giao: `python scripts/intrusion_study.py evaluate` trong môi trường dự án. Nó từ chối chạy nếu thiếu nhãn độc lập/coverage/split, không tự tạo GT. Báo cáo tính thời gian từ PTS; không được gọi là độ trễ camera vật lý tới điện thoại.

Đường dẫn chiến dịch đo tải lưu ở `var\operations-study-latest.txt`. Xem trạng thái: `Get-Content (Join-Path ((Get-Content .\var\operations-study-latest.txt -Raw).Trim()) 'progress.json')`. Nếu chiến dịch còn chạy, dừng an toàn riêng bằng `.\scripts\stop-study.ps1`. Không bật thêm bản AI_Monitoring hoặc benchmark GPU khác trong lúc đo. Có thể chuẩn bị danh mục/nhãn; nếu đồng thời dùng các ứng dụng nặng, số CPU/GPU toàn máy sẽ bao gồm chúng và phải công bố.

Lưu ý đo Telegram: bot chính hiện lọc từ High trong khi intrusion chính là Medium. Chiến dịch Telegram dùng High trên cơ sở dữ liệu đo riêng để kiểm tra ảnh/video thật; không sửa mức lọc bot hay mức cảnh báo chính. Nếu muốn hệ thống chính tự gửi mọi xâm nhập sau này, cần đặt mức cảnh báo camera >= mức tối thiểu của bot trong giao diện.
