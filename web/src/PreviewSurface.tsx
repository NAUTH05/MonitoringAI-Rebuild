import { useEffect, useRef, useState } from "react";
import type { Camera } from "./types";
import { drawOverlay, subscribePreview, type PreviewStats } from "./preview";

export function PreviewSurface({
  camera,
  showBoxes,
  focus = false,
}: {
  camera: Camera;
  showBoxes: boolean;
  focus?: boolean;
}) {
  const root = useRef<HTMLDivElement>(null),
    canvas = useRef<HTMLCanvasElement>(null),
    overlay = useRef<HTMLCanvasElement>(null);
  const [error, setError] = useState("Đang mở video…");
  const [stats, setStats] = useState<PreviewStats>();
  const boxes = useRef(showBoxes);
  const zones = useRef(camera.zones);
  boxes.current = showBoxes;
  zones.current = camera.zones;
  const debug = new URLSearchParams(location.search).get("fpsDebug") === "1";
  useEffect(() => {
    let off: (() => void) | undefined,
      visible = true,
      lastStats = 0;
    const update = () => {
      const active = camera.enabled && visible && !document.hidden;
      if (!active) {
        off?.();
        off = undefined;
        setError(camera.enabled ? "Tạm ngừng preview khi ẩn" : "Camera đã tắt");
        return;
      }
      if (off) return;
      off = subscribePreview(
        camera.id,
        camera.version,
        (image, frame, measured, message) => {
          setError(message);
          const c = canvas.current!,
            o = overlay.current!;
          if (image && frame) {
            const size =
              image instanceof HTMLVideoElement
                ? [image.videoWidth, image.videoHeight]
                : [(image as ImageBitmap).width, (image as ImageBitmap).height];
            if (c.width !== size[0] || c.height !== size[1]) {
              c.width = o.width = size[0];
              c.height = o.height = size[1];
            }
            c.getContext("2d")!.drawImage(image, 0, 0, c.width, c.height);
          }
          if (frame && !frame.error)
            drawOverlay(o, frame, frame.position, boxes.current, zones.current);
          else {
            o.getContext("2d")!.clearRect(0, 0, o.width, o.height);
            c.getContext("2d")!.clearRect(0, 0, c.width, c.height);
          }
          if (performance.now() - lastStats > 500) {
            lastStats = performance.now();
            setStats(measured);
            if (root.current) {
              root.current.dataset.transport = measured.transport;
              root.current.dataset.renderFps = measured.render_fps.toFixed(2);
              root.current.dataset.frameAgeMs =
                measured.frame_age_ms?.toFixed(1) ?? "unmeasured";
              root.current.dataset.timelineErrorMs =
                measured.timeline_error_ms.toFixed(1);
            }
          }
        },
        focus,
      );
    };
    const observer = new IntersectionObserver((entries) => {
      visible = entries[0].isIntersecting;
      update();
    });
    observer.observe(root.current!);
    document.addEventListener("visibilitychange", update);
    update();
    return () => {
      off?.();
      observer.disconnect();
      document.removeEventListener("visibilitychange", update);
    };
  }, [camera.id, camera.version, camera.enabled, focus]);
  return (
    <div ref={root} className="preview-surface">
      <canvas ref={canvas} aria-label={"Video " + camera.name} />
      <canvas ref={overlay} className="video-overlay" aria-hidden="true" />
      {error && (
        <div className="video-cover">
          <span>{error}</span>
        </div>
      )}
      {!error && stats?.fallback && (
        <span className="fallback-note">JPEG dự phòng</span>
      )}
      {debug && stats && (
        <output className="fps-debug">
          {stats.transport} · Nguồn {stats.source?.toFixed(1) ?? "—"} · đọc{" "}
          {stats.capture?.toFixed(1) ?? "—"} · AI{" "}
          {camera.runtime.cadence?.ai_fps?.toFixed(1) ?? "—"} · Render{" "}
          {stats.render_fps.toFixed(1)} FPS ·{" "}
          {stats.transport === "native"
            ? `lệch timeline ${stats.timeline_error_ms.toFixed(0)} ms`
            : stats.frame_age_ms == null
              ? "tuổi khung —"
              : `${stats.transport === "webrtc" ? "nhận → vẽ" : "tuổi khung"} ${stats.frame_age_ms.toFixed(0)} ms`}{" "}
          · drop {stats.dropped_frames}
        </output>
      )}
    </div>
  );
}
