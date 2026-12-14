import asyncio
import shutil
import subprocess
import threading
import time

import psutil
from fastapi import APIRouter, Depends, Request, WebSocket, WebSocketDisconnect

from .. import __version__
from ..db import LoginSession, User
from ..security import allowed, token_hash
from .deps import current_user

router = APIRouter(prefix="/api")


class GPUStats:
    """One short, on-demand query per refresh window, never on the capture thread."""

    def __init__(self):
        self.lock = threading.Lock()
        self.next_at = 0
        self.value = None

    def read(self):
        with self.lock:
            if time.monotonic() >= self.next_at:
                self.next_at = time.monotonic() + 5
                threading.Thread(target=self.refresh, daemon=True, name="gpu-stats").start()
            return self.value

    def refresh(self):
        try:
            output = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total", "--format=csv,noheader,nounits"],
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=2,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            utilization, used, total = map(int, output.splitlines()[0].split(","))
            self.value = {"percent": utilization, "vram_mib": used, "total_mib": total}
        except (OSError, subprocess.SubprocessError, ValueError, IndexError):
            self.value = None


gpu_stats = GPUStats()


@router.get("/health")
def health():
    return {"status": "ok", "version": __version__}


@router.get("/system")
def system(request: Request, user=Depends(current_user)):
    runtime = request.app.state.runtime
    disk = shutil.disk_usage(request.app.state.settings.data_dir)
    return {
        "worker_online": runtime.thread.is_alive() and time.time() - runtime.last_loop < 15,
        "telegram_worker_online": runtime.telegram.thread.is_alive(),
        "worker_heartbeat": runtime.last_loop,
        "cpu_percent": psutil.cpu_percent(interval=0.05),
        "gpu": gpu_stats.read(),
        "memory_percent": psutil.virtual_memory().percent,
        "disk_free_gb": round(disk.free / 1024**3, 1),
        "capture_limit": runtime.settings.capture_limit,
        "gateway": runtime.gateway.info(),
        "benchmark": {"enabled": runtime.bench.enabled, "error": runtime.bench.error},
        "model": {
            "detector_configured": bool(runtime.settings.detector_model or runtime.settings.detector_config),
            "detector_loaded": runtime.detector is not None,
            "ocr_loaded": runtime.plates is not None,
            "provider": runtime.settings.provider,
            "error": runtime.model_error,
            "ocr_error": runtime.ocr_error,
            "details": getattr(runtime.detector, "info", None),
            "last_inference_ms": round(getattr(runtime.detector, "last_ms", 0), 2),
        },
        "cameras": {
            key: {**value, "video": {**runtime.hub.statistics(key), **runtime.preview.statistics(key)}}
            for key, value in list(runtime.status.items())
            if allowed(user, key)
        },
        "overlays": {key: value for key, value in list(runtime.overlay.items()) if allowed(user, key)},
        "capabilities": {
            "preview": "Native H.264 MP4, optional go2rtc WebRTC/MSE, bounded JPEG WebSocket fallback",
            "recording": False,
            "clip": True,
            "telegram": True,
            "file_video": True,
            "gpu_benchmark": False,
            "test_data_isolated": True,
        },
    }


@router.websocket("/ws")
async def websocket(ws: WebSocket):
    origin = ws.headers.get("origin")
    if origin and origin.split("://", 1)[-1] != ws.headers.get("host"):
        await ws.close(code=1008)
        return
    token = ws.cookies.get("camai_session", "")
    await ws.accept()
    try:
        while True:
            with ws.app.state.db.session() as db:
                login = db.get(LoginSession, token_hash(token)) if token else None
                user = db.get(User, login.user_id) if login and login.expires > time.time() else None
                if not user or not user.active:
                    await ws.close(code=1008)
                    return
            # No sensitive event contents in the tick; client refetches with current permissions.
            await ws.send_json({"kind": "tick", "timestamp": time.time()})
            await asyncio.sleep(2)
    except WebSocketDisconnect:
        pass
