"""FastAPI app: serves the cached results and can kick off a sync."""

from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import store
from .config import Config
from .sync import run_sync

STATIC_DIR = Path(__file__).parent / "static"


def create_app(cfg: Config) -> FastAPI:
    app = FastAPI(title="libreads")
    state = {"running": False, "stage": "idle", "done": 0, "total": 0, "error": None}

    def progress(stage: str, done: int, total: int) -> None:
        state.update(stage=stage, done=done, total=total)

    @app.get("/api/books")
    def books() -> dict:
        conn = store.connect(cfg.db_path)
        try:
            return {
                "books": store.load_books(conn),
                "libraries": [
                    {"key": lib.key, "name": lib.name} for lib in cfg.libraries
                ],
                "last_sync": store.get_meta(conn, "last_sync"),
            }
        finally:
            conn.close()

    @app.get("/api/status")
    def status() -> dict:
        return dict(state)

    @app.post("/api/sync")
    async def sync() -> dict:
        if state["running"]:
            raise HTTPException(409, "A sync is already running.")

        async def worker() -> None:
            state.update(running=True, error=None, stage="starting", done=0, total=0)
            try:
                report = await run_sync(cfg, progress)
                state.update(
                    stage="done",
                    shelf_size=report.shelf_size,
                    matched=report.matched,
                    available_now=report.available_now,
                    errors=report.errors[:20],
                )
            except Exception as exc:  # surfaced to the UI rather than the console
                state.update(stage="error", error=str(exc))
            finally:
                state["running"] = False

        asyncio.create_task(worker())
        return {"started": True}

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app
