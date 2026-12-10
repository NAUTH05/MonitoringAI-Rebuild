import hmac
import time

from fastapi import Depends, HTTPException, Request

from ..db import LoginSession, User
from ..security import token_hash


def session(request: Request):
    with request.app.state.db.session() as db:
        yield db


def current_user(request: Request, db=Depends(session)):
    token = request.cookies.get("camai_session", "")
    login = db.get(LoginSession, token_hash(token)) if token else None
    if not login or login.expires <= time.time():
        raise HTTPException(401, "Phiên đăng nhập không hợp lệ hoặc đã hết hạn")
    user = db.get(User, login.user_id)
    if not user or not user.active:
        raise HTTPException(401, "Tài khoản đã bị khóa")
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        if not hmac.compare_digest(request.headers.get("x-csrf-token", ""), login.csrf):
            raise HTTPException(403, "CSRF token không hợp lệ; hãy tải lại trang")
    request.state.login = login
    return user


def user_out(user):
    return {
        "id": user.id,
        "username": user.username,
        "role": user.role,
        "scope": user.scope,
        "camera_ids": user.camera_ids,
        "active": user.active,
        "preferences": user.preferences,
    }
