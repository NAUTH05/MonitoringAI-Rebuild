import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  ArrowRight,
  Camera,
  ChevronLeft,
  ChevronRight,
  Grid2X2,
  Plus,
  Save,
  Search,
  ShieldCheck,
} from "lucide-react";
import { useApp } from "../App";
import { useResource } from "../hooks";
import { cameraPage } from "../pagination";
import { api, sourceLabels, time, write } from "../api";
import {
  Badge,
  Empty,
  ErrorBox,
  EventDetail,
  Modal,
  Video,
} from "../components";
import type { Camera as CameraType, CameraEvent } from "../types";

export default function Live() {
  const { user, system } = useApp();
  const { data: cameras, error } = useResource<CameraType[]>(
    "/cameras",
    [],
    4000,
  );
  const [sp, setSp] = useSearchParams(),
    [query, setQuery] = useState(""),
    [size, setSize] = useState(user.preferences.live?.page_size || 4),
    [order, setOrder] = useState<string[]>(user.preferences.live?.order || []),
    [boxes, setBoxes] = useState(true),
    [focus, setFocus] = useState<CameraType | null>(null),
    [recent, setRecent] = useState<CameraEvent[]>([]),
    [selected, setSelected] = useState(""),
    [message, setMessage] = useState(""),
    [drag, setDrag] = useState("");
  const { sorted, pages, page, shown } = useMemo(
    () => cameraPage(cameras, order, query, Number(sp.get("page")), size),
    [cameras, order, query, sp, size],
  );
  const focusedCamera = cameras.find((camera) => camera.id === focus?.id);
  useEffect(() => {
    if (!focus) return;
    let stop = false;
    setRecent([]);
    const load = () =>
      api<{ items: CameraEvent[] }>(
        "/events?camera_id=" +
          focus.id +
          "&is_test=" +
          (focus.source_kind === "demo") +
          "&size=10",
      )
        .then((r) => {
          if (!stop) setRecent(r.items);
        })
        .catch(() => {
          if (!stop) setRecent([]);
        });
    void load();
    const timer = setInterval(load, 3000);
    return () => {
      stop = true;
      clearInterval(timer);
    };
  }, [focus?.id]);
  function drop(target: string) {
    if (!drag || drag === target) return;
    const ids = sorted.map((c) => c.id),
      a = ids.indexOf(drag),
      b = ids.indexOf(target);
    [ids[a], ids[b]] = [ids[b], ids[a]];
    setOrder(ids);
    setDrag("");
  }
  return (
    <>
      <div className="page-heading">
        <div>
          <span className="eyebrow">KHÔNG GIAN VẬN HÀNH</span>
          <h1>
            Giám sát trực tiếp
            <span className="title-dot" />
          </h1>
          <p>Toàn cảnh khu vực, theo dõi từng camera khi cần.</p>
        </div>
        {user.role === "admin" && (
          <Link className="button primary" to="/cameras">
            <Plus size={17} />
            Thêm camera
          </Link>
        )}
      </div>
      <ErrorBox message={error} />
      {system?.gateway?.enabled &&
        !system.gateway.ready &&
        shown.some((c) => c.enabled && c.source_kind === "rtsp") && (
          <div className="notice">
            {system.gateway.error} Đang dùng JPEG dự phòng.
          </div>
        )}
      {system &&
        shown.filter(
          (c) =>
            c.enabled &&
            c.source_kind !== "demo" &&
            (c.source_kind !== "rtsp" ||
              !system.gateway?.ready ||
              Object.values(c.runtime.modules).some(
                (m) => m.state === "applied",
              )),
        ).length > system.capture_limit && (
          <div className="notice">
            Bố cục vượt ngân sách {system.capture_limit} nguồn giải mã đồng
            thời. Một số camera sẽ chờ; giảm số nguồn đang bật để xem ổn định.
          </div>
        )}
      <div className="stats">
        <div>
          <span>
            <Camera size={17} /> Camera được cấp
          </span>
          <strong>{cameras.length.toString().padStart(2, "0")}</strong>
          <small>Tất cả đều có thể truy cập</small>
        </div>
        <div>
          <span>
            <span className="health-indicator ok" />
            Nguồn đang có ảnh
          </span>
          <strong>
            {Object.values(system?.cameras || {})
              .filter((c) => c.source === "online")
              .length.toString()
              .padStart(2, "0")}
          </strong>
          <small>Không bao gồm nguồn mô phỏng</small>
        </div>
        <div>
          <span>
            <ShieldCheck size={17} />
            AI engine
          </span>
          <strong className="text-status">
            {system?.model.detector_loaded ? "Sẵn sàng" : "Chưa nạp model"}
          </strong>
          <small>
            {system?.model.detector_loaded
              ? system.model.provider
              : "Cần model để phân tích camera thật"}
          </small>
        </div>
        <div>
          <span>
            <Grid2X2 size={17} />
            Đang hiển thị
          </span>
          <strong>
            {shown.length.toString().padStart(2, "0")}
            <em> / {sorted.length}</em>
          </strong>
          <small>
            Trang {page} / {pages}
          </small>
        </div>
      </div>
      {!system?.model.detector_loaded && (
        <div className="notice">
          <ShieldCheck size={17} />
          <span>
            <b>Chế độ nền tảng.</b> Camera thật có thể xem preview. AI cần model
            ONNX; nguồn mô phỏng chỉ tạo sự kiện thử.
          </span>
          <Link to="/system">
            Xem trạng thái
            <ArrowRight size={14} />
          </Link>
        </div>
      )}
      <section className="panel monitor">
        <div className="panel-toolbar">
          <div className="search">
            <Search size={16} />
            <input
              aria-label="Tìm camera"
              placeholder="Tìm camera, khu vực…"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setSp({ page: "1" });
              }}
            />
          </div>
          <div className="toolbar-actions">
            <label className="check">
              <input
                type="checkbox"
                checked={boxes}
                onChange={(e) => setBoxes(e.target.checked)}
              />{" "}
              Khung AI
            </label>
            <select
              aria-label="Số ô mỗi trang"
              value={size}
              onChange={(e) => {
                setSize(+e.target.value);
                setSp({ page: "1" });
              }}
            >
              {[1, 4, 9, 16].map((n) => (
                <option key={n} value={n}>
                  {n} ô / trang
                </option>
              ))}
            </select>
            <button
              title="Lưu bố cục"
              onClick={async () => {
                try {
                  await write(
                    "/auth/preferences",
                    { order: sorted.map((c) => c.id), page_size: size },
                    "PUT",
                  );
                  setMessage("Đã lưu bố cục theo tài khoản");
                } catch (e) {
                  setMessage((e as Error).message);
                }
              }}
            >
              <Save size={16} />
              <span>Lưu bố cục</span>
            </button>
          </div>
        </div>
        {message && (
          <p className="inline-message" role="status">
            {message}
          </p>
        )}
        {shown.length ? (
          <div className={"camera-grid cells-" + size}>
            {shown.map((c) => (
              <article
                className="camera-tile"
                key={c.id}
                draggable
                onDragStart={() => setDrag(c.id)}
                onDragOver={(e) => e.preventDefault()}
                onDrop={() => drop(c.id)}
                onDoubleClick={() => setFocus(c)}
              >
                <Video
                  camera={c}
                  system={system}
                  showBoxes={boxes}
                  onFocus={() => setFocus(c)}
                />
                <div className="camera-tile-footer">
                  <span>{c.area || "Chưa gán khu vực"}</span>
                  <Badge tone={c.source_kind === "demo" ? "warning" : ""}>
                    {sourceLabels[
                      system?.cameras[c.id]?.source || c.runtime.source
                    ] || "Đang kiểm tra"}
                  </Badge>
                </div>
              </article>
            ))}
          </div>
        ) : (
          <Empty
            title={
              query ? "Không tìm thấy camera" : "Bắt đầu với camera đầu tiên"
            }
            description={
              query
                ? "Thử tìm theo tên hoặc khu vực khác."
                : "Thêm camera RTSP của bạn, hoặc một nguồn mô phỏng để thử workflow."
            }
          >
            {user.role === "admin" && (
              <Link className="button primary" to="/cameras">
                Quản lý camera
                <ArrowRight size={16} />
              </Link>
            )}
          </Empty>
        )}
        <div className="pagination">
          <span>
            {sorted.length
              ? "Hiển thị " +
                ((page - 1) * size + 1) +
                "–" +
                Math.min(page * size, sorted.length) +
                " / " +
                sorted.length +
                " camera"
              : "Chưa có camera"}{" "}
            · Kéo ô để đổi thứ tự
          </span>
          <div>
            <button
              aria-label="Trang trước"
              disabled={page <= 1}
              onClick={() => setSp({ page: String(page - 1) })}
            >
              <ChevronLeft size={16} />
            </button>
            <span>
              {page} / {pages}
            </span>
            <button
              aria-label="Trang sau"
              disabled={page >= pages}
              onClick={() => setSp({ page: String(page + 1) })}
            >
              <ChevronRight size={16} />
            </button>
          </div>
        </div>
      </section>
      {focusedCamera && (
        <Modal title={focusedCamera.name} onClose={() => setFocus(null)} wide>
          <div className="focus-layout">
            <Video camera={focusedCamera} system={system} />
            <section>
              <h3>Sự kiện của camera</h3>
              {recent.length ? (
                recent.map((e) => (
                  <button
                    className="recent-event"
                    key={e.id}
                    onClick={() => setSelected(e.id)}
                  >
                    <b>{e.plate || e.event_type}</b>
                    <small>{time(e.start)}</small>
                    {e.is_test && <Badge tone="warning">Thử nghiệm</Badge>}
                  </button>
                ))
              ) : (
                <p className="muted">
                  Chưa có sự kiện. Bật module và cấu hình vùng để bắt đầu.
                </p>
              )}
              <Link
                className="button"
                to={
                  "/events?camera_id=" +
                  focusedCamera.id +
                  "&is_test=" +
                  (focusedCamera.source_kind === "demo")
                }
              >
                Mở lịch sử
                <ArrowRight size={15} />
              </Link>
            </section>
          </div>
        </Modal>
      )}
      {selected && (
        <EventDetail
          id={selected}
          onClose={() => setSelected("")}
          onChanged={() => {}}
          canReview={user.role !== "viewer"}
        />
      )}
    </>
  );
}
