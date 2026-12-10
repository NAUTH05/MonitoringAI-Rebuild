import time
import uuid
from contextlib import contextmanager

from sqlalchemy import JSON, Boolean, Float, Integer, String, UniqueConstraint, create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


def uid():
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String(256))
    role: Mapped[str] = mapped_column(String(16), default="admin")
    scope: Mapped[str] = mapped_column(String(16), default="selected")
    camera_ids: Mapped[list] = mapped_column(JSON, default=list)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    preferences: Mapped[dict] = mapped_column(JSON, default=dict)


class LoginSession(Base):
    __tablename__ = "sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    csrf: Mapped[str] = mapped_column(String(64))
    expires: Mapped[float] = mapped_column(Float)


class Camera(Base):
    __tablename__ = "cameras"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    area: Mapped[str] = mapped_column(String(120), default="")
    source_kind: Mapped[str] = mapped_column(String(16), default="rtsp")
    main_secret: Mapped[str] = mapped_column(String(4096), default="")
    sub_secret: Mapped[str] = mapped_column(String(4096), default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    fps: Mapped[float] = mapped_column(Float, default=0)
    priority: Mapped[int] = mapped_column(Integer, default=1)
    zones: Mapped[list] = mapped_column(JSON, default=list)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)
    __mapper_args__ = {"version_id_col": version, "version_id_generator": False}


class ModuleConfig(Base):
    __tablename__ = "module_configs"
    camera_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    module: Mapped[str] = mapped_column(String(32), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    test_mode: Mapped[bool] = mapped_column(Boolean, default=True)
    zone_ids: Mapped[list] = mapped_column(JSON, default=list)
    schedule: Mapped[list] = mapped_column(JSON, default=list)
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    version: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": version, "version_id_generator": False}


class Event(Base):
    __tablename__ = "events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    dedup_key: Mapped[str] = mapped_column(String(256), unique=True)
    camera_id: Mapped[str] = mapped_column(String(64), index=True)
    camera_name: Mapped[str] = mapped_column(String(120))
    module: Mapped[str] = mapped_column(String(32), index=True)
    event_type: Mapped[str] = mapped_column(String(64))
    severity: Mapped[str] = mapped_column(String(16), default="medium")
    start: Mapped[float] = mapped_column(Float, index=True)
    end: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_test: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    review: Mapped[str] = mapped_column(String(32), default="new")
    plate: Mapped[str] = mapped_column(String(32), default="", index=True)
    original_plate: Mapped[str] = mapped_column(String(32), default="")
    note: Mapped[str] = mapped_column(String(2000), default="")
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    image: Mapped[str] = mapped_column(String(200), default="")
    clip_status: Mapped[str] = mapped_column(String(32), default="not_configured")
    config_version: Mapped[int] = mapped_column(Integer)
    reviewed_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    reviewed_at: Mapped[float | None] = mapped_column(Float, nullable=True)


class Audit(Base):
    __tablename__ = "audit"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(String(36))
    action: Mapped[str] = mapped_column(String(64))
    target: Mapped[str] = mapped_column(String(128), index=True)
    at: Mapped[float] = mapped_column(Float, default=time.time)
    data: Mapped[dict] = mapped_column(JSON, default=dict)


class Migration(Base):
    __tablename__ = "schema_migrations"
    name: Mapped[str] = mapped_column(String(100), primary_key=True)
    applied_at: Mapped[float] = mapped_column(Float, default=time.time)


class Receipt(Base):
    __tablename__ = "event_receipts"
    user_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    event_id: Mapped[str] = mapped_column(String(36), primary_key=True)


class ExportJob(Base):
    __tablename__ = "export_jobs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    filters: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    created: Mapped[float] = mapped_column(Float, default=time.time)
    error: Mapped[str] = mapped_column(String(256), default="")


class CameraTombstone(Base):
    __tablename__ = "removed_cameras"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    removed_at: Mapped[float] = mapped_column(Float, default=time.time)


class VideoAsset(Base):
    __tablename__ = "video_assets"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    name: Mapped[str] = mapped_column(String(256))
    path_secret: Mapped[str] = mapped_column(String(6000))
    duration: Mapped[float] = mapped_column(Float)
    fps: Mapped[float] = mapped_column(Float)
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    uploaded: Mapped[bool] = mapped_column(Boolean, default=False)


class EvidenceClip(Base):
    __tablename__ = "evidence_clips"
    event_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    path: Mapped[str] = mapped_column(String(200), default="")
    error: Mapped[str] = mapped_column(String(256), default="")
    partial: Mapped[bool] = mapped_column(Boolean, default=False)
    seconds: Mapped[float] = mapped_column(Float, default=0)


class TelegramBot(Base):
    __tablename__ = "telegram_bots"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    name: Mapped[str] = mapped_column(String(100))
    token_secret: Mapped[str] = mapped_column(String(2000))
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    username: Mapped[str] = mapped_column(String(100), default="")
    chat_ids: Mapped[list] = mapped_column(JSON, default=list)
    scope: Mapped[str] = mapped_column(String(16), default="selected")
    camera_ids: Mapped[list] = mapped_column(JSON, default=list)
    modules: Mapped[list] = mapped_column(JSON, default=list)
    min_severity: Mapped[str] = mapped_column(String(16), default="high")
    cooldown: Mapped[int] = mapped_column(Integer, default=30)
    error: Mapped[str] = mapped_column(String(256), default="")


class TelegramDelivery(Base):
    __tablename__ = "telegram_deliveries"
    __table_args__ = (UniqueConstraint("bot_id", "event_id", "chat_id"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    bot_id: Mapped[str] = mapped_column(String(36), index=True)
    event_id: Mapped[str] = mapped_column(String(36), index=True)
    chat_id: Mapped[str] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(24), default="pending", index=True)
    photo_status: Mapped[str] = mapped_column(String(24), default="pending")
    video_status: Mapped[str] = mapped_column(String(24), default="pending")
    photo_id: Mapped[str] = mapped_column(String(32), default="")
    video_id: Mapped[str] = mapped_column(String(32), default="")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_at: Mapped[float] = mapped_column(Float, default=time.time)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)
    error: Mapped[str] = mapped_column(String(256), default="")
    photo_sent_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    video_sent_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    photo_request_started_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    video_request_started_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    photo_request_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    video_request_ms: Mapped[float | None] = mapped_column(Float, nullable=True)


class Database:
    def __init__(self, url: str):
        options = {"check_same_thread": False, "timeout": 15} if url.startswith("sqlite") else {}
        self.engine = create_engine(url, connect_args=options, pool_pre_ping=True)
        if url.startswith("sqlite"):

            @event.listens_for(self.engine, "connect")
            def pragmas(connection, _):
                connection.execute("PRAGMA journal_mode=WAL")
                connection.execute("PRAGMA foreign_keys=ON")

        Base.metadata.create_all(self.engine)
        # Additive migration: historical sends have unknown timestamps, never backfilled.
        existing = {c["name"] for c in inspect(self.engine).get_columns("telegram_deliveries")}
        with self.engine.begin() as connection:
            for name in (
                "photo_sent_at",
                "video_sent_at",
                "photo_request_started_at",
                "video_request_started_at",
                "photo_request_ms",
                "video_request_ms",
            ):
                if name not in existing:
                    connection.execute(text(f"ALTER TABLE telegram_deliveries ADD COLUMN {name} FLOAT"))
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)

    def migrate_source_policy(self):
        """One-time requested policy change; retain historical event classifications."""
        from sqlalchemy import inspect, select, text

        if self.engine.dialect.name == "postgresql":
            column = next(c for c in inspect(self.engine).get_columns("cameras") if c["name"] == "fps")
            if isinstance(column["type"], Integer):
                with self.engine.begin() as connection:
                    connection.execute(text("ALTER TABLE cameras ALTER COLUMN fps TYPE DOUBLE PRECISION"))
        with self.session() as db:
            name = "2026-12-source-cadence-file-production-v1"
            if db.get(Migration, name):
                return
            for camera in db.scalars(select(Camera)):
                if camera.source_kind == "demo":
                    continue
                old_fps = camera.fps
                camera.fps = 0
                camera.version += 1
                for config in db.scalars(select(ModuleConfig).where(ModuleConfig.camera_id == camera.id)):
                    if camera.source_kind == "file" and config.test_mode:
                        config.test_mode = False
                        config.version += 1
                db.add(
                    Audit(
                        user_id="system",
                        action="source_policy_migration",
                        target=camera.id,
                        data={
                            "old_fps": old_fps,
                            "fps": 0,
                            "file_production": camera.source_kind == "file",
                            "historical_events_preserved": True,
                        },
                    )
                )
            db.add(Migration(name=name))

    @contextmanager
    def session(self):
        with self.sessions() as session:
            try:
                yield session
                session.commit()
            except Exception:
                session.rollback()
                raise


def audit(db, user, action, target, **data):
    db.add(Audit(user_id=user.id, action=action, target=target, data=data))
