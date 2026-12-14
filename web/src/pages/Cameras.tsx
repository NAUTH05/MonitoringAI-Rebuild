import { useState } from "react";
import { Link } from "react-router-dom";
import {
  Film,
  FlaskConical,
  Plus,
  Power,
  Settings2,
  Trash2,
} from "lucide-react";
import { useResource } from "../hooks";
import { api, sourceLabels, write } from "../api";
import { Badge, Empty, ErrorBox, Modal } from "../components";
import type { Camera } from "../types";

interface Asset {
  id: string;
  name: string;
  duration: number;
  width: number;
  height: number;
}

function VideoPicker({
  value,
  onChange,
}: {
  value: string;
  onChange: (id: string) => void;
}) {
  const { data, refresh } = useResource<Asset[]>("/video-files", []);
  const [path, setPath] = useState(""),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  async function add(file?: File) {
    setBusy(true);
    setError("");
    try {
      if (file && file.size > 2 * 1024 ** 3)
        throw new Error("File vượt 2 GB; hãy nhập đường dẫn trên server");
      const asset = file
        ? await api<Asset>(
            "/video-files/upload?name=" + encodeURIComponent(file.name),
            { method: "POST", body: file },
          )
        : await write<Asset>("/video-files/import", { path });
      await refresh();
      onChange(asset.id);
      setPath("");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="video-picker">
      <ErrorBox message={error} />
      <label>
        Video trong thư viện
        <select
          value={value}
          required
          onChange={(e) => onChange(e.target.value)}
        >
          <option value="">Chọn video…</option>
          {data.map((a) => (
            <option key={a.id} value={a.id}>
              {a.name} · {Math.round(a.duration)} giây · {a.width}×{a.height}
            </option>
          ))}
        </select>
      </label>
      <label>
        Đường dẫn trên máy chạy server
        <input
          value={path}
          onChange={(e) => setPath(e.target.value)}
          placeholder={"C:\\Videos\\cong-chinh.mp4"}
        />
      </label>
      <div className="toolbar-actions">
        <button
          type="button"
          disabled={busy || !path.trim()}
          onClick={() => void add()}
        >
          Thêm từ đường dẫn
        </button>
        <label className="button upload-button">
          Chọn file trên máy
          <input
            type="file"
            accept=".mp4,.avi,.mkv,.mov,.webm,.m4v"
            disabled={busy}
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) void add(f);
              e.target.value = "";
            }}
          />
        </label>
      </div>
      <p className="small">
        {busy
          ? "Đang nhập video, vui lòng chờ…"
          : "Đường dẫn được đọc trực tiếp trên server. Chọn file sẽ tải một bản lên server (tối đa 2 GB). MP4 H.264 được khuyến nghị."}
      </p>
      <div className="notice">
        Phát theo timestamp gốc của video và dùng model thật. Sự kiện mặc định
        được ghi vào dữ liệu vận hành như camera RTSP.
      </div>
    </div>
  );
}

export function CameraForm({
  camera,
  onSaved,
  onClose,
  demo = false,
  file = false,
}: {
  camera?: Camera;
  onSaved: () => void;
  onClose: () => void;
  demo?: boolean;
  file?: boolean;
}) {
  const kind = camera?.source_kind || (file ? "file" : demo ? "demo" : "rtsp");
  const [videoId, setVideoId] = useState(camera?.video_id || ""),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  return (
    <Modal
      title={
        camera
          ? "Thông tin camera"
          : kind === "file"
            ? "Thêm nguồn video file"
            : kind === "demo"
              ? "Thêm camera mô phỏng"
              : "Thêm camera RTSP"
      }
      onClose={onClose}
    >
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setError("");
          const f = new FormData(e.currentTarget);
          try {
            await write(
              "/cameras" + (camera ? "/" + camera.id : ""),
              {
                id: f.get("id"),
                name: f.get("name"),
                area: f.get("area"),
                source_kind: kind,
                main_url: f.get("main_url") || "",
                sub_url: f.get("sub_url") || "",
                video_id: videoId,
                file_loop: f.get("file_loop") === "on",
                fps: Number(f.get("fps")),
                priority: camera?.priority || 1,
                enabled: f.get("enabled") === "on",
                ...(camera ? { expected_version: camera.version } : {}),
              },
              camera ? "PUT" : "POST",
            );
            onSaved();
            onClose();
          } catch (e) {
            setError((e as Error).message);
          } finally {
            setBusy(false);
          }
        }}
      >
        <ErrorBox message={error} />
        {kind === "demo" && (
          <div className="notice">
            Nguồn tạo ảnh và track giả lập. Mọi sự kiện đều được đánh dấu thử.
          </div>
        )}
        <div className="form-grid">
          <label>
            Mã camera
            <input
              name="id"
              required
              readOnly={!!camera}
              defaultValue={
                camera?.id ||
                (kind !== "rtsp" ? kind + "-" + Date.now().toString(36) : "")
              }
              pattern="[a-z0-9](?:[a-z0-9_]|-){1,62}"
              placeholder="cong-chinh-01"
            />
          </label>
          <label>
            Tên hiển thị
            <input
              name="name"
              required
              maxLength={120}
              defaultValue={
                camera?.name || (kind === "demo" ? "Camera mô phỏng" : "")
              }
              placeholder="Camera cổng chính"
            />
          </label>
          <label>
            Khu vực
            <input
              name="area"
              defaultValue={camera?.area || ""}
              placeholder="Cổng / Kho / Sân nhà"
            />
          </label>
          <label>
            Giới hạn FPS AI (0 = theo nguồn)
            <input
              type="number"
              name="fps"
              min={0}
              step="any"
              defaultValue={camera?.fps ?? 0}
            />
          </label>
        </div>
        {kind === "rtsp" && (
          <>
            <label>
              RTSP chính
              <input
                type="password"
                name="main_url"
                autoComplete="new-password"
                required={!camera}
                placeholder={
                  camera ? "Để trống để giữ nguồn hiện tại" : "rtsp://…"
                }
              />
            </label>
            <label>
              RTSP phụ — ưu tiên phân tích/preview
              <input
                type="password"
                name="sub_url"
                autoComplete="new-password"
                placeholder="rtsp://… (không bắt buộc)"
              />
            </label>
            <p className="small">
              Nguồn được mã hóa tại máy chủ; không trả tài khoản camera về trình
              duyệt.
            </p>
          </>
        )}
        {kind === "file" && (
          <>
            <VideoPicker value={videoId} onChange={setVideoId} />
            <label className="check">
              <input
                type="checkbox"
                name="file_loop"
                defaultChecked={camera?.file_loop ?? false}
              />
              Lặp lại khi hết video
            </label>
          </>
        )}
        <label className="check">
          <input
            type="checkbox"
            name="enabled"
            defaultChecked={camera?.enabled ?? true}
          />
          Bật nguồn camera
        </label>
        <div className="form-actions">
          <button type="button" onClick={onClose}>
            Hủy
          </button>
          <button
            className="primary"
            disabled={busy || (kind === "file" && !videoId)}
          >
            {busy ? "Đang lưu…" : "Lưu camera"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

export function CameraActions({
  camera,
  onChanged,
  onDeleted,
}: {
  camera: Camera;
  onChanged: () => void;
  onDeleted?: () => void;
}) {
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  async function act(remove = false) {
    if (
      remove &&
      !window.confirm(
        'Xóa camera "' +
          camera.name +
          '" khỏi hệ thống? Cấu hình và kết nối sẽ bị xóa. Lịch sử và bằng chứng đã lưu vẫn được giữ.',
      )
    )
      return;
    setBusy(true);
    setError("");
    try {
      if (remove) {
        await api(
          "/cameras/" + camera.id + "?expected_version=" + camera.version,
          { method: "DELETE" },
        );
        onDeleted?.();
      } else
        await write(
          "/cameras/" + camera.id + "/enabled",
          { enabled: !camera.enabled, expected_version: camera.version },
          "PATCH",
        );
      onChanged();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div>
      <div className="toolbar-actions">
        <button disabled={busy} onClick={() => void act()}>
          <Power size={15} />
          {camera.enabled ? "Tắt camera" : "Bật camera"}
        </button>
        <button
          className="danger-button"
          disabled={busy}
          onClick={() => void act(true)}
        >
          <Trash2 size={15} />
          Xóa
        </button>
      </div>
      <ErrorBox message={error} />
    </div>
  );
}

export default function Cameras() {
  const { data, error, refresh } = useResource<Camera[]>("/cameras", [], 2500);
  const [form, setForm] = useState<"real" | "demo" | "file" | null>(null);
  return (
    <>
      <div className="page-heading">
        <div>
          <span className="eyebrow">QUẢN LÝ THIẾT BỊ</span>
          <h1>Camera & AI</h1>
          <p>Cấu hình nguồn, vùng và quy tắc riêng cho từng camera.</p>
        </div>
        <div className="toolbar-actions">
          <button onClick={() => setForm("demo")}>
            <FlaskConical size={17} />
            Nguồn mô phỏng
          </button>
          <button onClick={() => setForm("file")}>
            <Film size={17} />
            Video từ máy
          </button>
          <button className="primary" onClick={() => setForm("real")}>
            <Plus size={17} />
            Thêm camera
          </button>
        </div>
      </div>
      <ErrorBox message={error} />
      <section className="panel">
        <div className="section-title">
          <h2>
            Danh sách camera <Badge>{data.length}</Badge>
          </h2>
          <span>Tất cả camera, gồm cả nguồn đã tắt</span>
        </div>
        {data.length ? (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Camera / Khu vực</th>
                  <th>Loại nguồn</th>
                  <th>Trạng thái</th>
                  <th>Vùng / FPS</th>
                  <th>Thao tác</th>
                </tr>
              </thead>
              <tbody>
                {data.map((c) => (
                  <tr key={c.id}>
                    <td>
                      <Link className="strong-link" to={"/cameras/" + c.id}>
                        {c.name}
                      </Link>
                      <small>{c.area || c.id}</small>
                    </td>
                    <td>
                      <Badge tone={c.source_kind !== "rtsp" ? "warning" : ""}>
                        {c.source_kind === "demo"
                          ? "Mô phỏng"
                          : c.source_kind === "file"
                            ? "Video file"
                            : "RTSP"}
                      </Badge>
                    </td>
                    <td>
                      {sourceLabels[c.runtime.source] || c.runtime.source}
                      {c.runtime.gateway_error && (
                        <small className="danger-text">
                          {c.runtime.gateway_error}
                        </small>
                      )}
                    </td>
                    <td>
                      {c.zones.length} vùng ·{" "}
                      {c.fps ? c.fps + " FPS tối đa" : "FPS theo nguồn"}
                    </td>
                    <td>
                      <div className="camera-actions">
                        <Link className="button" to={"/cameras/" + c.id}>
                          <Settings2 size={15} />
                          Cấu hình
                        </Link>
                        <CameraActions camera={c} onChanged={refresh} />
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty
            title="Chưa có camera"
            description="Thêm camera RTSP, video có sẵn trên máy hoặc nguồn mô phỏng."
          />
        )}
      </section>
      {form && (
        <CameraForm
          demo={form === "demo"}
          file={form === "file"}
          onClose={() => setForm(null)}
          onSaved={refresh}
        />
      )}
    </>
  );
}
