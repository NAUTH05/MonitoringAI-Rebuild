"""Durable Telegram evidence delivery; no tokens/remote error descriptions in logs."""

import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from sqlalchemy import select

from .db import Camera, Event, EvidenceClip, TelegramBot, TelegramDelivery
from .evidence import evidence_path

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
LEVELS = {"low": 0, "medium": 1, "high": 2, "critical": 3}


class TelegramError(Exception):
    def __init__(self, message, retry=0, invalid=False, permanent=False, uncertain=False):
        self.uncertain = uncertain
        super().__init__(message)
        self.retry, self.invalid, self.permanent = retry, invalid, permanent


class TelegramClient:
    def __init__(self, client=None):
        self.http = client or httpx.Client(timeout=httpx.Timeout(30, connect=8), follow_redirects=False)

    def call(self, token, method, data=None, files=None):
        try:
            response = self.http.post(
                "https://api.telegram.org/bot" + token + "/" + method, data=data or {}, files=files
            )
            payload = response.json()
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
            raise TelegramError("Không kết nối được với Telegram", retry=10) from None
        except (httpx.HTTPError, ValueError):
            raise TelegramError("Không biết Telegram đã nhận tin hay chưa", uncertain=True) from None
        if not isinstance(payload, dict):
            raise TelegramError("Phản hồi Telegram không đúng định dạng", uncertain=True)
        if not payload.get("ok"):
            code = payload.get("error_code", response.status_code)
            if not isinstance(code, int):
                code = response.status_code
            if code == 429:
                parameters = payload.get("parameters", {})
                retry_after = parameters.get("retry_after", 30) if isinstance(parameters, dict) else 30
                retry = max(1, min(86400, retry_after if isinstance(retry_after, int) else 30))
                raise TelegramError("Telegram giới hạn tốc độ; đang chờ gửi lại", retry=retry)
            raise TelegramError(
                "Telegram từ chối yêu cầu (" + str(code) + ")",
                invalid=code == 401,
                permanent=400 <= code < 500,
                uncertain=not 400 <= code < 500,
            )
        result = payload.get("result")
        if not isinstance(result, dict) or (
            method != "getMe" and (type(result.get("message_id")) is not int or result["message_id"] <= 0)
        ):
            raise TelegramError("Telegram chưa xác nhận ID tin nhắn", uncertain=True)
        return result

    def close(self):
        self.http.close()


def enqueue(db, event):
    if event.is_test:
        return
    for bot in db.scalars(select(TelegramBot).where(TelegramBot.enabled.is_(True), TelegramBot.verified.is_(True))):
        if (
            (bot.scope != "all" and event.camera_id not in bot.camera_ids)
            or event.module not in bot.modules
            or LEVELS.get(event.severity, 0) < LEVELS[bot.min_severity]
        ):
            continue
        for chat_id in bot.chat_ids:
            existing = db.scalar(
                select(TelegramDelivery.id).where(
                    TelegramDelivery.bot_id == bot.id,
                    TelegramDelivery.event_id == event.id,
                    TelegramDelivery.chat_id == chat_id,
                )
            )
            if existing:
                continue
            recent = db.scalar(
                select(TelegramDelivery.id)
                .join(Event, TelegramDelivery.event_id == Event.id)
                .where(
                    TelegramDelivery.bot_id == bot.id,
                    TelegramDelivery.chat_id == chat_id,
                    Event.camera_id == event.camera_id,
                    Event.module == event.module,
                    TelegramDelivery.status != "skipped",
                    TelegramDelivery.created_at > time.time() - bot.cooldown,
                )
                .limit(1)
            )
            queued = db.scalar(
                select(TelegramDelivery.id)
                .where(TelegramDelivery.status.in_(["pending", "retry", "sending", "waiting_video"]))
                .offset(999)
                .limit(1)
            )
            db.add(
                TelegramDelivery(
                    bot_id=bot.id,
                    event_id=event.id,
                    chat_id=chat_id,
                    status="skipped" if recent else "failed" if queued else "pending",
                    error="Trong thời gian chống lặp" if recent else "Hàng đợi đầy" if queued else "",
                )
            )


def bot_out(bot):
    return {
        **{
            key: getattr(bot, key)
            for key in (
                "id",
                "name",
                "enabled",
                "verified",
                "username",
                "chat_ids",
                "scope",
                "camera_ids",
                "modules",
                "min_severity",
                "cooldown",
                "error",
            )
        },
        "has_token": bool(bot.token_secret),
    }


class TelegramDispatcher:
    def __init__(self, db, vault, directory, client=None):
        self.db, self.vault, self.directory = db, vault, directory
        self.client = client or TelegramClient()
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True, name="telegram-worker")

    def start(self):
        with self.db.session() as db:
            for delivery in db.scalars(select(TelegramDelivery).where(TelegramDelivery.status == "sending")):
                delivery.status = "unknown"
                if delivery.photo_id:
                    delivery.video_status = "unknown"
                elif delivery.photo_status != "failed":
                    delivery.photo_status = "unknown"
                delivery.error = "Server dừng khi đang gửi. Kiểm tra Telegram trước khi gửi lại."
        self.thread.start()

    def run(self):
        while not self.stop.is_set():
            try:
                self.step()
            except Exception:
                # Avoid logging HTTP exception URLs containing the bot token.
                logging.getLogger(__name__).warning("Hàng đợi Telegram gặp lỗi nội bộ; sẽ thử chu kỳ sau")
            self.stop.wait(1.1)

    def step(self, now=None):
        now = now or time.time()
        with self.db.session() as db:
            delivery = db.scalar(
                select(TelegramDelivery)
                .where(
                    TelegramDelivery.status.in_(["pending", "retry", "waiting_video"]), TelegramDelivery.next_at <= now
                )
                .order_by(TelegramDelivery.next_at)
                .limit(1)
            )
            if not delivery:
                return
            bot, event = db.get(TelegramBot, delivery.bot_id), db.get(Event, delivery.event_id)
            camera = db.get(Camera, event.camera_id) if event else None
            if (
                not bot
                or not bot.enabled
                or not bot.verified
                or not event
                or event.is_test
                or not camera
                or not camera.enabled
                or delivery.chat_id not in bot.chat_ids
                or (bot.scope != "all" and event.camera_id not in bot.camera_ids)
                or event.module not in bot.modules
                or LEVELS.get(event.severity, 0) < LEVELS[bot.min_severity]
            ):
                delivery.status, delivery.error = "skipped", "Đích gửi hoặc camera không còn hoạt động/được phép"
                return
            clip = db.get(EvidenceClip, event.id)
            if delivery.photo_id and event.clip_status in {"pending", "encoding"} and now - delivery.created_at < 90:
                delivery.status, delivery.next_at = "waiting_video", now + 2
                return
            delivery.status = "sending"
            delivery.attempts += 1
            delivery_id, token = delivery.id, self.vault.decrypt(bot.token_secret)
        phase = "video" if delivery.photo_id else "text" if delivery.photo_status == "failed" else "photo"
        try:
            stamp = datetime.fromtimestamp(event.start, timezone(timedelta(hours=7))).strftime(
                "%d/%m/%Y %H:%M:%S UTC+7"
            )
            caption = f"Cảnh báo {event.module} · {event.severity}\n{event.camera_name}\n{stamp}\nBiển số: {event.plate or '—'}\nID: {event.id}"
            if phase == "photo":
                name = event.image or ""
                if name and (
                    Path(name).name != name or (self.directory / name).resolve().parent != self.directory.resolve()
                ):
                    raise ValueError("Đường dẫn ảnh không hợp lệ")
                try:
                    path = evidence_path(self.directory, name, 10 * 1024**2)
                    content = path.read_bytes()
                    if not content.startswith(b"\xff\xd8\xff") or not content.endswith(b"\xff\xd9"):
                        phase = "text"
                except (OSError, ValueError):
                    phase = "text"
            if phase == "text":
                with self.db.session() as db:
                    saved = db.get(TelegramDelivery, delivery_id)
                    saved.photo_status, saved.video_status = "failed", "not_requested"
                self.client.call(
                    token, "sendMessage", {"chat_id": delivery.chat_id, "text": caption + "\nKhông có ảnh hợp lệ."}
                )
                with self.db.session() as db:
                    saved = db.get(TelegramDelivery, delivery_id)
                    saved.status, saved.error = "text_only", "Đã gửi văn bản. Không có ảnh hợp lệ."
                return
            if phase == "photo":
                request_epoch, request_clock = time.time(), time.perf_counter()
                result = self.client.call(
                    token,
                    "sendPhoto",
                    {"chat_id": delivery.chat_id, "caption": caption[:1000]},
                    {"photo": (path.name, content, "image/jpeg")},
                )
            else:
                if event.clip_status != "ready" or not clip or not clip.path:
                    raise ValueError("Clip bằng chứng không khả dụng")
                path = evidence_path(self.directory, clip.path, 45 * 1024**2)
                content = path.read_bytes()
                if content[4:8] != b"ftyp":
                    raise ValueError("Clip MP4 không hợp lệ")
                fps = event.details.get("clip_fps", 2)
                note = f"\nClip lấy mẫu {fps} FPS, không âm thanh" + (
                    "; thiếu một phần ngữ cảnh" if clip.partial else ""
                )
                request_epoch, request_clock = time.time(), time.perf_counter()
                result = self.client.call(
                    token,
                    "sendVideo",
                    {"chat_id": delivery.chat_id, "caption": (caption + note)[:1000], "supports_streaming": "true"},
                    {"video": (path.name, content, "video/mp4")},
                )
            ack_epoch, request_ms = time.time(), (time.perf_counter() - request_clock) * 1000
            with self.db.session() as db:
                saved = db.get(TelegramDelivery, delivery_id)
                setattr(saved, phase + "_sent_at", ack_epoch)
                setattr(saved, phase + "_request_started_at", request_epoch)
                setattr(saved, phase + "_request_ms", request_ms)
                setattr(saved, phase + "_id", str(result["message_id"]))
                setattr(saved, phase + "_status", "sent")
                saved.attempts, saved.error = 0, ""
                saved.status, saved.next_at = ("waiting_video" if phase == "photo" else "sent"), now + 2
        except (TelegramError, ValueError, OSError) as error:
            with self.db.session() as db:
                saved = db.get(TelegramDelivery, delivery_id)
                uncertain = isinstance(error, TelegramError) and error.uncertain
                retryable = (
                    isinstance(error, TelegramError) and not error.permanent and not uncertain and saved.attempts < 3
                )
                saved.error = (
                    str(error) if isinstance(error, (TelegramError, ValueError)) else "Không đọc được tệp bằng chứng"
                )
                saved.next_at = now + (error.retry if isinstance(error, TelegramError) and error.retry else 10)
                saved.status = (
                    "unknown" if uncertain else "retry" if retryable else "partial" if saved.photo_id else "failed"
                )
                if phase != "text":
                    setattr(saved, phase + "_status", "unknown" if uncertain else "retry" if retryable else "failed")
                if isinstance(error, TelegramError) and error.invalid:
                    bot = db.get(TelegramBot, saved.bot_id)
                    if bot:
                        bot.enabled, bot.verified, bot.error = False, False, "Token Telegram không còn hợp lệ"

    def close(self):
        self.stop.set()
        if self.thread.is_alive():
            self.thread.join(timeout=35)
        self.client.close()
