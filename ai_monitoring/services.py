import re

from sqlalchemy import false, select

from .db import Event


def event_query(user, filters):
    query = select(Event)
    if "_camera_scope" in filters:
        query = query.where(Event.camera_id.in_(filters["_camera_scope"]))
    if user.role != "admin" and user.scope != "all":
        query = query.where(Event.camera_id.in_(user.camera_ids))
    query = query.where(Event.is_test == bool(filters.get("is_test", False)))
    for field in ("camera_id", "module", "review"):
        if filters.get(field):
            query = query.where(getattr(Event, field) == filters[field])
    if filters.get("plate"):
        value = re.sub(r"[^A-Z0-9]", "", filters["plate"].upper())
        query = query.where(Event.plate.like("%" + value + "%")) if value else query.where(false())
    if filters.get("start") is not None:
        query = query.where(Event.start >= filters["start"])
    if filters.get("end") is not None:
        query = query.where(Event.start <= filters["end"])
    return query


def event_out(event):
    return {
        "id": event.id,
        "camera_id": event.camera_id,
        "camera_name": event.camera_name,
        "module": event.module,
        "event_type": event.event_type,
        "severity": event.severity,
        "start": event.start,
        "end": event.end,
        "is_test": event.is_test,
        "review": event.review,
        "plate": event.plate,
        "original_plate": event.original_plate,
        "note": event.note,
        "details": event.details,
        "clip_status": event.clip_status,
        "config_version": event.config_version,
        "reviewed_at": event.reviewed_at,
        "image_url": "/api/events/" + event.id + "/image" if event.image else None,
        "video_url": "/api/events/" + event.id + "/video" if event.clip_status == "ready" else None,
    }
