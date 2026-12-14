"""Shared, bounded RTSP capture. No credentials are returned to the browser."""

import os

os.environ.setdefault("OPENCV_FFMPEG_LOGLEVEL", "-8")

import math
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image, ImageDraw

from .core.types import Track


@dataclass
class Frame:
    image: np.ndarray
    timestamp: float
    sequence: int
    position: float | None = None
    generation: int = 0
    capture_monotonic: float = 0
    source_frame_index: int | None = None
    source_id: str = ""


class Source:
    def __init__(self, url, kind="rtsp", loop=False):
        self.url = url
        self.kind, self.loop = kind, loop
        self.paused = False
        self.ended = False
        self.restart = threading.Event()
        self.changed = threading.Condition()
        self.seek_to = 0.0
        self.generation = 0
        self.source_id = uuid.uuid4().hex
        self.duration = 0
        self.source_fps = None
        self.arrivals = deque(maxlen=120)
        self.frame = None
        self.error = "Đang mở video" if kind == "file" else "Đang kết nối nguồn RTSP"
        self.last_used = time.monotonic()
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True, name="video-capture")
        self.thread.start()

    def run(self):
        if self.kind == "file":
            self.run_file()
            return
        sequence, backoff = 0, 1
        while not self.stop.is_set():
            cap = None
            try:
                self.error = "Đang mở kết nối RTSP"
                cap = cv2.VideoCapture(
                    self.url,
                    cv2.CAP_FFMPEG,
                    # A join between IDR frames may wait through a full 10 s GOP.
                    [
                        cv2.CAP_PROP_OPEN_TIMEOUT_MSEC,
                        4000,
                        cv2.CAP_PROP_READ_TIMEOUT_MSEC,
                        12000,
                        cv2.CAP_PROP_N_THREADS,
                        1,
                    ],
                )
                reported = cap.get(cv2.CAP_PROP_FPS)
                self.source_fps = reported if math.isfinite(reported) and reported > 0 else None
                if not cap.isOpened():
                    self.error = "Không mở được camera. Kiểm tra mạng, RTSP và tài khoản."
                while cap.isOpened() and not self.stop.is_set():
                    ok, image = cap.read()
                    if not ok:
                        self.error = "Nguồn video bị gián đoạn; đang kết nối lại"
                        break
                    if self.frame and time.monotonic() - self.frame.capture_monotonic >= 2:
                        # A gateway may restore its upstream without closing our RTSP session.
                        self.generation += 1
                        self.arrivals.clear()
                    sequence += 1
                    self.publish(Frame(image, time.time(), sequence, generation=self.generation))
                    self.error = ""
                    backoff = 1
            except cv2.error:
                self.error = "Lỗi giải mã RTSP. Đang kết nối lại"
            finally:
                with self.changed:
                    self.frame = None
                    self.arrivals.clear()
                    self.generation += 1
                    self.changed.notify_all()
                if cap is not None:
                    cap.release()
            self.stop.wait(backoff)
            backoff = min(30, backoff * 2)

    def run_file(self):
        cap = cv2.VideoCapture(self.url, cv2.CAP_FFMPEG)
        try:
            if not cap.isOpened():
                self.error = "Không mở được file video; kiểm tra file còn tồn tại và codec"
                return
            fps = cap.get(cv2.CAP_PROP_FPS)
            fps = fps if math.isfinite(fps) and fps > 0 else 25
            self.source_fps = fps
            self.duration = cap.get(cv2.CAP_PROP_FRAME_COUNT) / fps
            sequence, anchor, last_pts = 0, time.monotonic(), -1.0
            seeking = False
            while not self.stop.is_set():
                if self.restart.is_set():
                    with self.changed:
                        target, self.seek_to = self.seek_to, 0.0
                        self.restart.clear()
                        self.generation += 1
                        self.ended = False
                        self.frame = None
                        self.arrivals.clear()
                    if not cap.set(cv2.CAP_PROP_POS_MSEC, target * 1000):
                        self.error = "Không thể tua video này"
                        self.ended = True
                        continue
                    seeking, last_pts = True, -1.0
                if (self.paused and not seeking) or self.ended:
                    self.stop.wait(0.05)
                    paused_frame = self.frame
                    anchor = time.monotonic() - (paused_frame.position if paused_frame else 0)
                    continue
                ok, image = cap.read()
                if not ok:
                    if self.loop and last_pts >= 0:
                        self.restart.set()
                    else:
                        self.ended = True
                        self.error = "Video đã kết thúc; chọn Phát lại để chạy từ đầu"
                    continue
                sequence += 1
                index = max(0, int(cap.get(cv2.CAP_PROP_POS_FRAMES)) - 1)
                pts = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
                if not math.isfinite(pts) or pts < 0 or pts <= last_pts:
                    pts = index / fps
                if pts <= last_pts:
                    self.error = "Video không có timestamp tăng dần"
                    return
                if seeking or last_pts < 0:
                    anchor = time.monotonic() - pts
                while not self.stop.is_set() and not self.restart.is_set() and not self.paused:
                    remaining = anchor + pts - time.monotonic()
                    if remaining <= 0:
                        break
                    self.stop.wait(min(remaining, 0.05))
                if self.stop.is_set():
                    break
                if self.restart.is_set():
                    continue
                if self.paused and not seeking:
                    # Do not publish an in-flight frame after a pause acknowledgement.
                    cap.set(cv2.CAP_PROP_POS_FRAMES, index)
                    sequence -= 1
                    continue
                self.publish(Frame(image, time.time(), sequence, pts, self.generation, source_frame_index=index))
                seeking = False
                last_pts = pts
                self.error = ""
        finally:
            cap.release()

    def publish(self, frame):
        with self.changed:
            frame.capture_monotonic = time.monotonic()
            frame.source_id = self.source_id
            self.arrivals.append(frame.capture_monotonic)
            self.frame = frame
            self.changed.notify_all()

    def wait_next(self, previous):
        with self.changed:
            self.changed.wait_for(lambda: self.frame is not previous or self.stop.is_set(), timeout=0.15)

    def recent_frame(self):
        frame = self.frame
        if not frame or self.restart.is_set() or self.stop.is_set():
            return None
        if time.monotonic() - frame.capture_monotonic < 2 or (self.kind == "file" and (self.paused or self.ended)):
            return frame
        return None

    def statistics(self):
        now = time.monotonic()
        frame = self.frame
        arrivals = tuple(t for t in tuple(self.arrivals) if now - t <= 5)
        return {
            "source_fps": self.source_fps,
            "capture_fps": (len(arrivals) - 1) / (arrivals[-1] - arrivals[0])
            if len(arrivals) > 1 and arrivals[-1] > arrivals[0] and now - arrivals[-1] < 1
            else 0.0
            if frame
            else None,
            "source_sequence": frame.sequence if frame else 0,
            "frame_age_ms": max(0, (now - frame.capture_monotonic) * 1000) if frame else None,
        }

    def playback(self):
        frame = self.frame
        return {
            "state": "ended" if self.ended else "paused" if self.paused else "playing",
            "position": frame.position if frame else 0,
            "duration": self.duration,
            "loop": self.loop,
            "generation": self.generation + int(self.restart.is_set()),
            "source_id": self.source_id,
            "sampled_at": time.time(),
        }


SNAPSHOT_TIMEOUT = 12


class VideoHub:
    def __init__(self, limit=2):
        self.limit = limit
        self.sources = {}
        self.snapshot_key = None
        self.lock = threading.Lock()

    def _reap_locked(self, key=None, url=None):
        for old_key, source in list(self.sources.items()):
            expired = time.monotonic() - source.last_used > 20
            if source.stop.is_set() or expired or (old_key == key and source.url != url):
                source.stop.set()
                if not source.thread.is_alive():
                    del self.sources[old_key]
                    if old_key == self.snapshot_key:
                        self.snapshot_key = None

    def reap(self):
        # The AI worker also reaps when every module/viewer is inactive.
        with self.lock:
            self._reap_locked()

    def _source(self, key, url, kind, loop, *, snapshot=False):
        with self.lock:
            self._reap_locked(key, url)
            # At most one extra decoder for stills when all analysis slots are busy.
            # The same camera shares it across refreshes and can later promote it.
            if key not in self.sources or key == self.snapshot_key:
                full = len(self.sources) - int(self.snapshot_key is not None) >= self.limit
                if full and not snapshot:
                    return None, "Đã đạt giới hạn luồng giải mã; đóng camera khác hoặc chờ 20 giây"
                if full and self.snapshot_key not in (None, key):
                    return None, "Đang lấy ảnh cho camera khác. Hãy thử lại sau ít giây."
                if key not in self.sources:
                    self.sources[key] = Source(url, kind, loop)
                if full:
                    self.snapshot_key = key
                elif key == self.snapshot_key and not snapshot:
                    self.snapshot_key = None
            source = self.sources[key]
            source.last_used = time.monotonic()
            if source.stop.is_set():
                return None, "Đang chờ bộ giải mã cũ dừng"
            return source, ""

    def get(self, key, url, kind="rtsp", loop=False):
        source, error = self._source(key, url, kind, loop)
        if not source:
            return None, error
        frame = source.recent_frame()
        return (frame, "") if frame else (None, source.error or "Khung hình đã cũ; đang phục hồi kết nối")

    def snapshot(self, key, url, kind, loop):
        source, error = self._source(key, url, kind, loop, snapshot=True)
        if not source:
            return None, error
        # Wait only on this source, never on the hub or the inference lock. Published
        # frames are replaced, not mutated, so JPEG encoding needs no capture lock.
        deadline = time.monotonic() + SNAPSHOT_TIMEOUT
        generation = source.generation
        with source.changed:
            while not source.stop.is_set():
                frame = source.recent_frame()
                # FFmpeg can flush one buffered frame when a stalled read times out.
                # After a gap, require progress on the new timeline before serving it.
                if frame and (kind != "rtsp" or not frame.generation or len(source.arrivals) >= 2):
                    return frame, ""
                if not source.thread.is_alive() or (kind == "file" and source.ended):
                    raise ConnectionError
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    if kind == "rtsp" and source.generation != generation:
                        raise ConnectionError
                    raise TimeoutError
                source.changed.wait(min(remaining, 0.25))
        return None, "Nguồn video vừa thay đổi. Hãy thử lại."

    def playback(self, camera_id, action=None, position=None):
        with self.lock:
            source = self.sources.get(camera_id + ":analysis")
            if not source or source.kind != "file":
                return {"state": "idle", "position": 0, "duration": 0}
            if action:
                source.last_used = time.monotonic()
            if action in {"restart", "seek"}:
                with source.changed:
                    if action == "seek" and not 0 <= position < source.duration:
                        raise ValueError("Mốc tua phải nằm trong thời lượng video")
                    if action == "restart":
                        source.paused = False
                    source.seek_to = position if action == "seek" else 0.0
                    source.frame = None
                    source.restart.set()
                    source.changed.notify_all()
            elif action:
                source.paused = action == "pause"
            return source.playback()

    def statistics(self, camera_id):
        with self.lock:
            source = self.sources.get(camera_id + ":analysis")
            return source.statistics() if source else {}

    def invalidate(self, camera_id):
        with self.lock:
            sources = [(key, source) for key, source in self.sources.items() if key.startswith(camera_id + ":")]
            for _, source in sources:
                source.stop.set()
        # Network shutdown may take seconds; other cameras must still access the hub.
        for key, source in sources:
            source.thread.join(timeout=5)
            with self.lock:
                if not source.thread.is_alive() and self.sources.get(key) is source:
                    self.sources.pop(key)
                    if self.snapshot_key == key:
                        self.snapshot_key = None

    def close(self):
        with self.lock:
            sources = list(self.sources.values())
            self.sources.clear()
            self.snapshot_key = None
        for source in sources:
            source.stop.set()
        deadline = time.monotonic() + 12.5
        for source in sources:
            source.thread.join(timeout=max(0, deadline - time.monotonic()))


def demo_frame(timestamp):
    """Explicitly synthetic scene; these tracks never enter production reports."""
    phase = timestamp % 24
    image = Image.new("RGB", (960, 540), "#13252d")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 180, 960, 480), fill="#293a40")
    for x in range(0, 960, 120):
        draw.rectangle((x, 325, x + 60, 329), fill="#7b8b8d")
    for x, height in [(30, 110), (200, 90), (410, 130), (650, 110), (820, 80)]:
        draw.rectangle((x, 180 - height, x + 100, 175), fill="#1e363f")
    car_x = 0.15 if phase < 10 else 0.9 - (phase - 10) / 18
    car_x = max(0.1, min(0.85, car_x))
    person_x = 0.5 + math.sin(phase / 3) * 0.15
    car = Track("demo-car-" + str(int(timestamp // 24)), "car", (car_x, 0.54, car_x + 0.12, 0.7), 0.99, "30A12345")
    person = Track("demo-person-" + str(int(timestamp // 24)), "person", (person_x, 0.28, person_x + 0.045, 0.5), 0.99)
    for track in (car, person):
        x1, y1, x2, y2 = [int(v * (960 if i % 2 == 0 else 540)) for i, v in enumerate(track.box)]
        if track.label == "car":
            draw.rounded_rectangle((x1, y1, x2, y2), radius=12, fill="#a8c3c4")
            draw.rectangle((x1 + 20, y1 + 10, x2 - 15, y1 + 35), fill="#41606b")
        else:
            draw.ellipse((x1 + 10, y1, x2 - 10, y1 + 24), fill="#e8c9a4")
            draw.rounded_rectangle((x1 + 5, y1 + 25, x2 - 5, y2), radius=8, fill="#d4b76f")
    draw.text((24, 20), "SIMULATED CAMERA / NO REAL DETECTION", fill="#89ded0")
    draw.text((24, 510), time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(timestamp)), fill="#9bb1b6")
    return Frame(cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2BGR), timestamp, int(timestamp * 5)), [car, person]


def jpeg(frame, max_width=960, max_height=540):
    image = frame.image
    scale = min(1, max_width / image.shape[1], max_height / image.shape[0])
    if scale < 1:
        image = cv2.resize(image, (max(1, round(image.shape[1] * scale)), max(1, round(image.shape[0] * scale))))
    ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 80])
    if not ok:
        raise ValueError("Không mã hóa được ảnh")
    return encoded.tobytes()
