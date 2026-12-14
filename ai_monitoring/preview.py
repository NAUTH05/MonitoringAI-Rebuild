"""Bounded preview fanout, independent of the inference lock and scientific timings."""

import threading
import time

from .video import jpeg


def rate(times):
    recent = [t for t in tuple(times) if time.monotonic() - t <= 5]
    return (
        (len(recent) - 1) / (recent[-1] - recent[0])
        if len(recent) > 1 and recent[-1] > recent[0] and time.monotonic() - recent[-1] < 1
        else 0.0
    )


class PreviewCache:
    def __init__(self):
        self.lock = threading.Lock()
        self.key = None
        self.data = b""
        self.encode_ms = 0.0

    def encode(self, frame, width):
        key = (frame.source_id, frame.generation, frame.sequence, width)
        # One cache per source/profile. No runtime/hub lock is held during encoding.
        with self.lock:
            if key != self.key:
                start = time.perf_counter()
                self.data = jpeg(frame, width, round(width * 9 / 16))
                self.encode_ms = (time.perf_counter() - start) * 1000
                self.key = key
            return self.data, self.encode_ms


class PreviewMetrics:
    """At most 64 active connections; browser measurements expire after disconnect."""

    def __init__(self):
        self.clients = {}

    def statistics(self, camera_id):
        now = time.monotonic()
        clients = [dict(c) for c in list(self.clients.values()) if c["camera_id"] == camera_id and now - c["at"] < 5]
        return {
            "clients": [
                {
                    **{k: v for k, v in c.items() if k not in {"at", "times", "camera_id"}},
                    "delivery_fps": rate(c["times"]),
                }
                for c in clients
            ],
        }
