import asyncio
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm.exc import StaleDataError

from . import __version__
from .api import auth, cameras, events, media, preview, system, telegram
from .db import Database
from .modules import ensure_module_configs
from .runtime import Runtime
from .security import Vault
from .settings import Settings


def create_app(settings=None):
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app):
        try:
            await asyncio.to_thread(app.state.runtime.gateway.start)
            if settings.start_worker:
                app.state.runtime.start()
            yield
        finally:
            await asyncio.to_thread(app.state.runtime.close)
            app.state.db.engine.dispose()

    app = FastAPI(title="AI Monitoring", version=__version__, lifespan=lifespan, docs_url="/api/docs", redoc_url=None)
    app.state.settings = settings
    app.state.db = Database(settings.database_url)
    app.state.db.migrate_source_policy()
    ensure_module_configs(app.state.db)
    app.state.vault = Vault(settings.data_dir)
    app.state.runtime = Runtime(app.state.db, settings, app.state.vault)
    app.state.setup_lock = threading.Lock()
    app.state.login_attempts = {}

    @app.exception_handler(StaleDataError)
    async def concurrent_update(request, error):
        return JSONResponse(
            status_code=409, content={"detail": "Dữ liệu vừa thay đổi ở phiên khác; tải lại trước khi lưu"}
        )

    @app.exception_handler(RequestValidationError)
    async def validation(request, error):
        # Pydantic's default includes original input, which can contain RTSP passwords.
        return JSONResponse(
            status_code=422,
            content={"detail": [{"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]} for e in error.errors()]},
        )

    @app.middleware("http")
    async def headers(request: Request, call_next):
        origin = request.headers.get("origin")
        if request.method not in {"GET", "HEAD", "OPTIONS"} and origin:
            if origin.split("://", 1)[-1] != request.headers.get("host"):
                return JSONResponse(status_code=403, content={"detail": "Origin không được phép"})
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    for router in (
        auth.router,
        cameras.router,
        events.router,
        system.router,
        media.router,
        telegram.router,
        preview.router,
    ):
        app.include_router(router)

    dist = Path(__file__).resolve().parents[1] / "web" / "dist"
    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{route:path}", include_in_schema=False)
    def frontend(route: str):
        if route.startswith("api/"):
            return JSONResponse(status_code=404, content={"detail": "Không tìm thấy API"})
        if (dist / "index.html").is_file():
            return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})
        return JSONResponse(status_code=503, content={"detail": "Chưa build web: cd web và npm run build"})

    return app
