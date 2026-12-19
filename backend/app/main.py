"""FastAPI application factory. Also serves the built React frontend."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import Settings
from app.context import AppContext
from app.errors import AppError
from app.routers import importer, playlists, tracks


def _validation_message(exc: RequestValidationError) -> str:
    errors = exc.errors()
    if not errors:
        return "The request is not valid."
    first = errors[0]
    location = [str(part) for part in first.get("loc", ()) if part not in {"body", "query", "path"}]
    field = ".".join(location)
    message = str(first.get("msg", "Invalid value"))
    if message.startswith("Value error, "):
        message = message[len("Value error, ") :]
    return f"{field}: {message}" if field else message


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    context = AppContext(settings)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        try:
            yield
        finally:
            context.shutdown()

    app = FastAPI(
        title="Personal Music Player",
        version="1.0.0",
        description="Personal music library, playlists, playback and link importer.",
        lifespan=lifespan,
    )
    app.state.ctx = context

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Content-Range", "Accept-Ranges", "Content-Length"],
    )

    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message, "code": exc.code},
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"detail": _validation_message(exc), "code": "validation_error"},
        )

    @app.get("/api/health", tags=["system"])
    def health() -> dict:
        return {"status": "ok"}

    app.include_router(tracks.router)
    app.include_router(playlists.router)
    app.include_router(importer.router)

    frontend = settings.frontend_dist
    index_file = frontend / "index.html"
    if index_file.is_file():
        assets_dir = frontend / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_frontend(full_path: str) -> FileResponse:
            if full_path == "api" or full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="Not found.")
            if full_path:
                base = frontend.resolve()
                candidate = (frontend / full_path).resolve()
                if candidate.is_relative_to(base) and candidate.is_file():
                    return FileResponse(candidate)
            return FileResponse(index_file)

    return app

