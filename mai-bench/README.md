# MAI-BENCH cho AI_Monitoring

Bản chuyển đổi `0.3.0-ai-monitoring`, ngày 05/12/2026. Sao chép từ bộ công cụ của giáo viên tại `C:\Work\PROJECTS\monitoringAI\mai-bench`; mã nguồn dự án cũ không bị sửa. Thông tin nguồn và SHA256 ban đầu ở `UPSTREAM.json`. Tài liệu, cấu hình, bộ kiểm thử và bản vá **cho dự án cũ** được giữ trong `upstream/` để đối chiếu.

Bản này dùng trực tiếp `ai_monitoring.inference.OnnxDetectors`, `CentroidTracker`, `core.rules.RuleEngine` và module `intrusion`. Không dùng model PT, ByteTrack hay bảng PostgreSQL của dự án cũ. Các biến thể C0–C5 vẫn giữ ý nghĩa nghiên cứu lịch sử của thầy; baseline hiện tại mang tên **AI_MONITORING_EXPORTED** hoặc **AI_MONITORING_DECLARED**.

## 1. Chuẩn bị ứng dụng và dữ liệu

Chạy các lệnh PowerShell từ `C:\Work\PROJECTS\AI_Monitoring`:

```powershell
.\scripts\setup-bench.ps1
```

Trong ứng dụng, thêm video có sẵn → tạo nguồn video → vẽ một vùng polygon → bật **Người vào vùng cấm**, chọn vùng đó, bỏ **Chạy thử**, dùng lịch cả ngày → lưu. Bật camera. Đặt **Giới hạn FPS AI = 0** để theo nguồn; số dương là giới hạn riêng do người dùng chọn, có thể lớn hơn 15 và có phần thập phân. Module bật sẵn được chạy ngay khi server khởi động, không cần mở trang preview.

Video file mặc định là nguồn vận hành thật: ảnh, clip, lịch sử, báo cáo và hàng đợi Telegram dùng chung với RTSP. Camera mô phỏng vẫn là dữ liệu thử. Lịch sử thử trước đây giữ nguyên; migration một lần chuyển cấu hình file hiện hữu sang chạy thật và FPS nguồn, có audit. Thời điểm sự kiện là thời gian xử lý hiện tại; vị trí gốc trong file nằm ở `details.video_position`, lượt phát ở `details.video_generation`.

Xuất dataset từ cấu hình đang lưu, chỉ đọc SQLite:

```powershell
Push-Location mai-bench
..\.venv\Scripts\python.exe -m mai_bench prepare -c config.yaml --session area-P01 --split exploratory
Pop-Location
```

`prepare` xuất `data/videos.csv`, ROI, snapshot camera/module, header nhãn/đoạn âm tính. Có thể chọn `--camera ID1 ID2`. Mỗi camera trong dataset xâm nhập cần đúng một vùng đang bật và lịch cả ngày. Không ghi đè dataset/nhãn đang có: dùng cấu hình mới với các đường dẫn `data/*` và `project.out_dir` khác cho phiên mới. File video gốc được tham chiếu bằng đường dẫn tuyệt đối, không sao chép. Không xuất RTSP/password/token bot.

`config.yaml` là cấu hình cá nhân, không đưa vào Git; `config.example.yaml` là mẫu. Nếu dùng `CAMAI_DATA_DIR`, `CAMAI_DATABASE_URL`, model hoặc provider riêng, chỉnh đường dẫn tương ứng trong config. Collector hiện hỗ trợ **SQLite local của AI_Monitoring**; không dùng DSN PostgreSQL của phần mềm cũ. Backend vẫn có đường cấu hình PostgreSQL riêng nhưng adapter benchmark này chưa hỗ trợ PostgreSQL.

## 2. Chạy thật và đo song song

Dừng phiên ứng dụng đang chạy, sau đó:

```powershell
.\scripts\run-bench.ps1
```

Script kiểm thử adapter → kiểm tra dataset/model → tạo manifest → khởi động ứng dụng tại `http://127.0.0.1:8100` kèm telemetry và tiến trình đo tài nguyên. Trên trang **Hệ thống**, xem trạng thái MAI-BENCH và **FPS nguồn / thu / AI**. Khi đo, tránh thay đổi video, ROI, FPS, module hoặc model giữa phiên; cấu hình thay đổi sẽ tạo log mới và phải xuất lại snapshot cho phiên tương ứng.

Nếu cổng đang được sử dụng, wrapper dừng ngay trước khi tạo manifest/monitor và hướng dẫn dùng `stop.ps1` rồi chạy lại. Không thể gắn đầy đủ telemetry vào server được khởi động trước đó khi chưa bật MAI-BENCH; không chạy server thứ hai trên cổng khác nhưng cùng DB để né lỗi cổng.

Benchmark ghi kết quả từ **chính vòng xử lý đang chạy**; không chạy thêm detector song song. `monitor` ghi tài nguyên toàn máy và GPU index 0 mỗi giây, bao gồm tải từ ứng dụng khác. Muốn đo riêng thủ công:

```powershell
Push-Location mai-bench
..\.venv\Scripts\python.exe -m mai_bench monitor -c config.yaml --tag cams1-trial1 --seconds 600
Pop-Location
```

Ghi lại giờ bắt đầu/kết thúc, thí dụ `2026-12-05T20:15:00+07:00`. Với đánh giá sự kiện, nên tắt lặp và để chạy trọn file; nếu bật lặp, chọn duy nhất một lượt qua `live.generation` (mặc định 0). Tạm dừng, phát lại hoặc nhiều lần khởi động trong cùng khoảng thu có thể làm phiên không hợp lệ để tính accuracy toàn file.

Dừng bằng script hiện có; wrapper tự dừng tiến trình monitor mà nó tạo và đóng log:

```powershell
.\scripts\stop.ps1
```

Sau khi dừng, tóm tắt và thu sự kiện, thay thời gian bằng khoảng thực tế:

```powershell
Push-Location mai-bench
..\.venv\Scripts\python.exe -m mai_bench live -c config.yaml
..\.venv\Scripts\python.exe -m mai_bench collect -c config.yaml --since '2026-12-05T20:15:00+07:00' --until '2026-12-05T20:25:00+07:00'
Pop-Location
```

Log gzip chỉ dùng làm bằng chứng hoàn chỉnh sau khi đóng. Kết quả trong `runs/<run_id>/live/`: FPS thực, p50/p95 suy luận ONNX, độ trễ nhận frame → bắt đầu xử lý, số khung nguồn bị bỏ, tình trạng log, sự kiện DB, trạng thái ảnh/video và Telegram. Mỗi log có manifest code/model/config; đổi mã nguồn thì cần giữ phiên bản tương ứng hoặc chạy phiên mới. Hàng đợi telemetry có giới hạn; mất log/ghi lỗi được ghi rõ, không tính là phiên hoàn chỉnh.

FPS nguồn là thông số decoder báo, FPS thu là tốc độ nhận thực, FPS AI là số quan sát được xử lý theo đồng hồ monotonic. Video giữ PTS gốc (hỗ trợ nhịp khung thay đổi khi decoder cung cấp PTS); nếu decoder thiếu PTS thì dùng chỉ số khung/FPS. Không cam kết máy xử lý mọi khung: khi quá tải, cơ chế latest-frame bỏ khung cũ để hạn chế trễ, và ghi số khung bị bỏ. Preview JPEG và clip bằng chứng 2 FPS là các cơ chế riêng, không phải FPS AI.

## 3. Ground truth và số liệu khoa học

**Chạy thật** và **có nhãn đối chiếu** là hai thuộc tính riêng. Video quay thật vẫn tạo sự kiện vận hành khi `data_kind: UNLABELLED`. Chưa có nhãn thì đo được hiệu năng/số cảnh báo nhưng precision, recall, F1 giữ `NOT MEASURED`.

Gán nhãn độc lập theo người/vùng thực tế, không lấy cảnh báo AI làm đáp án:

- `labels.csv`: `video,event_id,t_start_s,t_end_s,tang`; mỗi lượt xâm nhập có ID riêng, thời gian theo giây trong video. `video` phải trùng chính xác cột `videos.csv`.
- `negatives.csv`: `video,t_start_s,t_end_s,tang`; các khoảng được người gán nhãn xác nhận không xâm nhập, không chồng với sự kiện.
- Chia train/val/test theo **phiên quay**, không để cùng phiên hoặc nội dung video trùng sang hai split. Không chỉnh tham số dựa trên test. Chỉ sau khi kiểm tra/gỡ bất đồng toàn bộ file mới đặt `annotations_complete: true` cho từng hàng và `project.data_kind: EMPIRICAL`.

Nếu muốn dùng GUI gán nhãn OpenCV của thầy, cài môi trường riêng để không xung đột `opencv-python-headless` của server:

```powershell
.\scripts\setup-bench-label.ps1
Push-Location mai-bench
.\.label-venv\Scripts\python.exe -m mai_bench label -c config.yaml --video 'DUONG_DAN_TRUNG_COT_VIDEO' --annotator A
Pop-Location
```

GUI giữ các phím gốc: Space phát/dừng, a/d từng khung, s/e đầu/cuối xâm nhập, n đoạn âm tính, 1/2/3 tầng, q lưu/thoát. Lấy PTS từ decoder cho mốc gán nhãn. Có thể dùng hai người gán nhãn và `kappa`; khai báo các khoảng cả hai đã xem trong `data.review_coverage_csv`, kể cả đoạn không có sự kiện. File `labels_A.csv`, `labels_B.csv` là nhãn độc lập; hợp nhất đã thống nhất vào `labels.csv` trước đánh giá.

Để tính kết quả **chạy thật toàn file**, sau khi có nhãn đầy đủ đặt `live.complete_playback: true` rồi chạy lại `collect` với đúng khoảng phiên hoàn chỉnh. Collector kiểm tra một lượt phát, đầu/cuối file, timestamp tăng dần, log đã đóng không mất bản ghi, camera/module/ROI đúng snapshot. Kết quả ở `live/native_live_results.json`, cảnh báo gốc ở `alerts_live.csv`, trễ xác nhận theo thời gian video ở `latency.csv`. Không suy ra độ trễ camera vật lý hoặc thời gian người nhận đọc Telegram; schema hiện chưa lưu mốc gửi Telegram nên latency gửi giữ `NOT MEASURED`.

## 4. Replay và bảng để điền Word

Chạy offline cùng model, tracker và luật hiện tại để phân tích quy tắc:

```powershell
Push-Location mai-bench
..\.venv\Scripts\python.exe -m pytest tests -q
..\.venv\Scripts\python.exe -m mai_bench check -c config.yaml
..\.venv\Scripts\python.exe -m mai_bench replay -c config.yaml
..\.venv\Scripts\python.exe -m mai_bench rules -c config.yaml
..\.venv\Scripts\python.exe -m mai_bench report -c config.yaml
Pop-Location
```

`source_native_offline` phân tích mọi frame theo PTS để đánh giá quyết định, không dùng tốc độ replay làm FPS vận hành. `fixed_cadence_offline` chỉ dùng khi có `processingFps` dương khai báo. Muốn replay đúng các frame đã xử lý thật: xuất `cadence` (có thể giới hạn `--since/--until` bằng epoch), sau đó đặt `replay.mode: observed_cadence` và chọn **out_dir mới** trước replay. Tránh chạy replay đồng thời với phiên đang đo tải GPU.

Cache gắn hash code, model, video, ROI, snapshot và cadence; thay đầu vào sẽ bị từ chối sử dụng lại. Kiểm thử thiếu/skipped hoặc chỉ chạy một phần không tạo receipt PASS. Các mẫu SYNTHETIC chỉ dùng kiểm thử phần mềm.

| File trong `report/` | Dùng trong báo cáo |
|---|---|
| `table3_dataset.csv` | Nguồn video, phiên, split, FPS nguồn, độ phân giải, thời lượng, trạng thái nhãn |
| `table4_event_results.csv` | TP/FA/FN/DUP, precision/recall/F1, khoảng tin cậy, trễ theo video; baseline ONNX hiện tại và C0–C5 lịch sử |
| `table5_stratified.csv` | Theo tầng gán nhãn và khoảng âm tính |
| `table6_hypotheses.csv` | Phạm vi giả thuyết nghiên cứu gốc; không tự coi giả thuyết đã được chứng minh |
| `table7_operational.csv` | Live FPS, suy luận, bằng chứng, Telegram, kết quả native live nếu đã thu |
| `table8_scalability.csv` | Nhiều camera; giữ yêu cầu gốc 5 lần × 10 phút/mức tải, thiếu lần đo sẽ ghi rõ |
| `results.json`, `evidence-map.json` | Kết quả, nguồn số liệu và hash truy vết cho từng ô |
| `missing-evidence.md` | Các mục còn thiếu, không tự điền số giả |

Precision gốc của thầy loại DUP khỏi mẫu số; `precision_strict` tính cả cảnh báo trùng. Cần ghi rõ định nghĩa dùng trong Word. Figure 2 cần tập validation và `tune`; Figure 3 từ `snapshot` cần xem lại ảnh trước đưa vào báo cáo. Bộ công cụ xuất bảng, không tự sửa file Word.

## 5. Kiểm chứng tích hợp

### Thu một phiên video và xuất theo hướng dẫn 03d của thầy

Với các video file/ROI/module đang lưu trong ứng dụng, có thể chạy một phiên có giới hạn và toàn bộ chuỗi hậu xử lý:

```powershell
.\.venv\Scripts\python.exe scripts\collect_manual_bench.py
```

Script yêu cầu cổng 8100 trống và không có bot Telegram đang bật; xuất snapshot mới từ các camera file vận hành đang bật, sao lưu DB, chạy ứng dụng trên **DB vận hành hiện tại** trong thời lượng file dài nhất cộng khoảng đệm, rồi dừng server do chính nó tạo, thu log/sự kiện/bằng chứng, chạy replay đầy đủ → rules → report. Không đổi camera/ROI/ngưỡng, không tự tạo nhãn và không chỉnh file Word của thầy. Vì ghi sự kiện thật, mỗi lần chạy sẽ bổ sung lịch sử vận hành như khi chạy ứng dụng bình thường. `var/manual-bench-latest.txt` trỏ tới thư mục phiên mới trong `mai-bench/runs/manual-03d-*/`.

Phần `report/results.md` có chỉ dẫn theo các mục 5.2, 7.1, 7.5, 7.6, Bảng 6, Bảng 7 trong tài liệu hướng dẫn bản 0.1.0 ngày 25/11/2026. Các tên tương thích `table6.csv`, `table6_strata.csv`, `mcnemar.csv`, `table7.csv` sao chép nội dung CSV native tương ứng; nếu CSV native rỗng thì bản tương thích ghi rõ `NOT_MEASURED` và lý do. Chi tiết nằm tại `report/manual-contract.json`. `results_native.md`, `results.json` và `evidence-map.json` giữ đầu ra native. Tập chưa có nhãn sẽ không có metric độ chính xác, McNemar, `sweep_val.csv` hoặc `fig6_pr.png` giả. `table7.csv` chưa có kết luận khả năng mở rộng nếu chưa đủ 5 lần × 10 phút/mức tải. `report/operational-summary.json` ghi số cảnh báo lượt đầu/lượt lặp, tỷ lệ ảnh/clip tồn tại, cờ clip partial và trạng thái đồng hồ. `report/output-check.json` phân biệt kiểm tra thu dữ liệu với điều kiện dùng số liệu khoa học; lưu đủ file không đồng nghĩa đã đạt nghiệm thu. Dữ liệu tài nguyên pilot, cadence và bằng chứng vẫn được lưu riêng để tra cứu.

Đây là phiên thu dữ liệu thực trên video đã quay; không dùng tốc độ replay để công bố FPS vận hành hoặc dùng cảnh báo model làm ground truth. Khi thay đổi bộ video, nhãn hay protocol cần tạo phiên mới thay vì trộn đầu ra các lần đo.

`scripts/verify_bench.py` chạy launcher thật, ONNX CUDA, video đang có trong thư viện và DB riêng; không sao chép bot Telegram hay gửi tin ra ngoài. Kết quả trong `var/bench-verification-*/verification.json`. Đây là kiểm chứng ngắn đường xử lý, không phải kết luận độ chính xác hoặc tải dài ngày. Cần còn video và có một camera file đã cấu hình xâm nhập để chạy:

```powershell
.\.venv\Scripts\python.exe scripts\verify_bench.py
```
