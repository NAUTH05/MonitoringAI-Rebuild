import secrets
import time

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import func, select

from ..db import LoginSession, User, audit
from ..schemas import Credentials, LayoutInput, Login, UserInput
from ..security import password_hash, require_role, token_hash, verify_password
from .deps import current_user, session, user_out

router = APIRouter(prefix="/api")


def begin_session(request, response, db, user):
    token, csrf = secrets.token_urlsafe(32), secrets.token_hex(24)
    expires = time.time() + request.app.state.settings.session_hours * 3600
    db.add(LoginSession(token_hash=token_hash(token), user_id=user.id, csrf=csrf, expires=expires))
    response.set_cookie(
        "camai_session",
        token,
        httponly=True,
        secure=request.app.state.settings.secure_cookie,
        samesite="strict",
        max_age=request.app.state.settings.session_hours * 3600,
        path="/",
    )
    return {"user": user_out(user), "csrf": csrf}


@router.get("/auth/status")
def status(db=Depends(session)):
    return {"setup_required": db.scalar(select(func.count()).select_from(User)) == 0}


@router.post("/auth/setup", status_code=201)
def setup(body: Credentials, request: Request, response: Response, db=Depends(session)):
    # A unique singleton username is not sufficient for concurrent first-run setup.
    # Serialize setup in-process; CLI deliberately uses a single API worker.
    with request.app.state.setup_lock:
        if db.scalar(select(func.count()).select_from(User)):
            raise HTTPException(409, "Hệ thống đã được thiết lập")
        user = User(username=body.username, password_hash=password_hash(body.password), role="admin", scope="all")
        db.add(user)
        db.flush()
        audit(db, user, "setup", user.id)
        result = begin_session(request, response, db, user)
        db.commit()
        return result


@router.post("/auth/login")
def login(body: Login, request: Request, response: Response, db=Depends(session)):
    address = request.client.host if request.client else "unknown"
    now = time.monotonic()
    attempts = request.app.state.login_attempts
    for key in list(attempts):
        if now - attempts[key][0] > 300:
            del attempts[key]
    start, count = attempts.get(address, (now, 0))
    if count >= 15:
        raise HTTPException(429, "Quá nhiều lần đăng nhập. Thử lại sau 5 phút.")
    attempts[address] = (start, count + 1)
    user = db.scalar(select(User).where(User.username == body.username))
    if not user or not user.active or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Tên đăng nhập hoặc mật khẩu không đúng")
    attempts.pop(address, None)
    audit(db, user, "login", user.id)
    return begin_session(request, response, db, user)


@router.get("/auth/me")
def me(request: Request, user=Depends(current_user)):
    return {"user": user_out(user), "csrf": request.state.login.csrf}


@router.post("/auth/logout")
def logout(request: Request, response: Response, user=Depends(current_user), db=Depends(session)):
    db.delete(request.state.login)
    response.delete_cookie("camai_session", path="/")
    return {"ok": True}


@router.put("/auth/preferences")
def preferences(body: LayoutInput, user=Depends(current_user), db=Depends(session)):
    user.preferences = {"live": body.model_dump()}
    return user_out(user)


@router.get("/users")
def users(user=Depends(current_user), db=Depends(session)):
    require_role(user, "admin")
    return [user_out(u) for u in db.scalars(select(User).order_by(User.username))]


@router.post("/users", status_code=201)
def create_user(body: UserInput, user=Depends(current_user), db=Depends(session)):
    require_role(user, "admin")
    if db.scalar(select(User.id).where(User.username == body.username)):
        raise HTTPException(409, "Tên đăng nhập đã tồn tại")
    created = User(
        username=body.username,
        password_hash=password_hash(body.password),
        role=body.role,
        scope=body.scope,
        camera_ids=body.camera_ids,
    )
    db.add(created)
    db.flush()
    audit(db, user, "user_create", created.id, role=created.role, scope=created.scope)
    return user_out(created)
