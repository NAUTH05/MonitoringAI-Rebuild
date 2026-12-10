"""Bounded JPEG prebuffer and asynchronous H.264 evidence encoding (2 FPS, no audio)."""

import subprocess
import threading
import time
from bisect import bisect_right
from collections import deque
from concurrent.futures import ThreadPoolExecutor

import cv2
import imageio_ffmpeg
import numpy as np
from sqlalchemy import select

from .db import Event, EvidenceClip
from .video import jpeg


def evidence_path(root, name, limit):
    path = (root / name).resolve()
    if not name or path.parent != root.resolve() or not path.is_file() or path.stat().st_size > limit:
        raise ValueError("Bằng chứng không khả dụng hoặc vượt giới hạn dung lượng")
    return path


class ClipRecorder:
    def __init__(self, db, directory):
        self.db, self.directory = db, directory
        self.rings, self.pending = {}, {}
        self.lock = threading.RLock()
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="evidence")
        self.jobs = 0
        self.max_groups = 32
        self.max_group_events = 128

    def recover(self):
        with self.db.session() as db:
            for event in db.scalars(select(Event).where(Event.clip_status.in_(["pending", "encoding"]))):
                event.clip_status = "error"
                clip = db.get(EvidenceClip, event.id)
                if clip:
                    clip.error = "Ghi clip bị gián đoạn khi server dừng"

    def observe(self, camera_id, frame):
        with self.lock:
            ring = self.rings.setdefault(camera_id, deque(maxlen=7))
            if ring and frame.timestamp - ring[-1][0] < 0.48:
                return
            sample = (frame.timestamp, jpeg(frame, max_width=640, max_height=360))
            ring.append(sample)
            while ring and ring[0][0] < frame.timestamp - 3:
                ring.popleft()
            # Keep at most 32 camera prebuffers (~224 small JPEGs).
            while len(self.rings) > 32:
                self.rings.pop(next(iter(self.rings)))
            for job in self.pending.values():
                if job["camera"] == camera_id and frame.timestamp <= job["deadline"]:
                    job["frames"].append(sample)

    def request(self, event_id, camera_id, timestamp):
        with self.lock:
            frames = list(self.rings.get(camera_id, []))
            group = next(
                (
                    job
                    for job in self.pending.values()
                    if job["camera"] == camera_id
                    and 0 <= timestamp - job["opened"] <= 2
                    and len(job["events"]) < self.max_group_events
                ),
                None,
            )
            accepted = bool(frames) and (group is not None or len(self.pending) + self.jobs < self.max_groups)
            error = "" if accepted else "Chưa có khung hình" if not frames else "Hàng đợi clip đầy"
            with self.db.session() as db:
                event = db.get(Event, event_id)
                event.clip_status = "pending" if accepted else "error"
                db.add(EvidenceClip(event_id=event_id, error=error))
            if accepted:
                if group is not None:
                    group["events"].append((event_id, timestamp))
                    group["deadline"] = max(group["deadline"], timestamp + 5)
                else:
                    self.pending[event_id] = dict(
                        camera=camera_id,
                        frames=frames,
                        opened=timestamp,
                        deadline=timestamp + 5,
                        partial=len(frames) < 6,
                        events=[(event_id, timestamp)],
                    )

    def flush(self, now=None, camera_id=None, closing=False):
        now = now or time.time()
        with self.lock:
            for event_id, job in list(self.pending.items()):
                if closing or job["deadline"] <= now or job["camera"] == camera_id:
                    self.pending.pop(event_id)
                    job["partial"] |= closing or camera_id is not None
                    self.jobs += 1
                    self.executor.submit(self.encode, event_id, job)
            if camera_id:
                self.rings.pop(camera_id, None)

    def encode(self, event_id, job):
        temporary = self.directory / (event_id + ".tmp.mp4")
        destination = self.directory / (event_id + ".mp4")
        try:
            frames = job["frames"]
            if len(frames) < 2:
                raise ValueError("Không đủ khung hình cho clip")
            gaps = [b[0] - a[0] for a, b in zip(frames, frames[1:])]
            partial = job["partial"] or max(gaps) > 1.1 or frames[-1][0] < job["deadline"] - 1
            decoded = [cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR) for _, data in frames]
            height, width = decoded[0].shape[:2]
            width, height = width // 2 * 2, height // 2 * 2
            timestamps = [stamp for stamp, _ in frames]
            # Preserve elapsed time when inference FPS is below 2 or samples arrive irregularly.
            count = min(24, int((timestamps[-1] - timestamps[0]) * 2) + 1)
            resampled = [decoded[max(0, bisect_right(timestamps, timestamps[0] + i / 2) - 1)] for i in range(count)]
            raw = b"".join(cv2.resize(frame, (width, height)).tobytes() for frame in resampled)
            with self.db.session() as db:
                for member, _ in job["events"]:
                    db.get(Event, member).clip_status = "encoding"
            subprocess.run(
                [
                    imageio_ffmpeg.get_ffmpeg_exe(),
                    "-v",
                    "error",
                    "-y",
                    "-f",
                    "rawvideo",
                    "-pix_fmt",
                    "bgr24",
                    "-s",
                    f"{width}x{height}",
                    "-r",
                    "2",
                    "-i",
                    "pipe:0",
                    "-an",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "ultrafast",
                    "-crf",
                    "27",
                    "-pix_fmt",
                    "yuv420p",
                    "-movflags",
                    "+faststart",
                    str(temporary),
                ],
                input=raw,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                check=True,
                timeout=20,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if temporary.stat().st_size > 45 * 1024**2:
                raise ValueError("Clip vượt 45 MB")
            temporary.replace(destination)
            with self.db.session() as db:
                for member, requested in job["events"]:
                    clip = db.get(EvidenceClip, member)
                    clip.path, clip.partial, clip.seconds = destination.name, partial, count / 2
                    event = db.get(Event, member)
                    event.clip_status = "ready"
                    event.details = {
                        **event.details,
                        "clip_started_at": timestamps[0],
                        "clip_observed_until": timestamps[-1],
                        "clip_fps": 2,
                        "clip_shared_events": len(job["events"]),
                        "clip_requested_at": requested,
                    }
        except Exception:
            temporary.unlink(missing_ok=True)
            with self.db.session() as db:
                for member, _ in job["events"]:
                    db.get(Event, member).clip_status = "error"
                    db.get(EvidenceClip, member).error = "Không tạo được clip; thiếu khung hình, codec hoặc dung lượng"
        finally:
            with self.lock:
                self.jobs -= 1

    def close(self):
        self.flush(closing=True)
        self.executor.shutdown(wait=True)
