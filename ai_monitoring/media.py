"""Local video library; paths never become arbitrary network capture URLs."""

import json
import math
from pathlib import Path

import cv2
from fastapi import HTTPException

from .db import VideoAsset

VIDEO_EXTENSIONS = {".mp4", ".avi", ".mkv", ".mov", ".webm", ".m4v"}
MAX_UPLOAD = 2 * 1024**3


def local_video(value):
    path = Path(value)
    if not path.is_absolute() or value.startswith(("\\\\", "//")) or "://" in value:
        raise HTTPException(422, "Nhập đường dẫn tuyệt đối trên máy chạy server, không dùng URL hoặc đường dẫn mạng")
    path = path.resolve()
    if path.suffix.lower() not in VIDEO_EXTENSIONS or not path.is_file():
        raise HTTPException(422, "Không tìm thấy file video được hỗ trợ trên máy chạy server")
    return path


def inspect_video(path):
    cap = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
    try:
        fps, count = cap.get(cv2.CAP_PROP_FPS), cap.get(cv2.CAP_PROP_FRAME_COUNT)
        ok, frame = cap.read()
        if not cap.isOpened() or not ok or not math.isfinite(fps) or fps <= 0 or count <= 0:
            raise HTTPException(422, "Không giải mã được video hoặc không đọc được thời lượng/FPS")
        return dict(fps=round(fps, 3), duration=count / fps, width=frame.shape[1], height=frame.shape[0])
    finally:
        cap.release()


def asset_out(asset):
    return {key: getattr(asset, key) for key in ("id", "name", "duration", "fps", "width", "height", "uploaded")}


def file_config(camera, vault):
    return json.loads(vault.decrypt(camera.main_secret))


def capture_args(camera, db, vault, gateway=None):
    if gateway and (url := gateway.restream(camera)):
        return (url, "rtsp", False)
    if camera.source_kind != "file":
        return (vault.decrypt(camera.sub_secret or camera.main_secret), "rtsp", False)
    config = file_config(camera, vault)
    asset = db.get(VideoAsset, config["video_id"])
    if not asset:
        raise HTTPException(410, "File video không còn trong thư viện")
    return (vault.decrypt(asset.path_secret), "file", config["loop"])
