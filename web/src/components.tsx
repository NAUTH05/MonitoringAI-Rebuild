import { useEffect, useRef, useState } from "react";
import { CameraOff, Expand, LoaderCircle, X } from "lucide-react";
import {
  api,
  moduleLabels,
  objectLabels,
  reviewLabels,
  time,
  write,
} from "./api";
import { useApp } from "./App";
import { useResource } from "./hooks";
import type { Camera, CameraEvent, System } from "./types";

export function Empty({
  title,
  description,
  children,
}: {
  title: string;
  description?: string;
  children?: React.ReactNode;
}) {
  return (
    <div className="empty">
      <CameraOff size={34} />
      <h3>{title}</h3>
      <p>{description}</p>
      {children}
    </div>
  );
}
export function ErrorBox({ message }: { message: string }) {
  return message ? (
    <div role="alert" className="error">
      {message}
    </div>
  ) : null;
}
export function Badge({
  children,
  tone = "",
}: {
  children: React.ReactNode;
  tone?: string;
}) {
  return <span className={"badge " + tone}>{children}</span>;
}
export function Modal({
  title,
  children,
  onClose,
  wide = false,
}: {
  title: string;
  children: React.ReactNode;
  onClose: () => void;
  wide?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current;
    el?.showModal();
    return () => el?.close();
  }, []);
  return (
    <dialog
      ref={ref}
      className={wide ? "modal wide" : "modal"}
      onCancel={onClose}
    >
      <header>
        <h2>{title}</h2>
        <button className="icon" aria-label="Đóng" onClick={onClose}>
          <X size={20} />
        </button>
      </header>
      {children}
    </dialog>
  );
}

export function Video({
  camera,
  system,
  showBoxes = true,
  onFocus,
}: {
  camera: Camera;
  system?: System | null;
  showBoxes?: boolean;
  onFocus?: () => void;
}) {
  const canvas = useRef<HTMLCanvasElement>(null),
    [error, setError] = useState(""),
    [last, setLast] = useState<number>();
  const metadata = useRef(system?.overlays[camera.id]);
  metadata.current = system?.overlays[camera.id];
  useEffect(() => {
    let stop = false,
      timer: number,
      url = "";
    const controller = new AbortController();
    if (!camera.enabled) {
      setLast(undefined);
      setError("Camera đã tắt");
      return () => controller.abort();
    }
    const load = async () => {
      try {
        const response = await fetch(
          "/api/cameras/" + camera.id + "/snapshot",
          { signal: controller.signal },
        );
        if (!response.ok) {
          const e = await response.json();
          throw new Error(e.detail || "Không tải được ảnh");
        }
        const timestamp = Number(response.headers.get("X-Frame-Timestamp"));
        const blob = await response.blob();
        if (stop) return;
        url = URL.createObjectURL(blob);
        const image = new Image();
        image.src = url;
        await image.decode();
        if (stop) return;
        const c = canvas.current;
        if (c) {
          c.width = image.width;
          c.height = image.height;
          const ctx = c.getContext("2d")!;
          ctx.drawImage(image, 0, 0);
          const m = metadata.current;
          if (
            showBoxes &&
            m &&
            Math.abs(timestamp - m.timestamp) < 2 &&
            Date.now() / 1000 - m.timestamp < 3
          ) {
            for (const track of m.tracks) {
              const [x1, y1, x2, y2] = track.box;
              ctx.strokeStyle = "#7cddcc";
              ctx.lineWidth = 2;
              ctx.strokeRect(
                x1 * c.width,
                y1 * c.height,
                (x2 - x1) * c.width,
                (y2 - y1) * c.height,
              );
              ctx.fillStyle = "#b7f3e6";
              ctx.font = "14px sans-serif";
              ctx.fillText(
                (objectLabels[track.label] || track.label) +
                  " " +
                  (track.confidence
                    ? Math.round(track.confidence * 100) + "%"
                    : "") +
                  (track.attributes?.relation === "rider_candidate"
                    ? " · Có thể trên xe"
                    : "") +
                  " " +
                  (track.plate || track.id.slice(-4)),
                x1 * c.width,
                Math.max(18, y1 * c.height - 7),
              );
            }
          }
        }
        setError("");
        setLast(timestamp);
      } catch (e) {
        if (!stop) setError((e as Error).message);
      } finally {
        if (url) {
          URL.revokeObjectURL(url);
          url = "";
        }
        if (!stop) timer = window.setTimeout(load, 750);
      }
    };
    void load();
    return () => {
      stop = true;
      controller.abort();
      clearTimeout(timer);
      if (url) URL.revokeObjectURL(url);
    };
  }, [camera.id, camera.version, camera.enabled, showBoxes]);
  return (
    <div className="video">
      <canvas ref={canvas} aria-label={"Video " + camera.name} />
      {(!last || error) && (
        <div className="video-cover">
          {error ? (
            <CameraOff size={28} />
          ) : (
            <LoaderCircle className="spin" size={28} />
          )}
          <span>{error || "Đang lấy khung hình…"}</span>
        </div>
      )}
      <div className="video-top">
        <span className={"live-dot " + (error ? "off" : "")} />
        {camera.name}
        {camera.source_kind === "demo" && (
          <Badge tone="warning">MÔ PHỎNG</Badge>
        )}
        {camera.source_kind === "file" && <Badge>VIDEO FILE</Badge>}
        {onFocus && (
          <button
            className="icon"
            aria-label={"Mở " + camera.name}
            onClick={onFocus}
          >
            <Expand size={16} />
          </button>
        )}
      </div>
      <div className="video-bottom">
        <span>
          {camera.source_kind === "file"
            ? "Video file · JPEG preview"
            : "Ảnh cập nhật · JPEG preview"}
        </span>
        <span>
          {last ? new Date(last * 1000).toLocaleTimeString("vi-VN") : "—"}
        </span>
      </div>
      {camera.source_kind === "file" && <PlaybackControls camera={camera} />}
    </div>
  );
}

function PlaybackControls({ camera }: { camera: Camera }) {
  const { user } = useApp();
  const { data, refresh } = useResource<Camera>(
    "/cameras/" + camera.id,
    camera,
    1000,
  );
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const playback = data.runtime.playback;
  async function act(action: string) {
    setBusy(true);
    setError("");
    try {
      await write("/cameras/" + camera.id + "/playback", { action });
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="playback-controls" onClick={(e) => e.stopPropagation()}>
      <span>
        {playback?.state === "paused"
          ? "Tạm dừng"
          : playback?.state === "ended"
            ? "Hết video"
            : "Video"}{" "}
        · {Math.floor(playback?.position || 0)} /{" "}
        {Math.ceil(playback?.duration || 0)}s {camera.file_loop ? "· Lặp" : ""}
      </span>
      {user?.role !== "viewer" && (
        <>
          <button
            disabled={!camera.enabled || busy || playback?.state === "ended"}
            onClick={() =>
              void act(playback?.state === "paused" ? "resume" : "pause")
            }
          >
            {playback?.state === "paused" ? "Phát tiếp" : "Tạm dừng"}
          </button>
          <button
            disabled={!camera.enabled || busy}
            onClick={() => void act("restart")}
          >
            Phát lại
          </button>
        </>
      )}
      {error && <span role="alert">{error}</span>}
    </div>
  );
}

export function EventDetail({
  id,
  onClose,
  onChanged,
  canReview,
}: {
  id: string;
  onClose: () => void;
  onChanged: () => void;
  canReview: boolean;
}) {
  const [event, setEvent] = useState<CameraEvent>(),
    [error, setError] = useState(""),
    [note, setNote] = useState(""),
    [plate, setPlate] = useState(""),
    [saving, setSaving] = useState(false);
  useEffect(() => {
    let active = true;
    api<CameraEvent>("/events/" + id)
      .then((e) => {
        if (active) {
          setEvent(e);
          setNote(e.note);
          setPlate(e.plate);
          void write("/events/" + id + "/read", {}).catch(() => {});
        }
      })
      .catch((e) => setError(e.message));
    return () => {
      active = false;
    };
  }, [id]);
  useEffect(() => {
    if (!event || !["pending", "encoding"].includes(event.clip_status)) return;
    let active = true;
    const timer = window.setInterval(() => {
      void api<CameraEvent>("/events/" + id)
        .then((e) => {
          if (active) setEvent(e);
        })
        .catch(() => {});
    }, 2000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [id, event?.clip_status]);
  async function save(patch: unknown) {
    setSaving(true);
    try {
      const e = await write<CameraEvent>("/events/" + id, patch, "PATCH");
      setEvent((current) => ({ ...e, clip: e.clip ?? current?.clip }));
      onChanged();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  }
  return (
    <Modal title="Chi tiết sự kiện" onClose={onClose} wide>
      <ErrorBox message={error} />
      {event ? (
        <div className="event-detail">
          <section>
            {event.is_test && (
              <div className="notice">
                Sự kiện thử — không nằm trong báo cáo thật
              </div>
            )}
            {event.image_url ? (
              <img
                className="evidence"
                src={event.image_url}
                alt="Ảnh bằng chứng gốc"
              />
            ) : (
              <Empty title="Không có ảnh bằng chứng" />
            )}
            {event.video_url ? (
              <>
                <video
                  className="evidence"
                  controls
                  preload="metadata"
                  src={event.video_url}
                />
                <p className="small">
                  Clip lấy mẫu 2 FPS, không âm thanh ·{" "}
                  {event.clip?.seconds || ""} giây
                  {event.clip?.partial
                    ? " · Thiếu một phần ngữ cảnh trước/sau hoặc có gián đoạn"
                    : ""}
                </p>
              </>
            ) : (
              <div className="notice muted">
                {["pending", "encoding"].includes(event.clip_status)
                  ? "Đang thu thập và tạo clip bằng chứng…"
                  : event.clip?.error ||
                    "Chưa có clip bằng chứng cho sự kiện này"}
              </div>
            )}
            <div className="metadata">
              {typeof event.details.label === "string" && (
                <span>
                  Đối tượng
                  <b>
                    {objectLabels[event.details.label] || event.details.label}
                  </b>
                </span>
              )}
              {typeof event.details.confidence === "number" && (
                <span>
                  Độ tin cậy detector
                  <b>{(event.details.confidence * 100).toFixed(1)}%</b>
                </span>
              )}
              {event.details.relation === "rider_candidate" && (
                <span>
                  Quan hệ suy luận<b>Có thể ngồi trên xe · Cần xác minh</b>
                </span>
              )}
              {event.details.observation_only === true && (
                <span>
                  Loại ghi nhận<b>Quan sát đối tượng, chưa kết luận vi phạm</b>
                </span>
              )}
              <span>
                Camera<b>{event.camera_name}</b>
              </span>
              <span>
                Thời điểm<b>{time(event.start)}</b>
              </span>
              <span>
                Module<b>{moduleLabels[event.module]}</b>
              </span>
              <span>
                Kết quả<b>{reviewLabels[event.review]}</b>
              </span>
              <span>
                Phiên bản quy tắc<b>v{event.config_version}</b>
              </span>
              <span>
                Vòng đời<b>{event.end ? "Đã kết thúc" : "Đang diễn ra"}</b>
              </span>
            </div>
          </section>
          <section>
            <label>
              Biển số
              <input
                value={plate}
                onChange={(e) => setPlate(e.target.value)}
                disabled={!canReview}
              />
            </label>
            {event.original_plate && (
              <p className="small">OCR gốc: {event.original_plate}</p>
            )}
            <label>
              Ghi chú
              <textarea
                rows={4}
                value={note}
                onChange={(e) => setNote(e.target.value)}
                disabled={!canReview}
              />
            </label>
            {canReview && (
              <>
                <button disabled={saving} onClick={() => save({ note, plate })}>
                  Lưu ghi chú / biển số
                </button>
                <div className="review-actions">
                  {[
                    ["confirmed", "Xác nhận đúng"],
                    ["false_positive", "Báo nhầm"],
                    ["insufficient", "Không đủ bằng chứng"],
                  ].map(([key, label]) => (
                    <button
                      className={key === "confirmed" ? "primary" : ""}
                      disabled={saving}
                      key={key}
                      onClick={() => save({ review: key, note, plate })}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              </>
            )}
            <details>
              <summary>Dữ liệu quyết định</summary>
              <pre>{JSON.stringify(event.details, null, 2)}</pre>
            </details>
          </section>
        </div>
      ) : (
        <div className="loading">Đang tải sự kiện…</div>
      )}
    </Modal>
  );
}
