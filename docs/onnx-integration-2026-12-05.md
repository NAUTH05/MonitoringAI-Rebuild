# Tích hợp detector ONNX — 05/12/2026

## Chức năng và luồng xử lý

Nguồn RTSP hoặc video file → giải mã CPU/lấy mẫu theo FPS camera → letterbox RGB/NCHW → ONNX Runtime → NMS riêng từng lớp → tracker tâm đối tượng → quan hệ người–xe → module/quy tắc/vùng → ảnh/clip → lịch sử và CSV.

Module **Phát hiện người và xe** có thể bật riêng từng camera, chọn tất cả/người/xe/người có thể trên xe và thời gian hiện diện tối thiểu. Đây là sự kiện quan sát; bản thân phát hiện đối tượng không kết luận vi phạm. Các module vùng cấm, dừng đỗ và ngược chiều dùng chung kết quả detector. Camera đã có được bổ sung module mới ở trạng thái tắt, giữ cấu hình cũ.

Không cần OCR để nhận diện người và xe. OCR chỉ được thử nạp khi bật module biển số; lỗi hoặc thiếu OCR không vô hiệu hóa detector. Không dùng ảnh có chữ hoặc chuỗi biển số để suy ra rằng đã phát hiện người/xe.

Overlay hiển thị hộp, nhãn và confidence. Sự kiện lưu nhãn, hộp chuẩn hóa, confidence, quan hệ, model SHA256, cấu hình SHA256, provider, kích thước/dtype đầu vào, ngưỡng, độ trễ, vị trí video và lượt phát. CSV bổ sung các trường này; dữ liệu mô phỏng có dấu simulated và không mang danh tính model thật.

## Model và ngân sách RTX 3050 Laptop 4 GB

Tái sử dụng hai ONNX FP16 từ `D:\WORK2\CLONE\scada-camera-ai\scada-camera-ai\models`; sao chép vào `models/` của dự án. Không sửa dự án tham khảo. Nguồn và SHA256 nằm trong `models/detector.json`.

| Model | Dung lượng byte | Ánh xạ lớp |
| --- | ---: | --- |
| person_model.fp16.onnx | 22.622.282 | 0=person |
| vehicle_model.fp16.onnx | 6.280.771 | 0=motorcycle, 1=car, 2=bus, 3=truck |

ONNX thiếu metadata tên lớp. Tên và thứ tự lớp được đối chiếu tĩnh với từ điển `names` của checkpoint PT cùng tên và `detector.yaml`, rồi kiểm tra số lớp đầu ra khi chạy. Không suy diễn lớp theo COCO. Không khẳng định kiến trúc YOLO phiên bản cụ thể chỉ từ tên file; adapter hỗ trợ hợp đồng raw detection tương ứng.

Profile dùng batch 1, chạy hai model lần lượt, chia sẻ session giữa các camera; hai luồng CPU cho mỗi session. Chỉ chạy model có lớp mà module đang hoạt động cần: ví dụ chỉ vùng cấm/người thì bỏ qua suy luận xe ở khung đó. Không nhân bản model theo camera hoặc chạy TrOCR.

CUDA dùng arena 384 MiB mỗi model, cấp phát `kSameAsRequested`, thuật toán cuDNN HEURISTIC và tắt workspace tối đa. Đây là hạn mức arena, **không phải hạn mức toàn bộ VRAM tiến trình**. Tham khảo [tài liệu CUDA Execution Provider](https://onnxruntime.ai/docs/execution-providers/CUDA-ExecutionProvider.html). Lỗi nạp CUDA được báo rõ, không tự đổi sang CPU. Một số toán tử phụ có thể chạy CPU trong graph.

ONNX tham khảo tái sử dụng tên chiều `unk` cho nhiều kích thước trung gian khác nhau, gây lỗi ORT “Shape mismatch attempting to re-use buffer” khi chạy trực tiếp. `scripts/prepare_onnx_models.py` xóa các ValueInfo trung gian không đáng tin cậy, cố định input/output batch 1–640 và kiểm tra ONNX. Các node/toán tử, thuộc tính và initializer/trọng số được giữ nguyên byte; không huấn luyện lại/quantize lại. Bản gốc được giữ tại `*.fp16.onnx`; runtime dùng `*.fp16.b1-640.onnx`. Manifest lưu cả hash trước/sau và cách chuẩn bị. Installer tự chạy bước này.

Kiểm tra graph xác nhận opset 18, IR 8, trọng số float16 nhưng **I/O float32**; tensor vào `[1,3,640,640]`, đầu ra `[1,5,8400]` cho người và `[1,8,8400]` cho xe. Tên FP16 không có nghĩa tensor vào cũng FP16. Bản Windows bổ sung đường dẫn các thư mục NVIDIA wheel/bin trong tiến trình để cuDNN tìm được thư viện con nạp trễ.

## Kết quả đã đo trên máy hiện tại

Ngày 05/12/2026, Windows/Python 3.12.10, ONNX Runtime GPU 1.23.2, RTX 3050 Laptop 4.096 MiB, driver 621.47, RAM 15,78 GiB. Dùng 10 ảnh local từ thư mục `var/test` của dự án tham khảo, 5 lượt warmup và 30 lượt suy luận luân phiên, cả hai detector ở batch 1–640. Đây là bộ ảnh kiểm tra chức năng chưa có nhãn độc lập, không xác nhận thuộc tập test tách biệt huấn luyện.

| Chỉ số | Kết quả |
| --- | ---: |
| Trung bình cả hai detector/khung | 24,57 ms |
| Trung vị | 24,16 ms |
| P95 | 27,06 ms |
| Nghịch đảo độ trễ trung bình | 40,71 FPS detector tuần tự |
| Model người, trung bình | 12,68 ms |
| Model xe, trung bình | 11,22 ms |
| Nạp và warmup kiểm tra ban đầu | 1.324,23 ms |
| RSS tiến trình sau chạy | 1.439,3 MiB |
| VRAM toàn GPU trước/sau | 1.568 / 1.806 MiB |
| VRAM toàn GPU cao nhất lấy mẫu | 1.806 / 4.096 MiB |

Không thấy lỗi hết VRAM trong lượt này. Chưa cần thay trọng số bằng model khác. Bắt đầu vận hành thử ở **2–5 FPS AI/camera, tối đa hai luồng giải mã**, rồi đo lại trên video/camera và các ứng dụng nền thực tế; chưa chứng nhận tải liên tục. Bộ model đủ ngân sách ở lượt kiểm tra này, nhưng VRAM tổng còn phụ thuộc ứng dụng khác và ảnh/clip/luồng giải mã.

Trace riêng ghi **856 lượt thực thi node CUDA cho mỗi model** qua warmup và ba lần chạy ảnh, không ghi node CPU có trường provider trong trace. Kiểm thử video local dùng suy luận thật tạo **12 sự kiện**, lấy ảnh và xuất CSV thành công, giữ nhãn thử và không tạo Telegram delivery. Không nạp hoặc thử nạp OCR. Đã kiểm tra chống lặp ngay sau khung kế tiếp; ảnh lặp không kiểm chứng tracking trên chuyển động thực.

Kiểm tra định tính `raw_1301-detections.jpg` thấy người, xe máy và ô tô được nhận diện, đồng thời **có nhầm cổng màu xanh thành truck ở confidence khoảng 0,45** và bỏ sót người xa/che khuất. Giữ nguyên kết quả này để đối chiếu; không chỉnh nhãn dự đoán hoặc chọn riêng ảnh đẹp nhằm công bố accuracy. Cần ground truth và hiệu chỉnh ngưỡng bằng tập validation.

Bộ kiểm thử phần mềm: **49 backend + 4 frontend**, Ruff và build TypeScript/Vite đạt. Có kiểm thử ánh xạ lớp tùy biến/FP16/letterbox/NMS riêng lớp, quan hệ rider, tách lỗi OCR, backfill module, dữ liệu sự kiện/CSV, metric matching và giữ trạng thái nguồn giữa các lần lấy mẫu. Các kiểm thử này không thay thế đánh giá AI.

Kiểm tra trình duyệt trên server QA dùng database tạm: video local hiển thị hộp/nhãn, đổi bộ lọc sang người có thể trên xe được worker xác nhận v3/3, trang Hệ thống hiển thị CUDA và đúng hash model. Báo cáo tách dữ liệu thử, có lượt ghi nhận theo lớp và tác vụ CSV chuyển sang “Sẵn sàng”. Trang Hệ thống không tràn ngang ở viewport 390 px. Ảnh kiểm chứng nằm tại `output/playwright/11-onnx-live.png`, `13-onnx-system-mobile.png` và `14-onnx-report-mobile.png`. Đã dừng server QA và demo sau kiểm tra. Chạy lại installer tự chuẩn bị ONNX cho cùng SHA256 cấu hình, không thay đổi trọng số đã kiểm chứng.

## Cài đặt và chạy lại

Máy hiện tại dùng môi trường `.venv`. Môi trường GPU được khóa trong `requirements-gpu.lock`; không cài cả bản CPU và GPU của ONNX Runtime trong cùng môi trường.

```powershell
.\scripts\setup.ps1 -Gpu
.\.venv\Scripts\python.exe scripts/install_reference_models.py --source 'D:\WORK2\CLONE\scada-camera-ai\scada-camera-ai\models'
```

CLI đọc `.env`:

```dotenv
CAMAI_DETECTOR_CONFIG=models/detector.json
CAMAI_PROVIDER=CUDAExecutionProvider
```

Không đặt `CAMAI_DETECTOR_MODEL` nếu dùng bundle; biến single-model cũ được ưu tiên khi có giá trị. NVIDIA DLL được preload từ các wheel CUDA/cuDNN trong môi trường Python theo [hướng dẫn ONNX Runtime](https://onnxruntime.ai/docs/execution-providers/CUDA-ExecutionProvider.html#preload-dlls).

Chạy `scripts/run.ps1`, mở camera video thật → vẽ vùng → bật **Phát hiện người và xe** → chọn đối tượng → lưu và đợi ACK. Trang **Hệ thống** hiển thị model/provider/hash sau lần nạp đầu tiên. Video file vẫn ở dữ liệu thử: bật **Xem dữ liệu thử** tại Sự kiện/Báo cáo. Chạy `scripts/stop.ps1` để dừng.

## Tái lập kiểm chứng hiệu năng và chức năng

```powershell
.\.venv\Scripts\python.exe scripts/inspect_models.py models/person_model.fp16.onnx models/vehicle_model.fp16.onnx
.\.venv\Scripts\python.exe scripts/benchmark_onnx.py --images 'D:\WORK2\CLONE\scada-camera-ai\scada-camera-ai\var\test' --warmup 5 --iterations 30
.\.venv\Scripts\python.exe scripts/profile_onnx.py --image 'D:\WORK2\CLONE\scada-camera-ai\scada-camera-ai\var\test\raw_1301.png'
.\.venv\Scripts\python.exe scripts/validate_detection_pipeline.py --image 'D:\WORK2\CLONE\scada-camera-ai\scada-camera-ai\var\test\raw_1301.png'
```

`output/onnx-benchmark/benchmark.json` lưu từng độ trễ, thông số máy, thư viện, hash ảnh/model và dự đoán. Ảnh `*-detections.jpg` phục vụ kiểm tra định tính. Đo batch 1 gồm preprocessing + session.run + NMS, loại warmup; không gồm decode/tracker/quy tắc/clip/UI. FPS nghịch đảo độ trễ chỉ là khả năng detector tuần tự, không đồng nghĩa FPS camera hoặc hệ thống nhiều camera. Bộ lấy mẫu `nvidia-smi` đo **toàn GPU gồm ứng dụng khác**, khoảng 0,5 giây/lần; không đại diện đỉnh VRAM chính xác của tiến trình.

`output/onnx-profile/providers.json` và trace ONNX Runtime chứng minh provider đã thực thi node, thu trong lần chạy riêng để không làm sai số đo độ trễ chính. `output/onnx-pipeline/pipeline.json` và `events.csv` kiểm chứng video → suy luận thật → sự kiện → ảnh → CSV, không nạp OCR/không gửi Telegram. Video kiểm chứng là ảnh thật lặp lại; không đo chất lượng tracking thời gian hoặc sự kiện giao thông thực.

## Đánh giá chất lượng cho báo cáo khoa học

Không dùng confidence, tỷ lệ sự kiện được xác nhận hoặc ảnh minh họa làm “độ chính xác AI”. Chưa có ground truth độc lập nên không công bố precision/recall/F1/mAP của model.

Tạo tập kiểm thử tách biệt dữ liệu huấn luyện/hiệu chỉnh, phân tầng theo trong/ngoài nhà, ngày/đêm, độ xa và che khuất. Gán nhãn mọi đối tượng thuộc năm lớp được hỗ trợ; kiểm tra chéo nhãn. Chọn và cố định ngưỡng bằng tập validation trước khi chạy tập test. Ghi ảnh âm tính thành danh sách objects rỗng, không bỏ khỏi tập test.

Định dạng ground truth JSON (box chuẩn hóa xyxy; ví dụ minh họa định dạng, không phải nhãn của ảnh thử):

```json
[
  {"image": "example.jpg", "objects": [{"label": "person", "box": [0.1, 0.1, 0.3, 0.8]}]},
  {"image": "negative.jpg", "objects": []}
]
```

```powershell
.\.venv\Scripts\python.exe scripts/evaluate_detection.py --predictions output/onnx-benchmark/benchmark.json --annotations path/to/ground-truth.json --output output/detection-metrics.json
```

Công cụ ghép theo lớp, IoU≥0,5, confidence giảm dần, mỗi ground truth chỉ ghép một dự đoán; báo TP/FP/FN, precision/recall/F1 theo lớp và micro ở ngưỡng đã dùng. Đây không phải COCO mAP; muốn mAP cần bộ đánh giá AP qua nhiều confidence/IoU và tập nhãn phù hợp. Lưu hash ground truth/predictions để truy vết.

`rider_candidate` là quan hệ hình học person–motorcycle/bicycle; bộ model hiện tại chỉ nhận motorcycle. Nhãn này có thể nhầm người đứng cạnh xe và bỏ sót người bị che khuất. Không phát hiện tư thế ngồi độc lập hoặc người bên trong ô tô. Báo cáo phải mô tả đây là phương pháp suy luận quan hệ; cần dữ liệu rider có nhãn hoặc model tư thế/rider được huấn luyện và kiểm chứng nếu muốn khẳng định phân loại người đang ngồi trên xe.

Số lượt quan sát theo track/vùng không phải số người duy nhất. Tracker tâm đối tượng có thể đổi ID khi che khuất/giao cắt; phát lại video tạo lượt mới. Các quy tắc dừng đỗ/ngược chiều cần kiểm chứng riêng bằng ground truth sự kiện và camera cố định. Chưa thực hiện thử tải dài ngày hoặc nghiệm thu nhiều camera.
