"""Bounded source prebuffer and asynchronous H.264 evidence encoding, without audio."""

import subprocess
import threading
import time
from bisect import bisect_right
from collections import deque
from concurrent.futures import ThreadPoolExecutor

import cv2
import imageio_ffmpeg
from sqlalchemy import select

from .db import Event, EvidenceClip
from .video import jpeg

SOURCE_RATE = 8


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
        self.sources = {}
        self.stop = threading.Event()
        self.sampler = threading.Thread(target=self.sample, name="evidence-sampler", daemon=True)

    def watch(self, camera_id, source):
        with self.lock:
            if not self.sampler.is_alive() and not self.stop.is_set():
                self.sampler.start()
            self.sources[camera_id] = source

    def sample(self):
        # Each visit reads only the latest frame. Never queue full-resolution images.
        deadline = time.monotonic()
        while not self.stop.is_set():
            with self.lock:
                sources = list(self.sources.items())
            for camera_id, source in sources:
                frame = source.frame
                if frame and not source.stop.is_set() and not source.paused and not source.ended:
                    self.observe(camera_id, frame, source)
            deadline = max(deadline + 1 / SOURCE_RATE, time.monotonic())
            self.stop.wait(deadline - time.monotonic())

    def seed(self, camera_id, frame):
        # An immediate trigger can precede the first periodic sample.
        with self.lock:
            source = self.sources.get(camera_id)
            if not source or self.rings.get(camera_id):
                return
        self.observe(camera_id, frame, source)

    def recover(self):
        with self.db.session() as db:
            for event in db.scalars(select(Event).where(Event.clip_status.in_(["pending", "encoding"]))):
                event.clip_status = "error"
                clip = db.get(EvidenceClip, event.id)
                if clip:
                    clip.error = "Ghi clip bị gián đoạn khi server dừng"

    def observe(self, camera_id, frame, source=None):
        identity = (frame.source_id, frame.generation)
        fps = SOURCE_RATE if frame.source_id else 2
        with self.lock:
            ring = self.rings.get(camera_id)
            if ring and ring[-1][2] == identity and frame.timestamp - ring[-1][0] < (0.05 if fps > 2 else 0.48):
                return
        try:
            sample = (frame.timestamp, jpeg(frame, max_width=640, max_height=360), identity)
        except (ValueError, cv2.error):
            return
        with self.lock:
            if source and (self.sources.get(camera_id) is not source or source.generation != frame.generation):
                return
            ring = self.rings.setdefault(camera_id, deque(maxlen=3 * fps + 2))
            if ring and ring[-1][2] != identity:
                ring.clear()
            if ring and frame.timestamp <= ring[-1][0]:
                return
            ring.append(sample)
            while ring and ring[0][0] < frame.timestamp - 3:
                ring.popleft()
            # Keep at most 32 camera prebuffers, each holding at most three seconds.
            while len(self.rings) > 32:
                self.rings.pop(next(iter(self.rings)))
            for job in self.pending.values():
                if job["camera"] == camera_id and job["identity"] == identity and frame.timestamp <= job["deadline"]:
                    job["frames"].append(sample)

    def request(self, event_id, camera_id, timestamp, frame=None):
        identity = (frame.source_id, frame.generation) if frame else ("", 0)
        fps = SOURCE_RATE if identity[0] else 2
        with self.lock:
            frames = [s for s in self.rings.get(camera_id, []) if s[2] == identity]
            group = next(
                (
                    job
                    for job in self.pending.values()
                    if job["camera"] == camera_id
                    and job["identity"] == identity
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
                        identity=identity,
                        fps=fps,
                        frames=frames,
                        opened=timestamp,
                        deadline=timestamp + 5,
                        partial=frames[0][0] > timestamp - 3 + 1.5 / fps,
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
                self.sources.pop(camera_id, None)

    def encode(self, event_id, job):
        temporary = self.directory / (event_id + ".tmp.mp4")
        destination = self.directory / (event_id + ".mp4")
        try:
            frames = job["frames"]
            if len(frames) < 2:
                raise ValueError("Không đủ khung hình cho clip")
            gaps = [b[0] - a[0] for a, b in zip(frames, frames[1:])]
            fps = job["fps"]
            partial = job["partial"] or max(gaps) > 1.8 / fps or frames[-1][0] < job["deadline"] - 2 / fps
            timestamps = [sample[0] for sample in frames]
            # Send compressed samples to FFmpeg, preserving elapsed time across irregular arrivals.
            count = min(12 * fps, round((timestamps[-1] - timestamps[0]) * fps) + 1)
            indices = [max(0, bisect_right(timestamps, timestamps[0] + (i + 0.5) / fps) - 1) for i in range(count)]
            raw = b"".join(frames[i][1] for i in indices)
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
                    "mjpeg",
                    "-framerate",
                    str(fps),
                    "-threads",
                    "1",
                    "-i",
                    "pipe:0",
                    "-an",
                    "-vf",
                    "pad=ceil(iw/2)*2:ceil(ih/2)*2",
                    "-c:v",
                    "libx264",
                    "-threads",
                    "2",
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
                    clip.path, clip.partial, clip.seconds = destination.name, partial, count / fps
                    event = db.get(Event, member)
                    event.clip_status = "ready"
                    event.details = {
                        **event.details,
                        "clip_started_at": timestamps[0],
                        "clip_observed_until": timestamps[-1],
                        "clip_fps": fps,
                        "clip_source_samples": len(frames),
                        "clip_unique_samples": len(set(indices)),
                        "clip_origin": "capture" if job["identity"][0] else "simulation",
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
        self.stop.set()
        if self.sampler.is_alive():
            self.sampler.join(timeout=3)
        self.flush(closing=True)
        self.executor.shutdown(wait=True)
