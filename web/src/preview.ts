import { GatewayPlayer, supportedCodecs, type Transport } from "./gateway";
import { api, objectLabels } from "./api";
import type { System, Zone } from "./types";

export type Overlay = System["overlays"][string];
export interface PreviewFrame {
  camera_id?: string;
  sent_at?: number;
  timestamp: number;
  sequence: number;
  generation: number;
  source_id: string;
  position: number | null;
  overlay?: Overlay;
  error?: string;
  encode_ms?: number;
  capture?: { source_fps?: number; capture_fps?: number };
  playback?: {
    state: string;
    position: number;
    duration: number;
    generation: number;
    source_id: string;
  };
}
export interface PreviewStats {
  transport: string;
  fallback: boolean;
  source?: number;
  capture?: number;
  render_fps: number;
  frame_age_ms: number | null;
  decode_ms: number | null;
  dropped_frames: number;
  timeline_error_ms: number;
}
export function skipped(previous: PreviewFrame | null, frame: PreviewFrame) {
  if (
    !previous ||
    previous.source_id !== frame.source_id ||
    previous.generation !== frame.generation
  )
    return 0;
  return Math.max(0, frame.sequence - previous.sequence - 1);
}
type Listener = (
  image: CanvasImageSource | null,
  frame: PreviewFrame | null,
  stats: PreviewStats,
  error: string,
) => void;

export function validOverlay(
  frame: PreviewFrame,
  position: number | null,
  now = Date.now() / 1000,
) {
  const m = frame.overlay;
  if (
    !m ||
    (frame.camera_id != null && frame.camera_id !== m.camera_id) ||
    m.source_id !== frame.source_id ||
    m.generation !== frame.generation
  )
    return false;
  const age =
    position != null && m.position != null
      ? position - m.position
      : frame.timestamp - m.timestamp;
  return age >= -0.08 && age <= 0.8 && now - m.timestamp <= 1.2;
}

export function drawOverlay(
  canvas: HTMLCanvasElement,
  frame: PreviewFrame,
  position: number | null,
  show: boolean,
  zones: Zone[] = [],
) {
  const ctx = canvas.getContext("2d")!;
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  if (!show) return;
  ctx.lineWidth = 2;
  ctx.font = "14px sans-serif";
  for (const zone of zones) {
    if (!zone.points.length) continue;
    ctx.beginPath();
    zone.points.forEach(([x, y], i) => {
      if (i) ctx.lineTo(x * canvas.width, y * canvas.height);
      else ctx.moveTo(x * canvas.width, y * canvas.height);
    });
    if (zone.kind !== "line") ctx.closePath();
    ctx.strokeStyle = "#f5c56b";
    ctx.stroke();
    ctx.fillStyle = "#f5c56b";
    ctx.fillText(
      zone.name,
      zone.points[0][0] * canvas.width,
      Math.max(18, zone.points[0][1] * canvas.height - 7),
    );
  }
  if (!validOverlay(frame, position)) return;
  for (const track of frame.overlay!.tracks) {
    const [x1, y1, x2, y2] = track.box;
    ctx.strokeStyle = "#7cddcc";
    ctx.lineWidth = 2;
    ctx.strokeRect(
      x1 * canvas.width,
      y1 * canvas.height,
      (x2 - x1) * canvas.width,
      (y2 - y1) * canvas.height,
    );
    ctx.fillStyle = "#b7f3e6";
    ctx.font = "14px sans-serif";
    ctx.fillText(
      (objectLabels[track.label] || track.label) +
        " " +
        Math.round((track.confidence || 0) * 100) +
        "% " +
        (track.plate || track.id.slice(-4)) +
        (track.attributes?.relation === "rider_candidate"
          ? " · Có thể trên xe"
          : ""),
      x1 * canvas.width,
      Math.max(18, y1 * canvas.height - 7),
    );
    if (frame.overlay!.events?.some((event) => event.track_id === track.id)) {
      ctx.fillStyle = "#ff8b84";
      ctx.fillText(
        "● Sự kiện",
        x1 * canvas.width,
        Math.min(canvas.height - 5, y2 * canvas.height + 18),
      );
    }
  }
}

// One connection and one browser decoder per camera, even in grid + focus.
const players = new Map<string, SharedPreview>();
export function subscribePreview(
  id: string,
  version: number,
  listener: Listener,
  focus: boolean,
) {
  const key = id + ":" + version;
  let player = players.get(key);
  if (!player) {
    player = new SharedPreview(id);
    players.set(key, player);
  }
  player.listeners.set(listener, focus);
  if (focus && !player.focus) {
    player.setFocus(true);
  }
  return () => {
    player!.listeners.delete(listener);
    if (!player!.listeners.size) {
      player!.close();
      players.delete(key);
    } else {
      const focused = [...player!.listeners.values()].some(Boolean);
      player!.setFocus(focused);
    }
  };
}

class SharedPreview {
  listeners = new Map<Listener, boolean>();
  socket?: WebSocket;
  focus = false;
  private video = document.createElement("video");
  private stopped = false;
  private native = false;
  private live?: GatewayPlayer;
  private age: number | null = null;
  private reconnect = 1000;
  private retryGateway = 0;
  private frame: PreviewFrame | null = null;
  private generation = "";
  private arrivals: number[] = [];
  private lastMediaTime = -1;
  private lastReceipt = 0;
  private decodeMs = 0;
  private lastPaint = 0;
  private painted: PreviewFrame | null = null;
  private dropped = 0;
  private message = "Đang mở video…";
  private usingFallback = false;
  private timelineError = 0;
  private timer = 0;
  private callback = 0;
  private controller = new AbortController();
  private watchdog = 0;
  setFocus(focus: boolean) {
    if (focus === this.focus) return;
    this.focus = focus;
    if (!this.native) this.socket?.close(1000, "quality");
  }
  constructor(private id: string) {
    this.video.muted = true;
    this.video.playsInline = true;
    // A single browser-native decoder feeds all subscribed canvases.
    this.video.style.cssText =
      "position:fixed;left:-10000px;width:2px;height:2px;pointer-events:none";
    this.video.setAttribute("aria-hidden", "true");
    document.body.appendChild(this.video);
    this.video.onerror = () => this.fallback();
    this.watchdog = window.setInterval(() => {
      if (!this.frame) return;
      const now = performance.now();
      if (this.live) {
        if (now - this.lastPaint > 800) {
          this.frame = { ...this.frame, overlay: undefined };
          this.notify(null, this.message);
        }
        return;
      }
      const state = this.frame.playback?.state;
      if (now - this.lastReceipt > 2000) {
        this.video.pause();
        if (this.socket?.readyState === WebSocket.OPEN) this.socket.close();
        this.notify(null, "Mất kết nối nguồn video");
      } else if (
        state !== "paused" &&
        state !== "ended" &&
        now - this.lastPaint > 2500 &&
        !this.frame.error
      ) {
        if (this.native) this.fallback();
        else this.notify(null, "Chưa nhận được khung video mới");
      } else this.notify(null, this.message);
    }, 250);
    void this.start();
  }
  private stats(): PreviewStats {
    const now = performance.now();
    this.arrivals = this.arrivals.filter((t) => now - t <= 5000);
    return {
      transport: this.live?.mode ?? (this.native ? "native" : "jpeg-ws"),
      source: this.frame?.capture?.source_fps,
      capture: this.frame?.capture?.capture_fps,
      fallback: this.usingFallback,
      render_fps:
        this.arrivals.length > 1 &&
        now - this.arrivals[this.arrivals.length - 1] < 1000
          ? ((this.arrivals.length - 1) * 1000) /
            (this.arrivals[this.arrivals.length - 1] - this.arrivals[0])
          : 0,
      frame_age_ms: this.live
        ? this.age
        : this.native || !this.painted
          ? null
          : Math.max(0, Date.now() - this.painted.timestamp * 1000),
      decode_ms: this.native || this.live ? null : this.decodeMs,
      dropped_frames:
        this.live?.mode === "webrtc"
          ? this.live.dropped
          : this.native || this.live
            ? this.video.getVideoPlaybackQuality().droppedVideoFrames
            : this.dropped,
      timeline_error_ms: this.timelineError,
    };
  }
  private notify(image: CanvasImageSource | null, error: string) {
    if (image) this.lastPaint = performance.now();
    this.message = error;
    const stats = this.stats();
    const frame = this.frame && {
      ...this.frame,
      position: this.native ? this.lastMediaTime : this.frame.position,
    };
    this.listeners.forEach((_, fn) => fn(image, frame, stats, error));
  }
  private async start() {
    try {
      const hint = await api<{
        transport: string;
        media_url: string;
        file_fallback: boolean;
        gateway_pending?: boolean;
        webrtc?: boolean;
      }>("/cameras/" + this.id + "/preview", {
        signal: this.controller.signal,
      });
      if (this.stopped) return;
      if (
        hint.transport === "go2rtc" &&
        typeof this.video.requestVideoFrameCallback === "function"
      ) {
        const modes: Transport[] = [];
        if (hint.webrtc && typeof RTCPeerConnection !== "undefined")
          modes.push("webrtc");
        if (supportedCodecs().length) modes.push("mse");
        this.openGateway(modes, modes.length > 0);
        return;
      }
      this.native =
        hint.transport === "native" &&
        typeof this.video.requestVideoFrameCallback === "function";
      this.usingFallback =
        !!hint.gateway_pending ||
        hint.transport === "go2rtc" ||
        hint.file_fallback ||
        (hint.transport === "native" && !this.native);
      if (this.native) {
        this.video.cancelVideoFrameCallback(this.callback);
        this.generation = "";
        this.lastMediaTime = -1;
        this.video.src = hint.media_url;
        const tick: VideoFrameRequestCallback = (_, m) => {
          if (this.stopped || !this.native) return;
          if (
            this.frame &&
            !this.frame.error &&
            this.socket?.readyState === WebSocket.OPEN &&
            m.mediaTime !== this.lastMediaTime
          ) {
            this.lastMediaTime = m.mediaTime;
            this.arrivals.push(performance.now());
            this.notify(this.video, "");
          }
          this.callback = this.video.requestVideoFrameCallback(tick);
        };
        this.callback = this.video.requestVideoFrameCallback(tick);
      }
      this.connect();
      if (hint.gateway_pending) this.scheduleUpgrade();
    } catch (e) {
      if (!this.stopped) {
        this.notify(null, (e as Error).message);
        this.timer = window.setTimeout(() => void this.start(), this.reconnect);
        this.reconnect = Math.min(15000, this.reconnect * 2);
      }
    }
  }
  private scheduleUpgrade(onlyIfStalled = false) {
    clearTimeout(this.retryGateway);
    this.retryGateway = window.setTimeout(async () => {
      if (this.stopped || this.live) return;
      if (onlyIfStalled && this.painted && performance.now() - this.lastPaint < 2500) return;
      try {
        const hint = await api<{ transport: string }>(
          "/cameras/" + this.id + "/preview",
          { signal: this.controller.signal },
        );
        if (this.stopped || this.live) return;
        if (hint.transport === "go2rtc") {
          this.socket?.close();
          this.socket = undefined;
          clearTimeout(this.timer);
          this.frame = null;
          this.painted = null;
          void this.start();
          return;
        }
      } catch {
        if (this.stopped) return;
      }
      this.scheduleUpgrade(onlyIfStalled);
    }, onlyIfStalled ? 15000 : 5000);
  }
  private openGateway(modes: Transport[], retry: boolean) {
    if (this.stopped) return;
    const mode = modes.shift();
    this.frame = null;
    this.painted = null;
    this.arrivals = [];
    this.age = null;
    this.usingFallback = !mode;
    if (!mode) {
      this.notify(null, "Chuyển sang JPEG dự phòng…");
      this.connect();
      if (retry) this.scheduleUpgrade(true);
      return;
    }
    this.notify(
      null,
      mode === "webrtc" ? "Đang kết nối WebRTC…" : "Đang mở MSE…",
    );
    this.live = new GatewayPlayer(
      this.video,
      this.id,
      mode,
      () => this.stats(),
      (frame, age) => {
        this.frame = frame;
        this.age = age;
        this.arrivals.push(performance.now());
        this.reconnect = 1000;
        this.notify(this.video, "");
      },
      (revoked, played) => {
        this.live = undefined;
        this.frame = null;
        this.notify(null, "Đang kết nối lại video…");
        if (revoked || played) {
          this.timer = window.setTimeout(
            () => void this.start(),
            this.reconnect,
          );
          this.reconnect = Math.min(this.reconnect * 2, 15000);
        } else this.openGateway(modes, retry);
      },
    );
  }
  private fallback() {
    if (!this.native || this.stopped) return;
    this.native = false;
    this.usingFallback = true;
    this.notify(null, "Chuyển sang JPEG dự phòng…");
    this.video.pause();
    this.video.removeAttribute("src");
    this.video.load();
    this.video.cancelVideoFrameCallback?.(this.callback);
    this.socket?.close();
  }
  private sync(frame: PreviewFrame) {
    if (
      !this.frame ||
      this.frame.error ||
      this.frame.playback?.state !== frame.playback?.state ||
      this.frame.generation !== frame.generation
    )
      this.lastPaint = performance.now();
    this.frame = frame;
    this.lastReceipt = performance.now();
    const p = frame.playback;
    if (!this.native || !p || this.video.readyState < 1) return;
    const generation = p.source_id + ":" + p.generation;
    // No browser writes the shared playback state. Only explicit controls do.
    const error = p.position - this.video.currentTime;
    this.timelineError = Math.abs(error) * 1000;
    if (generation !== this.generation || Math.abs(error) > 0.25) {
      this.video.currentTime = p.position;
      this.generation = generation;
    }
    if (p.state === "playing") void this.video.play().catch(() => {});
    else this.video.pause();
  }
  private connect() {
    if (this.stopped) return;
    this.lastReceipt = performance.now();
    const socket = (this.socket = new WebSocket(
      (location.protocol === "https:" ? "wss://" : "ws://") +
        location.host +
        "/api/cameras/" +
        this.id +
        "/stream?mode=" +
        (this.native ? "native" : "jpeg") +
        "&quality=" +
        (this.focus ? "focus" : "grid"),
    ));
    socket.binaryType = "arraybuffer";
    const ack = () => {
      if (socket.readyState === WebSocket.OPEN)
        socket.send(JSON.stringify(this.stats()));
    };
    socket.onopen = ack;
    socket.onmessage = async (event) => {
      if (
        this.stopped ||
        this.socket !== socket ||
        socket.readyState !== WebSocket.OPEN
      )
        return;
      try {
        if (typeof event.data === "string") {
          const frame = JSON.parse(event.data) as PreviewFrame;
          if (frame.error) {
            this.lastReceipt = performance.now();
            this.frame = frame;
            this.notify(null, frame.error);
            if (this.native) this.video.pause();
          } else {
            this.sync(frame);
            this.notify(null, this.message);
          }
          ack();
          return;
        }
        const bytes = event.data as ArrayBuffer;
        const length = new DataView(bytes).getUint32(0);
        const frame = JSON.parse(
          new TextDecoder().decode(bytes.slice(4, 4 + length)),
        ) as PreviewFrame;
        const start = performance.now();
        const image = await createImageBitmap(
          new Blob([bytes.slice(4 + length)], { type: "image/jpeg" }),
        );
        this.decodeMs = performance.now() - start;
        if (this.stopped || this.socket !== socket) {
          image.close();
          return;
        }
        requestAnimationFrame(() => {
          if (
            !this.stopped &&
            this.socket === socket &&
            socket.readyState === WebSocket.OPEN
          ) {
            const same =
              this.painted &&
              this.painted.source_id === frame.source_id &&
              this.painted.generation === frame.generation &&
              this.painted.sequence === frame.sequence;
            this.sync(frame);
            if (!same) {
              this.dropped += skipped(this.painted, frame);
              this.painted = frame;
              this.arrivals.push(performance.now());
              this.notify(image, "");
            } else this.notify(null, "");
            ack();
          }
          image.close();
        });
      } catch {
        this.notify(null, "Không giải mã được preview");
        socket.close();
      }
    };
    socket.onclose = (event) => {
      if (this.stopped || this.socket !== socket) return;
      this.video.pause();
      if (event.reason !== "quality")
        this.notify(null, "Đang kết nối lại video…");
      if (event.code === 1008) {
        // Drop previously buffered media on permission/enable/config changes.
        this.video.removeAttribute("src");
        this.video.load();
        this.frame = null;
        this.painted = null;
        this.notify(null, "Nguồn hoặc quyền truy cập đã thay đổi");
        this.timer = window.setTimeout(() => void this.start(), 1000);
      } else
        this.timer = window.setTimeout(
          () => this.connect(),
          event.reason === "quality" ? 0 : 1000,
        );
    };
  }
  close() {
    this.stopped = true;
    this.live?.close();
    clearTimeout(this.retryGateway);
    this.controller.abort();
    clearTimeout(this.timer);
    clearInterval(this.watchdog);
    this.socket?.close();
    this.video.cancelVideoFrameCallback?.(this.callback);
    this.video.pause();
    this.video.removeAttribute("src");
    this.video.load();
    this.video.remove();
  }
}
