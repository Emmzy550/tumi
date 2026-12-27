"""FastAPI application factory.

    uvicorn tumi.app:create_app --factory --reload
"""

from __future__ import annotations

import asyncio
import contextlib
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .calls import CallManager, purge_expired_recordings
from .config import Settings, load_settings
from .db import Database
from .hub import Hub
from .seed import ensure_mock_demo_admin, ensure_receptionist_demo, print_demo_admin
from .api import calls_routes, content_routes, core_routes, retell_routes, twilio_routes, work_routes
from .api.deps import AppState

PURGE_EVERY_S = 6 * 3600


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    database = Database(settings.database_url)
    database.create_all()
    hub = Hub()
    st = AppState(settings=settings, db=database, hub=hub, calls=CallManager(settings, hub))

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        hub.bind_loop(asyncio.get_running_loop())
        db = database.SessionLocal()
        try:
            st.calls.interrupt_orphans(db)
            purge_expired_recordings(db)
            demo = ensure_mock_demo_admin(db, settings)  # Mock mode only; None in Live mode
            if demo is not None:
                print_demo_admin(*demo, ensure_receptionist_demo(db, settings, demo[1]))
        finally:
            db.close()

        async def purge_loop():
            while True:
                await asyncio.sleep(PURGE_EVERY_S)
                db2 = database.SessionLocal()
                try:
                    purge_expired_recordings(db2)
                finally:
                    db2.close()

        task = asyncio.create_task(purge_loop())
        try:
            yield
        finally:
            task.cancel()

    app = FastAPI(title="Tumi", version="0.2.0", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")
    app.state.tumi = st

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("X-Frame-Options", "DENY")
        path = request.url.path
        if path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        elif path.startswith("/assets/"):
            # Build files have a content hash in their name, so they never change.
            response.headers.setdefault("Cache-Control", "public, max-age=31536000, immutable")
        elif not path.startswith(("/twilio/", "/retell/")):
            # The page itself must be re-checked every time, or browsers keep showing an old build.
            response.headers.setdefault("Cache-Control", "no-cache")
        return response

    @app.exception_handler(Exception)
    async def unhandled(_request: Request, _exc: Exception):  # pragma: no cover - safety net
        # Never echo internals (which could include configuration) to the browser.
        return JSONResponse({"detail": "Something went wrong on the server. Nothing was changed."}, status_code=500)

    for module in (core_routes, calls_routes, work_routes, content_routes, twilio_routes, retell_routes):
        app.include_router(module.router)

    @app.get("/api/health")
    def health():
        # Public: the sign-in page shows the mode badge and version from this.
        return {"ok": True, "mode": settings.mode, "version": __version__}

    dist = settings.frontend_dist
    if dist.exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path.startswith(("api/", "twilio/", "retell/")):
                return JSONResponse({"detail": "Not found."}, status_code=404)
            candidate = (dist / path).resolve()
            if path and candidate.is_file() and Path(dist).resolve() in candidate.parents:
                return FileResponse(candidate)
            return FileResponse(dist / "index.html")

    return app
