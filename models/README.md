# Model ONNX local

`detector.json` mô tả bộ phát hiện người/xe, ánh xạ lớp, ngưỡng và SHA256. Hai file ONNX được sao chép có chủ đích từ dự án tham khảo theo yêu cầu người dùng; không cần truy cập ổ D khi ứng dụng chạy. Trọng số bị loại khỏi Git.

```powershell
.\.venv\Scripts\python.exe scripts/install_reference_models.py --source 'D:\WORK2\CLONE\scada-camera-ai\scada-camera-ai\models'
```

Installer tạo thêm bản `*.fp16.b1-640.onnx` để sửa metadata chiều động không hợp lệ, giữ nguyên node và trọng số; manifest lưu hash gốc và bản chạy. Script giữ nguyên tệp nguồn, không ghi đè trọng số đích nếu SHA256 khác. Chỉ chọn `person_model.fp16.onnx` và `vehicle_model.fp16.onnx`; không sao chép model OCR, TensorRT, checkpoint PT hoặc dữ liệu vận hành.

| Model | ID lớp | Ngưỡng detector |
| --- | --- | --- |
| person_model.fp16.onnx | 0: person | 0.40 |
| vehicle_model.fp16.onnx | 0: motorcycle, 1: car, 2: bus, 3: truck | 0.35 |

Đây là bộ lớp tùy biến, **không dùng thứ tự COCO**. ONNX không chứa metadata `names`; ánh xạ đã đối chiếu với từ điển `names` trong checkpoint PT cùng tên bằng phân tích pickle tĩnh, không thực thi checkpoint. Adapter kiểm tra số lớp đầu ra và SHA256 khi nạp.

Không có lớp xe đạp, người ngồi trong ô tô hoặc tư thế ngồi độc lập trong bộ này. Quan hệ `rider_candidate` được suy ra từ vị trí hộp người–xe máy, có thể nhầm người đứng cạnh xe. Nó giữ nguyên nhãn person và ID tracking.

Đầu vào được xác minh khi nạp: một tensor RGB/NCHW, batch 1, FP16/FP32, letterbox/chia 255; output raw YOLO `[1,4+C,N]`. Không nhận model segmentation/pose hoặc output đã NMS. Muốn thay model: khai báo file, SHA256, nhãn đúng, số lớp và ngưỡng trong manifest rồi khởi động lại.

Xem [tích hợp và kiểm chứng](../docs/onnx-integration-2026-12-05.md) để biết cấu hình, số đo và giới hạn sử dụng trong báo cáo khoa học.
