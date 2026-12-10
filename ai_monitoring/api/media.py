import shutil
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from ..db import VideoAsset, audit, uid
from ..media import MAX_UPLOAD, VIDEO_EXTENSIONS, asset_out, inspect_video, local_video
from ..schemas import VideoImport
from ..security import require_role
from .deps import current_user, session

router = APIRouter(prefix="/api/video-files")


@router.get("")
def library(user=Depends(current_user), db=Depends(session)):
    require_role(user, "admin")
    return [asset_out(a) for a in db.scalars(select(VideoAsset).order_by(VideoAsset.name))]


@router.post("/import", status_code=201)
def import_video(body: VideoImport, request: Request, user=Depends(current_user), db=Depends(session)):
    require_role(user, "admin")
    path = local_video(body.path.strip().strip('"'))
    asset = VideoAsset(name=path.name, path_secret=request.app.state.vault.encrypt(str(path)), **inspect_video(path))
    db.add(asset)
    db.flush()
    audit(db, user, "video_import", asset.id, name=asset.name)
    return asset_out(asset)


@router.post("/upload", status_code=201)
async def upload_video(
    request: Request, name: str = Query(max_length=256), user=Depends(current_user), db=Depends(session)
):
    require_role(user, "admin")
    suffix = Path(name).suffix.lower()
    if suffix not in VIDEO_EXTENSIONS:
        raise HTTPException(422, "Chọn file MP4, AVI, MKV, MOV, WEBM hoặc M4V")
    directory = request.app.state.settings.data_dir / "videos"
    directory.mkdir(exist_ok=True)
    destination = directory / (uid() + suffix)
    size = 0
    try:
        with destination.open("wb") as stream:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_UPLOAD:
                    raise HTTPException(413, "File vượt giới hạn tải lên 2 GB; hãy nhập đường dẫn local")
                if shutil.disk_usage(directory).free < len(chunk) + 256 * 1024**2:
                    raise HTTPException(507, "Không đủ dung lượng lưu video")
                await run_in_threadpool(stream.write, chunk)
        info = await run_in_threadpool(inspect_video, destination)
        asset = VideoAsset(
            name=Path(name).name, path_secret=request.app.state.vault.encrypt(str(destination)), uploaded=True, **info
        )
        db.add(asset)
        db.flush()
        audit(db, user, "video_upload", asset.id, name=asset.name, bytes=size)
        db.commit()
        return asset_out(asset)
    except BaseException:
        destination.unlink(missing_ok=True)
        raise
