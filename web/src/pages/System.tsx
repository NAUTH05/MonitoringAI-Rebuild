import { Activity, Cpu, HardDrive, ShieldCheck } from "lucide-react";
import { useApp } from "../App";
import { sourceLabels, time } from "../api";
import { Badge } from "../components";

export default function SystemPage() {
  const { system } = useApp();
  if (!system) return <p>Đang lấy trạng thái…</p>;
  return (
    <>
      <div className="page-heading">
        <div>
          <span className="eyebrow">SỨC KHỎE & KHẢ NĂNG THỰC TẾ</span>
          <h1>Hệ thống local</h1>
          <p>Trạng thái nguồn video, AI và lưu trữ được theo dõi độc lập.</p>
        </div>
        <Badge tone={system.worker_online ? "success" : "danger"}>
          {system.worker_online ? "Worker online" : "Worker chưa hoạt động"}
        </Badge>
      </div>
      {system.benchmark?.enabled && (
        <div className="notice">
          MAI-BENCH đang ghi số liệu từ các luồng AI đang chạy.
        </div>
      )}
      {system.benchmark?.error && (
        <div className="notice danger-text">
          MAI-BENCH ngừng ghi: {system.benchmark.error}
        </div>
      )}
      <div className="stats">
        <div>
          <span>
            <Cpu size={16} />
            CPU
          </span>
          <strong>{system.cpu_percent}%</strong>
          <small>Tải hiện tại của thiết bị</small>
        </div>
        <div>
          <span>RAM</span>
          <strong>{system.memory_percent}%</strong>
          <small>Bộ nhớ đang sử dụng</small>
        </div>
        <div>
          <span>
            <HardDrive size={16} />
            Đĩa còn trống
          </span>
          <strong>
            {system.disk_free_gb}
            <em> GB</em>
          </strong>
          <small>Ổ chứa dữ liệu local</small>
        </div>
        <div>
          <span>
            <Activity size={16} />
            Ngân sách giải mã
          </span>
          <strong>
            {system.capture_limit}
            <em> luồng</em>
          </strong>
          <small>Giới hạn đồng thời, không phải số camera</small>
        </div>
      </div>
      <div className="report-grid">
        <section className="panel">
          <div className="section-title">
            <h2>Khả năng AI</h2>
            <ShieldCheck size={18} />
          </div>
          <div className="report-notes">
            <p>
              <b>Detector:</b>{" "}
              {system.model.detector_loaded
                ? "Đã nạp"
                : system.model.detector_configured
                  ? "Đã khai báo, chưa nạp thành công"
                  : "Chưa cấu hình"}
            </p>
            <p>
              <b>OCR:</b>{" "}
              {system.model.ocr_loaded
                ? "Đã nạp"
                : "Không nạp; nhận diện người/xe không cần OCR"}
            </p>
            <p>
              <b>Provider yêu cầu:</b> {system.model.provider}
            </p>
            <p>
              <b>GPU NVIDIA · VRAM</b>{" "}
              {system.gpu
                ? system.gpu.percent +
                  "% · " +
                  system.gpu.vram_mib +
                  " / " +
                  system.gpu.total_mib +
                  " MiB"
                : "Chưa có số đo"}
            </p>
            {system.model.error && (
              <div className="notice">{system.model.error}</div>
            )}
            {system.model.details?.models?.map((model) => (
              <p key={model.sha256}>
                <b>{model.file}</b>: {model.provider} · {model.input.join("×")}{" "}
                · {model.dtype}
                <small>SHA256: {model.sha256}</small>
              </p>
            ))}
            {system.model.detector_loaded && (
              <p>
                <b>Độ trễ lần suy luận gần nhất:</b>{" "}
                {system.model.last_inference_ms} ms
              </p>
            )}
            <p className="small">
              Người và xe do model ONNX nhận diện. Nhãn “có thể trên xe” được
              suy luận từ vị trí người–xe, chưa phải model phân loại tư thế. Độ
              tin cậy detector không phải độ chính xác trên bộ kiểm thử.
            </p>
          </div>
        </section>
        <section className="panel">
          <div className="section-title">
            <h2>Truyền hình ảnh RTSP</h2>
          </div>
          <div className="report-notes">
            <p>
              <b>go2rtc {system.gateway?.version}</b> ·{" "}
              {!system.gateway?.enabled
                ? "Đã tắt, dùng JPEG qua WebSocket"
                : system.gateway.ready
                  ? "Đang chạy"
                  : "Chưa sẵn sàng, dùng JPEG dự phòng"}
            </p>
            {system.gateway?.enabled && (
              <>
                <p>
                  API / RTSP / WebRTC · {system.gateway.ports.join(" / ")} ·{" "}
                  {system.gateway.restarts} lần khởi động lại
                </p>
                {system.gateway.error && (
                  <div className="notice danger-text">
                    {system.gateway.error}
                  </div>
                )}
                {!system.gateway.error && system.gateway.last_failure && (
                  <p>Lỗi gần nhất · {system.gateway.last_failure}</p>
                )}
              </>
            )}
            <p>
              WebRTC dành cho máy local. MSE phát qua kết nối của ứng dụng. Khi
              chỉ xem qua go2rtc, bộ giải mã Python có thể nghỉ và FPS thu sẽ để
              trống.
            </p>
            <p>
              Metadata dùng SQLite local mặc định; PostgreSQL có thể cấu hình
              qua biến môi trường. Không coi cấu hình phát triển là triển khai
              production.
            </p>
          </div>
        </section>
      </div>
      <section className="panel">
        <div className="section-title">
          <h2>Trạng thái từng camera</h2>
        </div>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Camera</th>
                <th>Nguồn</th>
                <th>Khung gần nhất</th>
                <th>Module áp dụng</th>
                <th>Chẩn đoán</th>
                <th>FPS nguồn / thu / AI</th>
                <th>Stream / render FPS · drop · tuổi khung</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(system.cameras).map(([id, c]) => (
                <tr key={id}>
                  <td>{id}</td>
                  <td>{sourceLabels[c.source] || c.source}</td>
                  <td>{c.last_frame_at ? time(c.last_frame_at) : "Chưa có"}</td>
                  <td>
                    {Object.entries(c.modules).map(([name, m]) => (
                      <div key={name}>
                        {name}: {m.state} · v{m.applied_version}/
                        {m.saved_version}
                        {m.error && (
                          <small className="danger-text">{m.error}</small>
                        )}
                      </div>
                    ))}
                  </td>
                  <td>{c.error || "—"}</td>
                  <td>
                    {[
                      c.video?.source_fps,
                      c.video?.capture_fps,
                      c.cadence?.ai_fps,
                    ]
                      .map((v) => (v == null ? "—" : v.toFixed(2)))
                      .join(" / ")}
                    {c.cadence?.inference_p95_ms != null && (
                      <small>
                        AI p50 / p95 · {c.cadence.inference_p50_ms} /{" "}
                        {c.cadence.inference_p95_ms} ms
                      </small>
                    )}
                    <small>
                      {c.cadence?.skipped_frames ?? 0} khung chưa xử lý ·{" "}
                      {c.cadence?.fps_mode === "source"
                        ? "Theo nguồn"
                        : "Có giới hạn"}
                    </small>
                  </td>
                  <td>
                    {c.video?.clients.map((client, i) => (
                      <div key={i}>
                        {client.transport !== "jpeg-ws"
                          ? client.transport
                          : `Delivery: ${client.delivery_fps.toFixed(1)}`}{" "}
                        · render: {client.render_fps?.toFixed(1) ?? "—"}
                        <small>
                          {client.transport === "webrtc"
                            ? "Khung bỏ qua khi vẽ"
                            : client.transport !== "jpeg-ws"
                              ? "Drop trình duyệt"
                              : "Khung nguồn bỏ qua"}{" "}
                          · {client.dropped_frames ?? "—"} ·{" "}
                          {client.transport === "native"
                            ? `lệch timeline: ${client.timeline_error_ms?.toFixed(0) ?? "—"}`
                            : `${client.transport === "webrtc" ? "nhận → vẽ" : "tuổi khung"} ${client.frame_age_ms?.toFixed(0) ?? "—"}`}{" "}
                          ms
                        </small>
                      </div>
                    ))}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
