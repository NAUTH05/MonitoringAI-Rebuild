import time
from collections import Counter
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from ..db import Camera, CameraTombstone, Event, EvidenceClip, ExportJob, Receipt, audit
from ..evidence import evidence_path
from ..schemas import ExportInput, ReviewInput
from ..security import allowed, check_camera, require_role
from ..services import event_out, event_query
from .deps import current_user, session

router = APIRouter(prefix="/api")


def filters(camera_id=None, module=None, review=None, plate=None, is_test=False, start=None, end=None):
    return dict(camera_id=camera_id, module=module, review=review, plate=plate, is_test=is_test, start=start, end=end)


def find_event(db, user, event_id):
    event = db.get(Event, event_id)
    if not event:
        raise HTTPException(404, "Không tìm thấy sự kiện")
    check_camera(user, event.camera_id)
    return event


@router.get("/events")
def events(
    camera_id: str | None = None,
    module: str | None = None,
    review: str | None = None,
    plate: str | None = None,
    is_test: bool = False,
    start: float | None = None,
    end: float | None = None,
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    user=Depends(current_user),
    db=Depends(session),
):
    query = event_query(user, filters(camera_id, module, review, plate, is_test, start, end))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(query.order_by(Event.start.desc(), Event.id).offset((page - 1) * size).limit(size))
    return {"items": [event_out(e) for e in rows], "total": total, "page": page, "size": size}


@router.get("/events/{event_id}")
def detail(event_id: str, user=Depends(current_user), db=Depends(session)):
    result = event_out(find_event(db, user, event_id))
    clip = db.get(EvidenceClip, event_id)
    result["clip"] = {"partial": clip.partial, "seconds": clip.seconds, "error": clip.error} if clip else None
    return result


@router.get("/events/{event_id}/video")
def video(event_id: str, request: Request, user=Depends(current_user), db=Depends(session)):
    event = find_event(db, user, event_id)
    clip = db.get(EvidenceClip, event.id)
    if event.clip_status != "ready" or not clip:
        raise HTTPException(409, "Clip chưa sẵn sàng")
    try:
        path = evidence_path(request.app.state.settings.data_dir / "evidence", clip.path, 45 * 1024**2)
    except ValueError:
        raise HTTPException(410, "Clip bằng chứng không còn khả dụng") from None
    return FileResponse(path, media_type="video/mp4", headers={"Cache-Control": "private, no-store"})


@router.post("/events/{event_id}/read")
def mark_read(event_id: str, user=Depends(current_user), db=Depends(session)):
    find_event(db, user, event_id)
    if not db.get(Receipt, (user.id, event_id)):
        db.add(Receipt(user_id=user.id, event_id=event_id))
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
    return {"ok": True}


@router.patch("/events/{event_id}")
def review_event(event_id: str, body: ReviewInput, user=Depends(current_user), db=Depends(session)):
    require_role(user, "admin", "operator")
    event = find_event(db, user, event_id)
    changes = body.model_dump(exclude_none=True)
    old = {key: getattr(event, key) for key in changes}
    for key, value in changes.items():
        setattr(event, key, value)
    event.reviewed_at, event.reviewed_by = time.time(), user.id
    audit(db, user, "event_review", event.id, old=old, new=changes)
    return event_out(event)


@router.get("/events/{event_id}/image")
def evidence(event_id: str, request: Request, user=Depends(current_user), db=Depends(session)):
    event = find_event(db, user, event_id)
    if not event.image:
        raise HTTPException(404, "Sự kiện không có ảnh bằng chứng")
    root = request.app.state.settings.data_dir / "evidence"
    filename = (root / event.image).resolve()
    if filename.parent != root.resolve() or not filename.is_file():
        raise HTTPException(410, "Ảnh bằng chứng không còn khả dụng")
    return FileResponse(filename, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})


@router.get("/reports/summary")
def summary(
    camera_id: str | None = None,
    module: str | None = None,
    review: str | None = None,
    plate: str | None = None,
    is_test: bool = False,
    start: float | None = None,
    end: float | None = None,
    user=Depends(current_user),
    db=Depends(session),
):
    query = event_query(user, filters(camera_id, module, review, plate, is_test, start, end))
    by_module, by_review, by_day, by_label = Counter(), Counter(), Counter(), Counter()
    total, unread = 0, 0
    for event in db.scalars(query.execution_options(yield_per=500)):
        total += 1
        by_module[event.module] += 1
        if event.module == "object_detection" and event.details.get("label"):
            by_label[event.details["label"]] += 1
        by_review[event.review] += 1
        day = datetime.fromtimestamp(event.start, timezone(timedelta(hours=7))).strftime("%Y-%m-%d")
        by_day[day] += 1
    unread_query = query.where(
        ~select(Receipt.event_id).where(Receipt.user_id == user.id, Receipt.event_id == Event.id).exists()
    )
    unread = db.scalar(select(func.count()).select_from(unread_query.subquery()))
    denominator = by_review["confirmed"] + by_review["false_positive"]
    return {
        "total": total,
        "unread": unread,
        "by_module": dict(by_module),
        "by_label": dict(by_label),
        "by_review": dict(by_review),
        "by_day": dict(by_day),
        "reviewed": denominator,
        "false_positive_rate": by_review["false_positive"] / denominator if denominator else None,
        "is_test": is_test,
        "coverage_note": "Chưa đo độ bao phủ camera; không suy ra không có vi phạm khi thiếu dữ liệu.",
    }


@router.post("/reports/exports", status_code=202)
def export(body: ExportInput, user=Depends(current_user), db=Depends(session)):
    require_role(user, "admin", "operator")
    scope = [c.id for c in [*db.scalars(select(Camera)), *db.scalars(select(CameraTombstone))] if allowed(user, c.id)]
    if body.camera_id:
        check_camera(user, body.camera_id)
        scope = [body.camera_id]
    job = ExportJob(user_id=user.id, filters={**body.model_dump(), "_camera_scope": scope})
    db.add(job)
    db.flush()
    audit(db, user, "export_create", job.id, filters=body.model_dump())
    return {"id": job.id, "status": job.status}


@router.get("/reports/exports")
def exports(user=Depends(current_user), db=Depends(session)):
    return [
        {
            "id": j.id,
            "status": j.status,
            "created": j.created,
            "error": j.error,
            "is_test": j.filters.get("is_test", False),
        }
        for j in db.scalars(
            select(ExportJob).where(ExportJob.user_id == user.id).order_by(ExportJob.created.desc()).limit(30)
        )
    ]


@router.get("/reports/exports/{job_id}/download")
def download(job_id: str, request: Request, user=Depends(current_user), db=Depends(session)):
    require_role(user, "admin", "operator")
    job = db.get(ExportJob, job_id)
    if not job or job.user_id != user.id:
        raise HTTPException(404, "Không tìm thấy tệp xuất")
    if any(not allowed(user, cid) for cid in job.filters.get("_camera_scope", [])):
        raise HTTPException(403, "Quyền camera đã thay đổi; cần tạo báo cáo mới")
    if job.status != "done":
        raise HTTPException(409, "Tệp chưa sẵn sàng")
    filename = request.app.state.runtime.export_dir / (job.id + ".csv")
    if not filename.is_file():
        raise HTTPException(410, "Tệp đã hết hạn hoặc bị xóa")
    return FileResponse(filename, filename="ai-monitoring-" + job.id[:8] + ".csv", media_type="text/csv")
