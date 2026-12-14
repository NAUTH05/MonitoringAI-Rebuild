import json
import time

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import delete, select

from ..db import Audit, Camera, CameraTombstone, ModuleConfig, VideoAsset, audit
from ..media import capture_args, file_config
from ..modules import REGISTRY
from ..schemas import CameraInput, CameraToggle, ModuleInput, PlaybackInput, ZoneUpdate
from ..security import allowed, check_camera, redacted_url, require_role
from ..video import demo_frame, jpeg
from .deps import current_user, session

router = APIRouter(prefix="/api")


def find_camera(db, user, camera_id):
    check_camera(user, camera_id)
    camera = db.get(Camera, camera_id)
    if not camera:
        raise HTTPException(404, "Không tìm thấy camera")
    return camera


def camera_out(camera, request):
    vault = request.app.state.vault
    file = file_config(camera, vault) if camera.source_kind == "file" else {}
    runtime = dict(request.app.state.runtime.status.get(camera.id, {"source": "pending", "modules": {}}))
    gateway = request.app.state.runtime.gateway
    if camera.enabled and camera.source_kind == "rtsp" and gateway.settings.gateway_enabled:
        runtime["gateway_error"] = gateway.issues.get(camera.id, "") or gateway.error
    if not camera.enabled:
        runtime["source"] = "disabled"
    if file:
        runtime["playback"] = request.app.state.runtime.hub.playback(camera.id)
        if camera.enabled and runtime["playback"]["state"] in {"paused", "ended"}:
            runtime["source"] = runtime["playback"]["state"]
    return {
        "id": camera.id,
        "name": camera.name,
        "area": camera.area,
        "source_kind": camera.source_kind,
        "enabled": camera.enabled,
        "fps": camera.fps,
        "priority": camera.priority,
        "main_display": "Video local" if file else redacted_url(vault.decrypt(camera.main_secret)),
        "sub_display": "" if file else redacted_url(vault.decrypt(camera.sub_secret)),
        "video_id": file.get("video_id", ""),
        "file_loop": file.get("loop", False),
        "has_main": bool(camera.main_secret),
        "has_sub": bool(camera.sub_secret),
        "zones": camera.zones,
        "version": camera.version,
        "runtime": runtime,
    }


def config_out(config, request):
    return {
        "module": config.module,
        "enabled": config.enabled,
        "test_mode": config.test_mode,
        "zone_ids": config.zone_ids,
        "schedule": config.schedule,
        "params": config.params,
        "version": config.version,
        "runtime": request.app.state.runtime.status.get(config.camera_id, {}).get("modules", {}).get(config.module),
    }


@router.get("/modules")
def modules(user=Depends(current_user)):
    return [rule.describe() for rule in REGISTRY.values()]


@router.get("/cameras")
def cameras(request: Request, user=Depends(current_user), db=Depends(session)):
    return [
        camera_out(c, request) for c in db.scalars(select(Camera).order_by(Camera.created_at)) if allowed(user, c.id)
    ]


@router.post("/cameras", status_code=201)
def add_camera(body: CameraInput, request: Request, user=Depends(current_user), db=Depends(session)):
    require_role(user, "admin")
    if db.get(Camera, body.id) or db.get(CameraTombstone, body.id):
        raise HTTPException(409, "Mã camera đã tồn tại hoặc đã được dùng trong lịch sử; hãy chọn mã mới")
    if body.source_kind == "rtsp" and not body.main_url:
        raise HTTPException(422, "Camera RTSP cần luồng chính")
    if body.source_kind == "file" and not db.get(VideoAsset, body.video_id):
        raise HTTPException(422, "Chọn video trong thư viện trước khi tạo nguồn")
    camera = Camera(
        id=body.id,
        name=body.name,
        area=body.area,
        source_kind=body.source_kind,
        enabled=body.enabled,
        fps=body.fps,
        priority=body.priority,
        main_secret=request.app.state.vault.encrypt(
            json.dumps({"video_id": body.video_id, "loop": body.file_loop})
            if body.source_kind == "file"
            else body.main_url
        ),
        sub_secret=request.app.state.vault.encrypt(body.sub_url),
    )
    db.add(camera)
    db.flush()
    for name, rule in REGISTRY.items():
        db.add(
            ModuleConfig(
                camera_id=camera.id,
                module=name,
                test_mode=camera.source_kind == "demo",
                params=rule.Params().model_dump(),
            )
        )
    audit(db, user, "camera_create", camera.id, source_kind=camera.source_kind)
    db.commit()
    if camera.source_kind == "rtsp":
        request.app.state.runtime.gateway.changed.set()
    return camera_out(camera, request)


@router.get("/cameras/{camera_id}")
def camera(camera_id: str, request: Request, user=Depends(current_user), db=Depends(session)):
    return camera_out(find_camera(db, user, camera_id), request)


@router.put("/cameras/{camera_id}")
def edit_camera(camera_id: str, body: CameraInput, request: Request, user=Depends(current_user), db=Depends(session)):
    require_role(user, "admin")
    with request.app.state.runtime.lock:
        result = update_camera(camera_id, body, request, user, db)
    request.app.state.runtime.gateway.changed.set()
    request.app.state.runtime.invalidate(camera_id)
    return result


def update_camera(camera_id, body, request, user, db):
    camera = find_camera(db, user, camera_id)
    if body.id != camera_id or body.expected_version != camera.version:
        raise HTTPException(409, "Camera đã thay đổi; tải lại trước khi lưu")
    if body.source_kind != camera.source_kind:
        raise HTTPException(422, "Không đổi loại nguồn của camera đã tạo")
    if camera.source_kind == "file":
        old = file_config(camera, request.app.state.vault)
        video_id = body.video_id or old["video_id"]
        if not db.get(VideoAsset, video_id):
            raise HTTPException(422, "Video không tồn tại trong thư viện")
        camera.main_secret = request.app.state.vault.encrypt(json.dumps({"video_id": video_id, "loop": body.file_loop}))
    elif body.main_url:
        camera.main_secret = request.app.state.vault.encrypt(body.main_url)
    if body.sub_url:
        camera.sub_secret = request.app.state.vault.encrypt(body.sub_url)
    for key in ("name", "area", "enabled", "fps", "priority"):
        setattr(camera, key, getattr(body, key))
    camera.version += 1
    db.flush()
    audit(db, user, "camera_update", camera.id, version=camera.version)
    db.commit()
    return camera_out(camera, request)


@router.patch("/cameras/{camera_id}/enabled")
def toggle(camera_id: str, body: CameraToggle, request: Request, user=Depends(current_user), db=Depends(session)):
    require_role(user, "admin")
    changed = False
    with request.app.state.runtime.lock:
        camera = find_camera(db, user, camera_id)
        if camera.version != body.expected_version:
            raise HTTPException(409, "Camera đã thay đổi; tải lại trước khi bật/tắt")
        if camera.enabled != body.enabled:
            camera.enabled = body.enabled
            camera.version += 1
            audit(db, user, "camera_enable" if body.enabled else "camera_disable", camera.id)
            db.commit()
            changed = True
    if changed:
        request.app.state.runtime.gateway.changed.set()
        request.app.state.runtime.invalidate(camera_id)
    return camera_out(camera, request)


@router.delete("/cameras/{camera_id}")
def remove(
    camera_id: str,
    request: Request,
    expected_version: int = Query(ge=1),
    user=Depends(current_user),
    db=Depends(session),
):
    require_role(user, "admin")
    with request.app.state.runtime.lock:
        camera = find_camera(db, user, camera_id)
        if camera.version != expected_version:
            raise HTTPException(409, "Camera đã thay đổi; tải lại trước khi xóa")
        db.add(CameraTombstone(id=camera.id, name=camera.name))
        db.execute(delete(ModuleConfig).where(ModuleConfig.camera_id == camera_id))
        db.delete(camera)
        audit(db, user, "camera_delete", camera_id, name=camera.name, history_preserved=True)
        db.commit()
    request.app.state.runtime.gateway.changed.set()
    request.app.state.runtime.invalidate(camera_id)
    return {"ok": True, "history_preserved": True}


@router.post("/cameras/{camera_id}/playback")
def playback(camera_id: str, body: PlaybackInput, request: Request, user=Depends(current_user), db=Depends(session)):
    require_role(user, "admin", "operator")
    runtime = request.app.state.runtime
    with runtime.lock:
        camera = find_camera(db, user, camera_id)
        if not camera.enabled or camera.source_kind != "file":
            raise HTTPException(409, "Chỉ điều khiển phát khi nguồn video file đang bật")
        runtime.hub.get(
            camera_id + ":analysis",
            *capture_args(camera, db, request.app.state.vault, request.app.state.runtime.gateway),
        )
        try:
            result = runtime.hub.playback(camera_id, body.action, body.position)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        if result["state"] == "idle":
            raise HTTPException(503, "Đã đạt giới hạn giải mã; tắt nguồn khác trước khi phát video")
        runtime.rules.clear_camera(camera_id)
        runtime.finish_events(camera_id, time.time())
        runtime.overlay.pop(camera_id, None)
        runtime.trackers.pop(camera_id, None)
        runtime.cadence.pop(camera_id, None)
        runtime.status.get(camera_id, {}).pop("cadence", None)
        runtime.clips.flush(camera_id=camera_id)
        audit(db, user, "video_" + body.action, camera_id)
        return result


@router.put("/cameras/{camera_id}/zones")
def zones(camera_id: str, body: ZoneUpdate, request: Request, user=Depends(current_user), db=Depends(session)):
    require_role(user, "admin")
    camera = find_camera(db, user, camera_id)
    if body.expected_version != camera.version:
        raise HTTPException(409, "Cấu hình đã thay đổi; tải lại vùng trước khi lưu")
    proposed = {z.id: z for z in body.zones}
    for config in db.scalars(
        select(ModuleConfig).where(ModuleConfig.camera_id == camera_id, ModuleConfig.enabled.is_(True))
    ):
        if any(
            zid not in proposed or proposed[zid].kind not in REGISTRY[config.module].kinds for zid in config.zone_ids
        ):
            raise HTTPException(409, "Vùng đang được module sử dụng; tắt hoặc đổi phạm vi module trước")
    old = camera.zones
    camera.zones = [z.model_dump() for z in body.zones]
    camera.version += 1
    db.flush()
    audit(db, user, "zones_update", camera.id, old=old, new=camera.zones, version=camera.version)
    return camera_out(camera, request)


@router.get("/cameras/{camera_id}/modules")
def configs(camera_id: str, request: Request, user=Depends(current_user), db=Depends(session)):
    find_camera(db, user, camera_id)
    return [
        config_out(c, request)
        for c in db.scalars(
            select(ModuleConfig).where(ModuleConfig.camera_id == camera_id).order_by(ModuleConfig.module)
        )
    ]


@router.put("/cameras/{camera_id}/modules/{name}")
def save_module(
    camera_id: str, name: str, body: ModuleInput, request: Request, user=Depends(current_user), db=Depends(session)
):
    require_role(user, "admin")
    camera = find_camera(db, user, camera_id)
    if name not in REGISTRY:
        raise HTTPException(404, "Module không tồn tại")
    config = db.get(ModuleConfig, (camera_id, name))
    if not config or body.expected_version != config.version:
        raise HTTPException(409, "Module đã thay đổi; tải lại cấu hình")
    rule = REGISTRY[name]
    try:
        params = rule.Params(**body.params).model_dump()
    except ValueError:
        raise HTTPException(422, "Tham số module không hợp lệ") from None
    zones_by_id = {z["id"]: z for z in camera.zones}
    if body.enabled and (
        not body.zone_ids
        or any(z not in zones_by_id or zones_by_id[z]["kind"] not in rule.kinds for z in body.zone_ids)
    ):
        raise HTTPException(422, "Chọn rõ vùng đúng loại trước khi bật module")
    if camera.source_kind == "demo" and body.enabled and not body.test_mode:
        raise HTTPException(422, "Camera mô phỏng chỉ được chạy thử")
    old = {
        "enabled": config.enabled,
        "test_mode": config.test_mode,
        "params": config.params,
        "zone_ids": config.zone_ids,
        "schedule": config.schedule,
        "version": config.version,
    }
    config.enabled, config.test_mode = body.enabled, body.test_mode
    config.zone_ids, config.schedule, config.params = body.zone_ids, [s.model_dump() for s in body.schedule], params
    config.version += 1
    db.flush()
    audit(
        db,
        user,
        "module_update",
        camera.id,
        module=name,
        old=old,
        new={**body.model_dump(exclude={"expected_version"}), "params": params},
        version=config.version,
    )
    # No fabricated ACK. Runtime publishes applied_version only after loading and validating.
    return config_out(config, request)


@router.get("/cameras/{camera_id}/history")
def history(camera_id: str, user=Depends(current_user), db=Depends(session)):
    require_role(user, "admin")
    find_camera(db, user, camera_id)
    return [
        {"id": a.id, "action": a.action, "at": a.at, "data": a.data}
        for a in db.scalars(select(Audit).where(Audit.target == camera_id).order_by(Audit.at.desc()).limit(100))
    ]


@router.get("/cameras/{camera_id}/snapshot")
def snapshot(camera_id: str, request: Request, user=Depends(current_user), db=Depends(session)):
    return snapshot_frame(camera_id, request, user, db)


def snapshot_frame(camera_id, request, user, db):
    camera = find_camera(db, user, camera_id)
    if not camera.enabled:
        raise HTTPException(409, "Camera đã tắt")
    runtime = request.app.state.runtime
    try:
        if camera.source_kind == "demo":
            frame, _ = demo_frame(time.time())
        else:
            if runtime.gateway.pending(camera):
                raise HTTPException(503, "Đang đăng ký luồng camera. Hãy thử lại sau ít giây.")
            args = capture_args(camera, db, request.app.state.vault, runtime.gateway)
            if not args[0]:
                raise HTTPException(503, "Camera chưa có nguồn video")
            version = camera.version
            # Release the DB connection while a cold stream waits for its first keyframe.
            db.close()
            frame, error = runtime.hub.snapshot(camera_id + ":analysis", *args)
            if frame is None:
                raise HTTPException(503, error)
            current = find_camera(db, current_user(request, db), camera_id)
            if not current.enabled or current.version != version:
                raise HTTPException(409, "Cấu hình camera vừa thay đổi. Hãy tải lại ảnh.")
        data = jpeg(frame)
        if not data:
            raise ValueError
    except HTTPException:
        raise
    except TimeoutError:
        raise HTTPException(504, "Quá thời gian chờ ảnh từ camera. Hãy kiểm tra kết nối và thử lại.") from None
    except ConnectionError:
        raise HTTPException(502, "Không đọc được video. Hãy kiểm tra nguồn và kết nối camera.") from None
    except Exception:
        raise HTTPException(500, "Không thể tạo ảnh nền camera") from None
    return Response(
        data,
        media_type="image/jpeg",
        headers={
            "Cache-Control": "no-store",
            "X-Frame-Timestamp": str(frame.timestamp),
            "X-Frame-Sequence": str(frame.sequence),
            "X-Frame-Generation": str(frame.generation),
        },
    )


@router.post("/cameras/{camera_id}/probe")
def probe(camera_id: str, request: Request, user=Depends(current_user), db=Depends(session)):
    require_role(user, "admin")
    return probe_source(camera_id, request, user, db)


def probe_source(camera_id, request, user, db):
    camera = find_camera(db, user, camera_id)
    if not camera.enabled:
        raise HTTPException(409, "Camera đã tắt")
    if camera.source_kind == "demo":
        return {"state": "simulated", "message": "Nguồn mô phỏng; không phải kiểm tra camera thật"}
    frame, error = request.app.state.runtime.hub.get(
        camera_id + ":analysis", *capture_args(camera, db, request.app.state.vault, request.app.state.runtime.gateway)
    )
    return {
        "state": "online" if frame else "connecting",
        "message": error,
        "width": frame.image.shape[1] if frame else None,
        "height": frame.image.shape[0] if frame else None,
    }
