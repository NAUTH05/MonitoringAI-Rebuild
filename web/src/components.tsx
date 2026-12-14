import { useEffect, useRef, useState } from "react";
import { CameraOff, Expand, X } from "lucide-react";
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
import { PreviewSurface } from "./PreviewSurface";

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
  showBoxes = true,
  onFocus,
}: {
  camera: Camera;
  system?: System | null;
  showBoxes?: boolean;
  onFocus?: () => void;
}) {
  return (
    <div className="video">
      <PreviewSurface camera={camera} showBoxes={showBoxes} focus={!onFocus} />
      <div className="video-top">
        <span className={"live-dot " + (!camera.enabled ? "off" : "")} />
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
  async function act(action: string, position?: number) {
    setBusy(true);
    setError("");
    try {
      await write("/cameras/" + camera.id + "/playback", { action, position });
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
          {!!playback?.duration && (
            <form
              className="seek-video"
              onSubmit={(e) => {
                e.preventDefault();
                void act(
                  "seek",
                  Number(new FormData(e.currentTarget).get("seconds")),
                );
              }}
            >
              <input
                aria-label="Tua đến giây"
                name="seconds"
                type="number"
                placeholder="Giây"
                required
                min="0"
                max={Math.max(0, Math.ceil(playback.duration) - 1)}
                disabled={busy || !camera.enabled}
              />
              <button disabled={busy || !camera.enabled}>Tua</button>
            </form>
          )}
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
                  Clip {Number(event.details.clip_fps ?? 2)} FPS, không âm thanh
                  · {event.clip?.seconds || ""} giây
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
