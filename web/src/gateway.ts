// go2rtc v1.10.0 /api/ws signaling (www/video-rtc.js). The server selects the source.
import type { PreviewFrame, PreviewStats } from "./preview";

export type Transport = "webrtc" | "mse";
export function supportedCodecs() {
  if (typeof MediaSource === "undefined") return [];
  return [
    "avc1.640029",
    "avc1.64002A",
    "avc1.640033",
    "hvc1.1.6.L153.B0",
  ].filter((codec) =>
    MediaSource.isTypeSupported('video/mp4; codecs="' + codec + '"'),
  );
}

export class GatewayPlayer {
  private socket: WebSocket;
  private peer?: RTCPeerConnection;
  private media?: MediaSource;
  private buffer?: SourceBuffer;
  private objectUrl = "";
  private queue: ArrayBuffer[] = [];
  private bytes = 0;
  private frameCallback = 0;
  private watchdog = 0;
  private lastFrame = 0;
  private lastTime = -1;
  private presented = 0;
  dropped = 0;
  private closed = false;
  private started = performance.now();
  private metadata?: PreviewFrame;
  private received = 0;
  private candidates: string[] = [];
  constructor(
    private video: HTMLVideoElement,
    private id: string,
    readonly mode: Transport,
    private stats: () => PreviewStats,
    private render: (frame: PreviewFrame, age: number | null) => void,
    private failed: (revoked: boolean, played: boolean) => void,
  ) {
    const ws = (this.socket = new WebSocket(
      (location.protocol === "https:" ? "wss://" : "ws://") +
        location.host +
        "/api/cameras/" +
        encodeURIComponent(id) +
        "/stream?mode=" +
        mode,
    ));
    ws.binaryType = "arraybuffer";
    ws.onopen = () => void this.open().catch(() => this.fail());
    ws.onmessage = (e) => void this.message(e.data).catch(() => this.fail());
    ws.onclose = (e) => this.fail(e.code === 1008);
    video.onerror = () => this.fail();
    this.watchdog = window.setInterval(() => {
      const now = performance.now();
      if (
        (this.lastFrame
          ? now - this.lastFrame > 3000
          : now - this.started > 13500) ||
        (this.received && now - this.received > 3000)
      )
        this.fail();
    }, 300);
    const tick: VideoFrameRequestCallback = (now, m) => {
      if (this.closed) return;
      if (
        this.metadata &&
        m.mediaTime !== this.lastTime &&
        now - this.received < 1500
      ) {
        this.lastFrame = now;
        this.lastTime = m.mediaTime;
        if (this.presented)
          this.dropped += Math.max(0, m.presentedFrames - this.presented - 1);
        this.presented = m.presentedFrames;
        const age =
          m.receiveTime != null && m.receiveTime <= now
            ? now - m.receiveTime
            : null;
        // Project the server clock from the most recent authenticated metadata.
        // receiveTime is arrival at the browser, not the camera's exposure time.
        const elapsed = Math.max(0, now - this.received);
        const lag =
          age ??
          (this.buffer?.buffered.length
            ? Math.max(
                0,
                this.buffer.buffered.end(this.buffer.buffered.length - 1) -
                  video.currentTime,
              ) * 1000
            : 0);
        const timestamp =
          (this.metadata.sent_at ?? this.metadata.timestamp) +
          (elapsed - lag) / 1000;
        this.render(
          {
            ...this.metadata,
            timestamp,
            overlay: elapsed > 800 ? undefined : this.metadata.overlay,
          },
          age,
        );
      }
      this.frameCallback = video.requestVideoFrameCallback(tick);
    };
    this.frameCallback = video.requestVideoFrameCallback(tick);
  }
  private send(message: object) {
    if (!this.closed && this.socket.readyState === WebSocket.OPEN)
      this.socket.send(JSON.stringify(message));
  }
  private async open() {
    if (this.closed) return;
    if (this.mode === "webrtc") {
      const pc = (this.peer = new RTCPeerConnection({ iceServers: [] }));
      pc.addTransceiver("video", { direction: "recvonly" });
      pc.ontrack = (e) => {
        if (this.closed) return;
        this.video.srcObject = new MediaStream([e.track]);
        void this.video.play().catch(() => this.fail());
      };
      pc.onconnectionstatechange = () => {
        if (pc.connectionState === "failed") this.fail();
      };
      const offer = await pc.createOffer();
      await pc.setLocalDescription(offer);
      this.send({ type: "webrtc/offer", value: offer.sdp });
    } else {
      const media = (this.media = new MediaSource());
      media.onsourceopen = () =>
        this.send({ type: "mse", value: supportedCodecs().join(",") });
      this.objectUrl = URL.createObjectURL(media);
      this.video.src = this.objectUrl;
    }
  }
  private async message(payload: string | ArrayBuffer) {
    if (this.closed) return;
    if (typeof payload !== "string") {
      if (
        !this.buffer ||
        this.queue.length >= 80 ||
        (this.bytes += payload.byteLength) > 8 * 1024 * 1024
      )
        return this.fail();
      this.queue.push(payload);
      this.pump();
      return;
    }
    const { type, value } = JSON.parse(payload);
    if (type === "overlay") {
      if (value.camera_id !== this.id) return this.fail(true);
      this.metadata = value;
      this.received = performance.now();
      this.send({ type: "stats", ...this.stats() });
    } else if (type === "webrtc/answer" && this.peer) {
      await this.peer.setRemoteDescription({ type: "answer", sdp: value });
      for (const candidate of this.candidates.splice(0))
        await this.peer.addIceCandidate({ candidate, sdpMid: "0" });
    } else if (type === "webrtc/candidate" && this.peer) {
      if (this.peer.remoteDescription)
        await this.peer.addIceCandidate({ candidate: value, sdpMid: "0" });
      else this.candidates.push(value);
    } else if (
      type === "mse" &&
      this.media &&
      MediaSource.isTypeSupported(value)
    ) {
      const buffer = (this.buffer = this.media.addSourceBuffer(value));
      buffer.onerror = () => this.fail();
      buffer.onupdateend = () => this.pump();
      void this.video.play().catch(() => this.fail());
    } else this.fail();
  }
  private pump() {
    const b = this.buffer;
    if (this.closed || !b || b.updating) return;
    try {
      const ranges = b.buffered;
      if (ranges.length) {
        const end = ranges.end(ranges.length - 1),
          gap = end - this.video.currentTime;
        if (gap > 1.1) this.video.currentTime = Math.max(0, end - 0.18);
        this.video.playbackRate = gap > 0.36 ? 1.05 : 1;
        if (ranges.start(0) < end - 12) {
          b.remove(0, end - 6);
          return;
        }
      }
      const part = this.queue.shift();
      if (part) {
        this.bytes -= part.byteLength;
        b.appendBuffer(part);
      }
    } catch {
      this.fail();
    }
  }
  private fail(revoked = false) {
    if (this.closed) return;
    this.close();
    this.failed(revoked, !!this.lastFrame);
  }
  close() {
    if (this.closed) return;
    this.closed = true;
    clearInterval(this.watchdog);
    this.video.cancelVideoFrameCallback(this.frameCallback);
    this.socket.close();
    this.peer?.close();
    this.video.onerror = null;
    this.video.pause();
    this.video.srcObject = null;
    this.video.removeAttribute("src");
    this.video.load();
    this.video.playbackRate = 1;
    if (this.objectUrl) URL.revokeObjectURL(this.objectUrl);
    this.queue = [];
  }
}
