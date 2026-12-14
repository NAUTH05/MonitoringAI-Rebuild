"""Cookie-authenticated native media and a credit-paced JPEG fallback over WebSocket."""

import asyncio
import json
import math
import struct
import time
import uuid
from collections import deque
from pathlib import Path

import cv2
from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse

from ..db import Camera, LoginSession, User
from ..media import capture_args
from ..preview import PreviewCache
from ..security import allowed, token_hash
from ..video import demo_frame
from .cameras import find_camera
from .deps import current_user, session

router = APIRouter(prefix="/api/cameras")


def native_file(path):
    if Path(path).suffix.lower() not in {".mp4", ".m4v"}:
        return False
    cap = cv2.VideoCapture(path, cv2.CAP_FFMPEG)
    try:
        fourcc = int(cap.get(cv2.CAP_PROP_FOURCC))
        codec = "".join(chr((fourcc >> (8 * i)) & 255) for i in range(4)).lower()
        return cap.isOpened() and codec in {"avc1", "h264"}
    finally:
        cap.release()


@router.get("/{camera_id}/preview")
def preview(camera_id: str, request: Request, user=Depends(current_user), db=Depends(session)):
    camera = find_camera(db, user, camera_id)
    if not camera.enabled:
        raise HTTPException(409, "Camera đã tắt")
    native = camera.source_kind == "file" and native_file(capture_args(camera, db, request.app.state.vault)[0])
    return {
        "transport": "native" if native else "jpeg-ws",
        "file_fallback": camera.source_kind == "file" and not native,
        "media_url": f"/api/cameras/{camera_id}/media" if native else None,
    }


@router.get("/{camera_id}/media")
def media(camera_id: str, request: Request, user=Depends(current_user), db=Depends(session)):
    camera = find_camera(db, user, camera_id)
    if not camera.enabled or camera.source_kind != "file":
        raise HTTPException(409, "Nguồn file không khả dụng")
    path = capture_args(camera, db, request.app.state.vault)[0]
    if not Path(path).is_file():
        raise HTTPException(410, "File video không còn khả dụng")
    return FileResponse(path, media_type="video/mp4", headers={"Cache-Control": "private, no-store"})


def authorize(ws, camera_id):
    with ws.app.state.db.session() as db:
        login = db.get(LoginSession, token_hash(ws.cookies.get("camai_session", "")))
        user = db.get(User, login.user_id) if login and login.expires > time.time() else None
        camera = db.get(Camera, camera_id)
        if not user or not user.active or not allowed(user, camera_id) or not camera or not camera.enabled:
            return None
        args = capture_args(camera, db, ws.app.state.vault) if camera.source_kind != "demo" else None
        return camera.source_kind, camera.version, args


@router.websocket("/{camera_id}/stream")
async def stream(ws: WebSocket, camera_id: str):
    origin = ws.headers.get("origin")
    if origin and origin.split("://", 1)[-1] != ws.headers.get("host"):
        await ws.close(code=1008)
        return
    runtime = ws.app.state.runtime
    identity = await asyncio.to_thread(authorize, ws, camera_id)
    if not identity or len(runtime.preview.clients) >= 64:
        await ws.close(code=1008)
        return
    kind, version, args = identity
    native = ws.query_params.get("mode") == "native" and kind == "file"
    width = 1280 if ws.query_params.get("quality") == "focus" else 640
    client_id = uuid.uuid4().hex
    metrics = {
        "camera_id": camera_id,
        "at": time.monotonic(),
        "times": deque(maxlen=180),
        "transport": "native" if native else "jpeg-ws",
        "skipped_frames": 0,
    }
    runtime.preview.clients[client_id] = metrics
    checked, last, last_sent = time.monotonic(), None, 0.0
    frame_fps = None
    try:
        await ws.accept()
        while True:
            # No next frame is sent until the previous frame has been rendered.
            # Waiting clients cannot build an application-level image queue.
            credit = await asyncio.wait_for(ws.receive_json(), timeout=10)
            if not isinstance(credit, dict):
                await ws.close(code=1008)
                return
            for key in ("render_fps", "frame_age_ms", "decode_ms", "dropped_frames", "timeline_error_ms"):
                value = credit.get(key)
                if isinstance(value, (int, float)) and math.isfinite(value) and 0 <= value < 1e9:
                    metrics[key] = value
            now = time.monotonic()
            metrics["at"] = now
            if now - checked >= 0.5:
                current = await asyncio.to_thread(authorize, ws, camera_id)
                if not current or current[1] != version:
                    await ws.close(code=1008)
                    return
                checked = now
            # Pace only synthetic/over-fast sources; ordinary sources advance naturally.
            if not native and last_sent and (kind == "demo" or not frame_fps or frame_fps > 30):
                await asyncio.sleep(max(0, last_sent + 1 / 30 - time.monotonic()))
            frame, error = (
                (demo_frame(time.time())[0], "") if kind == "demo" else runtime.hub.get(camera_id + ":analysis", *args)
            )
            if frame is None:
                await ws.send_json({"error": error})
                await asyncio.sleep(0.25)
                continue
            key = (frame.source_id, frame.generation, frame.sequence)
            if not native and kind != "demo" and key == last:
                with runtime.hub.lock:
                    source = runtime.hub.sources.get(camera_id + ":analysis")
                if source:
                    await asyncio.to_thread(source.wait_next, frame)
                frame, error = runtime.hub.get(camera_id + ":analysis", *args)
                if frame is None:
                    await ws.send_json({"error": error})
                    continue
                key = (frame.source_id, frame.generation, frame.sequence)
            overlay = runtime.overlay.get(camera_id)
            metadata = {
                "timestamp": frame.timestamp,
                "sequence": frame.sequence,
                "generation": frame.generation,
                "source_id": frame.source_id,
                "position": frame.position,
                "playback": runtime.hub.playback(camera_id) if kind == "file" else None,
                "overlay": overlay,
                "capture": runtime.hub.statistics(camera_id),
                "sent_at": time.time(),
            }
            if native or key == last:
                await ws.send_json(metadata)
                if native or kind == "demo":
                    await asyncio.sleep(0.1)
                continue
            frame_fps = metadata["capture"].get("source_fps")
            # Cache belongs to the bounded source and disappears with it.
            with runtime.hub.lock:
                source = runtime.hub.sources.get(camera_id + ":analysis")
                if source is not None:
                    caches = getattr(source, "preview_caches", None)
                    if caches is None:
                        caches = source.preview_caches = {}
                    cache = caches.setdefault(width, PreviewCache())
                else:
                    cache = PreviewCache()
            data, encode_ms = await asyncio.to_thread(cache.encode, frame, width)
            metadata["encode_ms"] = encode_ms
            head = json.dumps(metadata, separators=(",", ":")).encode()
            await ws.send_bytes(struct.pack("!I", len(head)) + head + data)
            if last and last[:2] == key[:2]:
                metrics["skipped_frames"] += max(0, key[2] - last[2] - 1)
            metrics["encode_ms"] = encode_ms
            metrics["times"].append(time.monotonic())
            last, last_sent = key, time.monotonic()
    except (WebSocketDisconnect, TimeoutError, RuntimeError, ValueError):
        pass
    finally:
        runtime.preview.clients.pop(client_id, None)
