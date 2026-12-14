import time

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select

from ..db import Camera, TelegramBot, TelegramDelivery, audit
from ..schemas import TelegramInput
from ..security import require_role
from ..telegram import TelegramError, bot_out
from .deps import current_user, session

router = APIRouter(prefix="/api/telegram")


@router.get("/bots")
def bots(user=Depends(current_user), db=Depends(session)):
    require_role(user, "admin")
    return [bot_out(bot) for bot in db.scalars(select(TelegramBot).order_by(TelegramBot.name))]


def save(bot, body, request, db):
    with db.no_autoflush:
        if any(not db.get(Camera, camera_id) for camera_id in body.camera_ids):
            raise HTTPException(422, "Camera trong phạm vi gửi không tồn tại")
    if body.token:
        bot.token_secret = request.app.state.vault.encrypt(body.token)
        bot.verified, bot.username, bot.error = False, "", ""
    if not bot.token_secret:
        raise HTTPException(422, "Cần nhập bot token")
    if body.enabled and (
        not bot.verified or not body.chat_ids or not body.modules or (body.scope == "selected" and not body.camera_ids)
    ):
        raise HTTPException(422, "Xác thực bot, nhập Chat ID và chọn quy tắc/phạm vi trước khi bật")
    for key, value in body.model_dump(exclude={"token"}).items():
        setattr(bot, key, value)
    db.flush()
    return bot_out(bot)


@router.post("/bots", status_code=201)
def add(body: TelegramInput, request: Request, user=Depends(current_user), db=Depends(session)):
    require_role(user, "admin")
    bot = TelegramBot(token_secret="", verified=False)
    db.add(bot)
    result = save(bot, body, request, db)
    audit(db, user, "telegram_create", bot.id)
    return result


def find(db, bot_id):
    bot = db.get(TelegramBot, bot_id)
    if not bot:
        raise HTTPException(404, "Không tìm thấy bot")
    return bot


@router.put("/bots/{bot_id}")
def edit(bot_id: str, body: TelegramInput, request: Request, user=Depends(current_user), db=Depends(session)):
    require_role(user, "admin")
    bot = find(db, bot_id)
    result = save(bot, body, request, db)
    audit(db, user, "telegram_update", bot.id)
    return result


@router.post("/bots/{bot_id}/verify")
def verify(bot_id: str, request: Request, user=Depends(current_user), db=Depends(session)):
    require_role(user, "admin")
    bot = find(db, bot_id)
    try:
        result = request.app.state.runtime.telegram.client.call(
            request.app.state.vault.decrypt(bot.token_secret), "getMe"
        )
        if not result.get("is_bot"):
            raise TelegramError("Token không thuộc Telegram bot", permanent=True)
        bot.verified, bot.username, bot.error = True, result.get("username", ""), ""
    except TelegramError as error:
        bot.verified, bot.enabled, bot.error = False, False, str(error)
    audit(db, user, "telegram_verify", bot.id, verified=bot.verified)
    return bot_out(bot)


@router.post("/bots/{bot_id}/test")
def test(bot_id: str, request: Request, user=Depends(current_user), db=Depends(session)):
    require_role(user, "admin")
    bot = find(db, bot_id)
    if not bot.verified or not bot.chat_ids:
        raise HTTPException(422, "Xác thực bot và lưu Chat ID trước khi gửi thử")
    # Explicit user action only; automatic delivery always excludes test events.
    recent = db.scalar(
        select(TelegramDelivery)
        .where(TelegramDelivery.bot_id == bot.id, TelegramDelivery.event_id.like("connection-test-%"))
        .order_by(TelegramDelivery.created_at.desc())
        .limit(1)
    )
    if recent and time.time() - recent.created_at < 10:
        raise HTTPException(429, "Chờ 10 giây trước khi gửi thử tiếp")
    outcomes = []
    for chat_id in bot.chat_ids:
        delivery = TelegramDelivery(
            bot_id=bot.id,
            event_id="connection-test-" + str(time.time_ns()),
            chat_id=chat_id,
            photo_status="not_requested",
            video_status="not_requested",
        )
        try:
            request.app.state.runtime.telegram.client.call(
                request.app.state.vault.decrypt(bot.token_secret),
                "sendMessage",
                {
                    "chat_id": chat_id,
                    "text": "[KIỂM TRA] AI Monitoring đã kết nối Telegram. Đây là tin nhắn thử, không phải cảnh báo vi phạm.",
                },
            )
            delivery.status = "sent"
        except TelegramError as error:
            delivery.status, delivery.error = "unknown" if error.uncertain else "failed", str(error)
        db.add(delivery)
        outcomes.append({"chat_id": chat_id, "status": delivery.status, "error": delivery.error or ""})
    audit(db, user, "telegram_test", bot.id)
    return {"results": outcomes}


@router.delete("/bots/{bot_id}")
def remove(bot_id: str, user=Depends(current_user), db=Depends(session)):
    require_role(user, "admin")
    db.delete(find(db, bot_id))
    audit(db, user, "telegram_delete", bot_id)
    return {"ok": True}


@router.get("/deliveries")
def deliveries(user=Depends(current_user), db=Depends(session)):
    require_role(user, "admin")
    return [
        {
            key: getattr(d, key)
            for key in (
                "id",
                "bot_id",
                "event_id",
                "chat_id",
                "status",
                "photo_status",
                "video_status",
                "attempts",
                "next_at",
                "created_at",
                "error",
            )
        }
        for d in db.scalars(select(TelegramDelivery).order_by(TelegramDelivery.created_at.desc()).limit(100))
    ]
