import secrets
from contextlib import asynccontextmanager
from typing import Annotated
from urllib.parse import unquote

import uvicorn
from fastapi import FastAPI, Header, HTTPException, Path, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .companion import Companion
from .config import ROOT, SAMPLE_FILES, Settings
from .db import open_database
from .documents import Ask, Digest, Page, find_book, import_book, original, read_sources, save_page


def create_app(settings=None, *, companion=None):
    settings = settings or Settings()
    companion = companion or Companion(settings)
    token = secrets.token_urlsafe(32)
    host = f"127.0.0.1:{settings.port}"
    dist = ROOT / "frontend/dist"

    @asynccontextmanager
    async def lifespan(app):
        app.state.db = open_database(settings.data)
        try:
            yield
        finally:
            app.state.db.dispose()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        headers = request.headers
        if headers.getlist("host") != [host]:
            return JSONResponse({"detail": "Host 不匹配"}, 400)
        origins = headers.getlist("origin")
        needs_token = request.url.path.startswith("/api/")
        write = request.method not in {"GET", "HEAD", "OPTIONS"}
        if (origins or (needs_token and write)) and origins != [settings.origin]:
            return JSONResponse({"detail": "Origin 不匹配"}, 403)
        if needs_token and not secrets.compare_digest(
            headers.get("x-readtopia-session", "").encode("utf-8"), token.encode("ascii")
        ):
            return JSONResponse({"detail": "会话已过期，请刷新页面"}, 403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; font-src 'self' data: blob:; worker-src 'self'; "
            "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
        )
        if needs_token or request.url.path == "/":
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/", response_class=HTMLResponse)
    def home():
        try:
            index = (dist / "index.html").read_text(encoding="utf-8")
        except FileNotFoundError as error:
            raise HTTPException(503, "请先运行 scripts/setup.ps1 构建前端") from error
        return index.replace("__READTOPIA_SESSION__", token)

    @app.get("/api/health")
    def health():
        return {"storage": "ready", "index": "page-paragraphs", "ollama": companion.status()}

    @app.get("/api/samples/{key}")
    def sample(key: str):
        path = SAMPLE_FILES.get(key)
        if path is None or not path.is_file():
            raise HTTPException(404, "找不到样本")
        return FileResponse(path, media_type="application/octet-stream")

    @app.post("/api/books")
    async def upload(request: Request, x_book_name: Annotated[str, Header(min_length=1, max_length=1400)]):
        return await import_book(request, unquote(x_book_name), settings.data, app.state.db)

    @app.get("/api/books/{sha}/content")
    def content(sha: Digest):
        with app.state.db.connect() as connection:
            book = find_book(connection, sha)
        return FileResponse(original(settings.data, book), media_type="application/octet-stream")

    @app.put("/api/books/{sha}/pages/{page}")
    def index_page(sha: Digest, page: Annotated[int, Path(ge=1, le=10_000)], payload: Page):
        with app.state.db.begin() as connection:
            save_page(connection, sha, page, payload)
        return {"indexed": page}

    @app.post("/api/chat/explain")
    def explain(ask: Ask):
        with app.state.db.begin() as connection:
            sources = read_sources(connection, settings.data, ask)
        return companion.explain(ask.question, sources)

    app.mount("/assets", StaticFiles(directory=dist / "assets", check_dir=False))
    app.mount("/pdfjs", StaticFiles(directory=dist / "pdfjs", check_dir=False))
    return app


def run():
    settings = Settings()
    uvicorn.run(create_app(settings), host="127.0.0.1", port=settings.port, access_log=False, proxy_headers=False)


if __name__ == "__main__":
    run()
