# Live View FPS — kết quả thực nghiệm ngày 10/12/2026

Đã sửa và đo được video H.264 720p25 từ **1,32 FPS lên khoảng 25 FPS** trong Chromium trên máy Windows này. AI person/intrusion vẫn xử lý **4,923 FPS** với giới hạn cấu hình 5 FPS. Video HEVC 1440p25 hiện có đạt **23,81 FPS** qua đường JPEG dự phòng. Chưa có RTSP thật để xác nhận FPS/độ trễ ngoài mạng.

Nhánh làm việc: `codex/live-video-fps`. Commit nền: `d2fe4f574d7c435f7600e936013b73c154edc629` (0.2.0, nhánh remote có sẵn `origin/codex/bootstrap`).

**Nguyên nhân đã xác nhận**

- Ở commit nền, `web/src/components.tsx:111` lấy `/snapshot`, giải mã ảnh rồi `setTimeout(load, 750)` tại dòng 178. Chu kỳ thực tế khoảng 760 ms, giới hạn hiển thị xấp xỉ 1,3 FPS dù nguồn vẫn thu gần 25 FPS.
- `ai_monitoring/api/cameras.py:312` ở commit nền lấy khóa runtime để chụp/encode JPEG. `Runtime.tick()` tại `runtime.py:107` giữ cùng khóa xuyên qua nạp model, inference, clip prebuffer và ảnh sự kiện. Đây là đường tranh chấp có thể gây đứng hình; p95 chờ khóa ở tải đo này chỉ khoảng 0,7–1,3 ms, nên không gán toàn bộ vấn đề cho khóa.
- `VideoHub.get()` tại `video.py:156` ở commit nền join bộ giải mã đến 5 giây trong khóa hub. Camera khác có thể phải chờ thao tác dừng này.
- Cadence AI cũ giữ mẫu qua thời gian tắt module; chỉ số có thể còn hiện khi AI đã tắt hoặc bị sai sau quãng nghỉ. Benchmark mới đếm completion inference thực tế, không lấy FPS cấu hình làm kết quả.
- Ngân sách mặc định là **2 nguồn phía server**, không phải khả năng chạy 4/9/16 camera đồng thời. Nguồn file vốn đã được pace theo PTS; việc tăng AI FPS không giải quyết vòng lặp 750 ms của UI.

**Kiến trúc được triển khai**

```mermaid
flowchart LR
  R[RTSP] --> H[VideoHub: một Source cho mỗi camera]
  F[Video file] --> H
  H --> S[Sampler AI theo FPS cấu hình]
  S --> I[ONNX tuần tự]
  I --> E[Tracking / rules / events / evidence]
  H --> J[Latest frame + cache JPEG có giới hạn]
  J --> W[WebSocket có credit]
  F --> N[HTTP Range có xác thực: H.264 MP4 nguyên bản]
  W --> B[Player dùng chung trong tab]
  N --> B
  I --> O[Metadata timestamp / source / generation]
  O --> B
  B --> C[Canvas video + canvas overlay]
```

MP4 H.264 dùng bộ giải mã native của trình duyệt, giữ dữ liệu nén gốc qua HTTP Range, không encode lại từng khung. Có một browser player cho mỗi camera/version trong tab; grid và focus cùng nhận hình từ player đó. Server vẫn có một nguồn OpenCV riêng để lấy mẫu AI và cung cấp timeline điều khiển.

RTSP, HEVC và lỗi giải mã native chuyển sang **JPEG nhị phân qua WebSocket**, không dùng vòng HTTP snapshot 30 lần/giây. Đây là fallback tạm thời: OpenCV hiện chỉ cung cấp ảnh đã giải mã, chưa có đường packet H.264 để passthrough. Tích hợp WebRTC/MSE cho RTSP cần bổ sung demux, codec negotiation, vòng đời và kiểm thử trên camera thật. HLS cần thêm pipeline phân đoạn/buffer và chưa có số đo độ trễ chấp nhận được ở đây. Native file và fallback hiện tại cho phép cải thiện đã kiểm chứng mà không đổi nguồn, model hoặc hạ tầng camera.

Fallback chỉ giữ latest frame và một JPEG cache cho mỗi profile 640/1280 px; nhiều client dùng cùng cache. Client cấp credit sau decode/render, tối đa một ảnh đang xử lý, giới hạn gửi 30 FPS, bỏ qua frame cũ thay vì xếp hàng. Tối đa 64 kết nối preview. RTSP URL, password và đường dẫn file không đưa ra URL trình duyệt. Native media cần cookie và quyền camera ở mỗi request; WS kiểm tra lại session/quyền/enable/version mỗi 0,5 giây. Dữ liệu đã tải về browser không thể thu hồi ngược; player xóa buffer khi WS báo thay đổi quyền/nguồn.

**Thay đổi chính theo file**

| File | Thay đổi |
|---|---|
| `ai_monitoring/api/preview.py` | Hint transport, media Range có xác thực, WS credit, kiểm tra quyền và vòng đời |
| `ai_monitoring/preview.py` | Cache JPEG bounded, FPS delivery rolling 5 giây, số đo client |
| `ai_monitoring/video.py` | Giữ PTS/sequence, thêm source ID; chặn publish sau pause; join ngoài hub lock; thu hồi nguồn idle |
| `ai_monitoring/runtime.py` | Worker vẫn tuần tự; inference/OCR/JPEG ngoài global lock; revalidate sau khi nhả khóa; bỏ kết quả đã disable/restart/đổi cấu hình; cadence 5 giây; identity/event marker overlay |
| `ai_monitoring/api/cameras.py` | Snapshot/probe độc lập khóa AI; chờ dừng nguồn ngoài global lock; giữ điều khiển playback |
| `ai_monitoring/api/system.py`, `app.py` | Diagnostics nguồn/thu/AI/preview riêng; đăng ký transport; HTML `no-cache` |
| `web/src/preview.ts`, `PreviewSurface.tsx` | Pool player, native decode/fallback, lớp overlay riêng, TTL, dừng khi ẩn/unmount, profile grid/focus |
| `components.tsx`, `pages/Live.tsx` | Bỏ polling ảnh; cảnh báo capacity; focus dùng camera/version hiện tại |
| `pages/System.tsx`, `types.ts`, `styles.css` | Hiển thị FPS riêng, drop, tuổi khung hoặc độ lệch timeline |
| `tests/test_preview.py`, `web/src/preview.test.ts` | Hồi quy khóa, lifecycle, auth, cache, stale result/overlay |
| `scripts/live_fps_server.py`, `live_fps_measure.js` | Harness benchmark riêng cổng loopback; không thêm endpoint QA vào app thật |

Overlay giữ nhãn, confidence, ID, plate và rider candidate; vẽ ROI đã cấu hình thủ công và marker của sự kiện đang mở. Chỉ dùng detection cùng source ID/generation, chênh timeline từ −80 đến 800 ms, và không quá 1,2 giây theo đồng hồ. Không nội suy hay tạo quan sát AI giả. Tọa độ ROI trong DB không bị sửa.

**Điều kiện và cách đo**

- Máy: Intel i5-11400H, 6 core/12 thread; RTX 3050 Laptop, VRAM 4096 MiB; Windows; Chromium headless `158.0.8127.108`.
- Video đối chứng: H.264, 1280×720, 25/1 FPS, 35 giây, 875 frame, tạo từ video thực hiện có. FFprobe lưu ở [reference-metadata.json](performance/live-fps-2026-12-10/reference-metadata.json). File gốc HEVC: 2560×1440, khoảng 25 FPS, 301,992 giây; [metadata](performance/live-fps-2026-12-10/imported-metadata.json).
- Backend trước chạy từ bản `git archive` của commit nền với frontend build riêng. Backend sau chạy mã hiện tại. Cùng file, model bundle, CUDA provider, AI target 5 FPS, vòng lặp và ROI được sao chép từ ROI thủ công vào **DB QA riêng**. DB thật chỉ đọc trong bước chuẩn bị QA.
- Mỗi cửa sổ chính khoảng 20,5 giây sau warm-up. FPS browser là số lần canvas nhận frame video mới / thời gian đo; native callback loại mediaTime lặp, fallback loại sequence lặp. Grid + focus được đếm riêng, không cộng thành FPS giả.
- CPU tổng máy lấy bằng psutil; CPU process chuẩn psutil có 100% tương đương một logical CPU. GPU/VRAM lấy `nvidia-smi` mỗi giây, là **toàn GPU gồm ứng dụng khác**, không phải VRAM riêng model. RSS là process Python, không gồm browser. Đây là phép đo ngắn trên máy đang dùng, không phải thử tải dài hạn hoặc thí nghiệm kiểm soát toàn bộ tiến trình nền. Không suy ra rằng CPU giảm ở mọi tải.
- A/B/C/F có model đã cư trú sau warm-up. E mặc định được đo lại sau restart backend nên RSS trước/sau khác trạng thái model; không diễn giải chênh RSS E như tiết kiệm do transport. E4 là phép thử bổ sung với ngân sách 4 chỉ trong harness, cả 4 ô cùng nhìn thấy ở viewport 1440×1200.

**FPS và tài nguyên thực đo**

Các cặp tài nguyên trong bảng là **trước → sau**. Dấu `—` là không đo/không áp dụng.

| Scenario | Browser FPS trước | Browser FPS sau | CPU máy % | GPU % trung bình | RSS Python MiB | Độ trễ |
|---|---:|---:|---:|---:|---:|---|
| A: một H.264, AI tắt | 1,317 | 24,981 | 6,77 → 14,25 | 0,05 → 1,35 | 1458,5 → 1480,7 | HTTP cũ p95 9,7 ms; native E2E — |
| B: person ONNX | 1,317 | 25,004 | 7,55 → 19,37 | 6,85 → 7,15 | 1465,7 → 1477,0 | Inference p95 17,70 → 16,92 ms |
| C: intrusion ONNX | 1,316 | 24,963 | 11,55 → 13,08 | 3,75 → 5,00 | 1475,4 → 1479,0 | Inference p95 17,15 → 18,22 ms |
| E: 4 ô, limit 2 | 1,316 mỗi 2 ô được cấp nguồn | 25,024 mỗi 2 ô được cấp nguồn | 16,47 → 10,86 | 0,05 → 2,45 | 1532,9 → 256,3* | 2 ô còn lại báo capacity |
| E4: 4 ô, QA limit 4, AI tắt | 1,317 mỗi ô | 24,990–25,039 mỗi ô | 9,43 → 23,73 | 0,30 → 5,45 | 387,3 → 404,1 | Native E2E — |
| F: grid + focus một camera | 1,318 mỗi view | 24,968 mỗi view | 12,43 → 10,85 | 0,65 → 5,90 | 1468,0 → 1479,6 | Lệch timeline mẫu cuối 96,5 ms |
| H.264 buộc lỗi native → fallback | — | 24,107 | — → 11,62 | — → 1,05 | — → 1281,1 | Tuổi frame mẫu cuối 62,5 ms |
| File HEVC 1440p thực tế | — | 23,811 | — → 15,09 | — → 1,10 | — → 1453,2 | Tuổi frame mẫu cuối 59,8 ms |
| D: RTSP thật | NOT MEASURED | NOT MEASURED | — | — | — | Thiếu nguồn RTSP |
| G: tab ẩn vật lý | NOT MEASURED | NOT MEASURED | — | — | — | Headless không đổi visibility khi chuyển tab |

`*` E có trạng thái model khác nhau như ghi ở điều kiện đo. Ngân sách production vẫn là 2, không tự tăng lên 4.

| Scenario | FPS nguồn | Capture trước → sau | AI target | AI completion trước → sau | VRAM peak trước → sau MiB |
|---|---:|---:|---:|---:|---:|
| A | 25 | ~25 → 25,05 | 5, module tắt | 0 → 0 | 1303 → 1288 |
| B | 25 | ~25 → 24,97 | 5 | 4,923 → 4,923 | 1306 → 1309 |
| C | 25 | ~25 → 24,97 | 5 | 4,923 → 4,923 | 1315 → 1329 |
| E, limit 2 | 25 | ~25 → 24,97–25,05, 2 nguồn | module tắt | 0 → 0 | 1329 → 1147 |
| E4, limit 4 | 25 | 24,97–25,05 → 24,97–25,05 | module tắt | 0 → 0 | 1283 → 1291 |
| F | 25 | ~25 → 25,05, một source | module tắt | 0 → 0 | 1377 → 1389 |
| JPEG fallback H.264 | 25 | — → 24,97 | module tắt | — → 0 | — → 1497 |
| JPEG fallback HEVC | ~25 | — → 24,97 | module tắt | — → 0 | — → 1484 |

Capture là rolling window quan sát ở cuối lần đo, không phải giá trị cấu hình. AI completion đo bằng timestamp từng lần detector hoàn tất. FPS AI cũ trên `/system` có thể stale nên không dùng nó để tính bảng này.

Native dùng HTTP video có buffer của browser; server không biết số frame delivery từ byte Range. System hiển thị delivery **—**, không coi metadata 10 Hz là delivery FPS. `getVideoPlaybackQuality` báo 0 dropped video frames trong các mẫu native cuối A/B/C/E4/F. Native chưa đo tuổi frame decode hoặc glass-to-glass E2E; **độ lệch timeline không phải E2E latency**. Mẫu DOM cuối A/B/C lần lượt 8,3 / 14,7 / 22,4 ms. Chưa có phân bố p50/p95 cho sai lệch này.

Fallback H.264: delivery rolling cuối 24,36 FPS, browser render rolling cuối 24,31 FPS, decode cuối 1,6 ms; đã bỏ qua 14 frame từ lúc kết nối thay vì tích lũy hàng đợi. HEVC: delivery cuối 23,75 FPS, decode cuối 1,9 ms, bỏ qua 30 frame. Đây là số tích lũy trên kết nối, không phải số drop riêng của đúng cửa sổ 20 giây. Giá trị dropped video frames của native và skipped delivery của JPEG có ý nghĩa khác nhau.

| Chi phí đo được | Trước | Sau |
|---|---|---|
| HTTP snapshot A p50 / p95 | 8,1 / 9,7 ms | Không dùng trong Live |
| HTTP snapshot B p50 / p95 | 8,3 / 10,1 ms | Không dùng trong Live |
| JPEG A p50 / p95 | 2,44 / 2,61 ms | Native không encode JPEG preview |
| JPEG B p50 / p95, gồm evidence | 1,17 / 2,48 ms | 1,11 / 1,50 ms, evidence |
| JPEG fallback p50 / p95 | — | 1,09 / 1,48 ms ở profile grid |
| Decode ảnh snapshot A p50 | 2,8 ms | Native không dùng decode ảnh JS; native decode latency chưa đo |
| Inference B p50 / p95 | 14,27 / 17,70 ms | 14,71 / 16,92 ms |
| Inference C p50 / p95 | 14,22 / 17,15 ms | 14,40 / 18,22 ms |
| Chờ global lock A / B / C p95 | 0,70 / 1,18 / 1,28 ms | Main preview không lấy khóa này; N/A |

Inference là `detector.last_ms` của pipeline detector hiện có, gồm xử lý liên quan, không phải thời gian CUDA kernel thuần. Tuổi ảnh snapshot cũ tại lúc HTTP hoàn tất p50 A/B/C là 24,1 / 26,0 / 29,5 ms; ảnh sau đó bị giữ thêm khoảng 750 ms trên UI. Không dùng tuổi response này để mô tả độ mượt hoặc độ trễ trung bình người xem.

**Kiểm thử và giới hạn**

- `python -m pytest -q`: **69 passed**, một warning deprecation Starlette/httpx sẵn có.
- `ruff check ai_monitoring tests scripts`: pass. `ruff format --check ai_monitoring tests scripts`: **64 files already formatted**.
- `npm.cmd test`: **2 files, 6 tests passed**. `npm.cmd run build`: pass.
- `python -m pytest -q mai-bench/tests`: **14 passed**. Không sửa `ai_monitoring/benchmark.py`, `mai-bench/` hoặc model. Mốc `pre_rule_processing_ms` vẫn nằm trước rules và phản ánh công việc thực, gồm revalidation; không trộn thời gian UI/render vào inference.
- Test source có pause/resume/restart/loop/EOF, PTS, release thread; test mới xác nhận 2 WS dùng chung source, cache chỉ encode một lần/frame/profile, cleanup, Range, fallback, unauthorized/scope/origin/session hết hạn, disable và loại kết quả inference/JPEG đã stale.
- Test giữ runtime lock 3 giây vẫn phục vụ snapshot/WS dưới 2 giây. Test detector/JPEG cố tình chậm vẫn disable camera dưới 1 giây và không tạo sự kiện cũ.
- Browser thật xác nhận pause không đổi currentTime, resume tiến **2,0034 giây trong 2 giây**, restart về 0,34 giây. Grid + focus có **một source server, một browser decoder, một WS**. Đã thử lỗi media native để xác nhận tự chuyển fallback.
- Page Visibility mô phỏng: decoder/client **1/1 → 0/0 → 1/1** khi ẩn/hiện. Chuyển tab headless vật lý vẫn báo visible, nên G vật lý ghi NOT MEASURED. Không gán kết quả mô phỏng cho thử nghiệm tiết kiệm CPU khi tab ẩn thực tế.
- Chưa kiểm chứng camera RTSP mạng thật, WebRTC/H.264 passthrough RTSP, 9/16 nguồn, 30 FPS input, tải dài ngày, nhiều máy viewer, trình duyệt ngoài Chromium, RTSP glass-to-glass latency hay độ chính xác vị trí box trên ground truth. JPEG fallback có thêm CPU/network; không cam kết mọi camera/codec đạt 25–30 FPS.

**Chạy ứng dụng và tái lập phép đo**

Đã chạy chính script của repository và xác nhận health tại `http://127.0.0.1:8100`. Trang HTML có `Cache-Control: no-cache`; response byte-for-byte khớp `web/dist/index.html`, browser tải bundle mới. Không cần build lại mỗi lần restart nếu source frontend chưa đổi.

```powershell
# Từ thư mục repository
cd web
npm.cmd run build
cd ..
.\scripts\run.ps1
# Dừng riêng app này khi cần:
.\scripts\stop.ps1
```

Mở `http://127.0.0.1:8100/live?fpsDebug=1` để bật dòng render FPS/drop/tuổi khung hoặc độ lệch timeline. Đăng nhập bằng tài khoản hiện có. Chỉ số riêng từng camera nằm ở Hệ thống và `/api/system`.

Harness không khởi động từ `run.ps1` và không thêm endpoint `/qa/metrics` vào production:

```powershell
.\.venv\Scripts\python.exe scripts/live_fps_server.py --data-dir output/live-fps/qa
# Trong môi trường phiên này, camera QA và các script scenario đã được lưu:
.\.venv\Scripts\python.exe output/live-fps/scenario.py B
node output/live-fps/cli.cjs goto http://127.0.0.1:8112/live?fpsDebug=1
node output/live-fps/cli.cjs run-code '@output/live-fps/ready.js'
node output/live-fps/cli.cjs run-code '@scripts/live_fps_measure.js'
```

`scenario.py` hỗ trợ A/B/C/E; `focus.js` mở focus cho F. Đăng nhập QA trong browser trước bằng `login.js` nếu session chưa có. Fixture QA chứa tài khoản thử riêng; không dùng tài khoản/DB QA làm production. Tái lập trên máy khác cần import cùng video qua API bình thường, tạo camera QA và chọn ROI thủ công trước khi bật module. Để chạy mã trước dùng `--source-root output/live-fps/baseline`; thư mục này là bản `git archive` của SHA ở đầu báo cáo, có frontend build riêng. Dùng `--capture-limit 4` chỉ cho E4. Không đổi ngân sách production theo kết quả QA.

**Log và dữ liệu được giữ lại**

Số liệu tóm tắt có thể review cùng mã nguồn: [measurements.json](performance/live-fps-2026-12-10/measurements.json). Git bỏ qua các tệp log cục bộ trong `output/live-fps/`.

- `baseline-{A,B,C,E,E4,F}.log`, `final-{A,B,C,E,E4,F}.log`: dữ liệu canvas draw, CPU/GPU, inference, capture và system trong mỗi lần đo.
- `final-fallback.log`, `final-HEVC.log`, `browser-controls.log`, `hidden-lifecycle.log`, `visibility-capability.log`.
- `pytest.log`, `web-tests.log`, `build.log`, `ruff-check.log`, `ruff-format.log`, `mai-bench-tests.log`.
- `deployment.json`, `production-before.json`, `production-after.json`, `preservation-before-deploy.json`, metadata FFprobe, `live-four-streams.png`.
- `before-*.log` / `after-*.log` là lần thăm dò ban đầu 10 giây; **không dùng** thay cho các cửa sổ `baseline-*` / `final-*` trong bảng. Tài khoản QA, video sinh thêm và database QA chỉ nằm trong `output/`.

Không xóa camera, ROI, DB, model, video, sự kiện, clip hoặc thiết lập Telegram. Hash toàn bộ row camera/module/video asset trước và sau lần khởi động thật đầu tiên khớp; hash file video/model khớp. Có 2 camera, 10 cấu hình module và 2 video asset. Worker thật tiếp tục hoạt động nên số sự kiện/clip có thể tăng và trạng thái event đang mở có thể đổi theo lifecycle bình thường; ở mẫu kiểm tra đầu tăng 6777 → 6791 sự kiện và 6694 → 6708 bản ghi clip. Một delivery Telegram có sẵn giữ nguyên. MAI-BENCH và các artifact nghiên cứu hiện có được giữ nguyên.
