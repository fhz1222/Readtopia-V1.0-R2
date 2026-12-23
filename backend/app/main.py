import asyncio
import secrets
import uuid
from contextlib import asynccontextmanager, suppress
from typing import Annotated
from urllib.parse import unquote

import uvicorn
from fastapi import FastAPI, Header, HTTPException, Path, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from starlette.concurrency import run_in_threadpool

from . import knowledge
from .card_quiz import PracticeRequest, generate_quiz, practice_questions
from .companion import Companion
from .config import NORMALIZATION, ROOT, SAMPLE_FILES, Settings
from .db import open_database
from .discovery import Discovery, NextLetter, Scope, invalidate_page, promote_if_empty, set_full_scope
from .documents import Ask, BookAsk, Digest, Page, Progress, find_book, import_book, original, read_sources, save_page
from .retrieval import Retriever
from .streaming import StreamChat


def create_app(settings=None, *, companion=None):
    settings = settings or Settings()
    companion = companion or Companion(settings)
    retriever = Retriever()
    chat = StreamChat(settings, companion, retriever)
    token = secrets.token_urlsafe(32)
    host = f"127.0.0.1:{settings.port}"
    dist = ROOT / "frontend/dist"

    @asynccontextmanager
    async def lifespan(app):
        app.state.db = open_database(settings.data)
        with app.state.db.begin() as connection:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            promote_if_empty(connection)
        app.state.discovery = Discovery(app.state.db, chat)
        worker = asyncio.create_task(app.state.discovery.run())
        try:
            yield
        finally:
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker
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

    @app.get("/api/discover")
    def discover():
        return app.state.discovery.snapshot()

    @app.post("/api/discover/next")
    def next_discovery(req: NextLetter):
        return app.state.discovery.snapshot(req)

    @app.put("/api/books/{sha}/discovery-scope")
    def discovery_scope(sha: Digest, req: Scope):
        return set_full_scope(app.state.db, sha, req.full)

    @app.post("/api/books/{sha}/discovery-selection")
    def discovery_selection(sha: Digest, req: Ask):
        if sha != req.sha:
            raise HTTPException(422, "选文不属于当前书籍")
        with app.state.db.begin() as connection:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            read_sources(connection, settings.data, req)
        return {"saved": True}

    @app.get("/api/cards")
    def knowledge_cards():
        return knowledge.cards(app.state.db)

    @app.post("/api/cards")
    def collect_card(req: knowledge.Collection):
        return knowledge.collect(app.state.db, settings.data, req)

    @app.patch("/api/cards/{card_id}")
    def edit_card_note(card_id: int, req: knowledge.Note):
        return knowledge.edit_note(app.state.db, card_id, req)

    @app.post("/api/cards/{card_id}/reviews")
    def review_card(card_id: int, req: knowledge.Review):
        return knowledge.review(app.state.db, card_id, req)

    @app.get("/api/practice")
    def saved_practice():
        return practice_questions(app.state.db)

    @app.post("/api/practice")
    async def create_practice(req: PracticeRequest):
        async with app.state.discovery.foreground():
            return await generate_quiz(chat, app.state.db, req)

    @app.get("/home-art/{name}")
    def home_art(name: str):
        if name != "terrace":
            raise HTTPException(404)
        path = ROOT / ".local/week3-art" / (name + ".webp")
        if not path.is_file():
            raise HTTPException(404)
        return FileResponse(path, media_type="image/webp")

    @app.get("/api/samples/{key}")
    def sample(key: str):
        path = SAMPLE_FILES.get(key)
        if path is None or not path.is_file():
            raise HTTPException(404, "找不到样本")
        return FileResponse(path, media_type="application/octet-stream")

    @app.post("/api/books")
    async def upload(request: Request, x_book_name: Annotated[str, Header(min_length=1, max_length=1400)]):
        return await import_book(request, unquote(x_book_name), settings.data, app.state.db)

    @app.get("/api/books")
    def library():
        with app.state.db.connect() as connection:
            return [dict(row) for row in connection.execute(text(
                """SELECT books.*, progress.page, progress.top, progress.left, scope.sha IS NOT NULL AS discover_full
                FROM books LEFT JOIN reading_progress AS progress USING (sha)
                LEFT JOIN discovery_full_books AS scope USING (sha)
                ORDER BY progress.updated DESC, books.name COLLATE NOCASE, books.sha"""
            )).mappings()]

    @app.delete("/api/books/{sha}")
    def remove_book(sha: Digest):
        staged = None
        try:
            with app.state.db.begin() as connection:
                connection.exec_driver_sql("BEGIN IMMEDIATE")
                path = original(settings.data, find_book(connection, sha))
                if path.exists():
                    staged = path.with_name(f".deleted-{uuid.uuid4().hex}")
                    path.replace(staged)
                connection.execute(text("DELETE FROM books WHERE sha=:sha"), {"sha": sha})
                promote_if_empty(connection)
        except Exception:
            if staged is not None and staged.exists():
                staged.replace(path)
            raise
        if staged is not None:
            staged.unlink(missing_ok=True)
        return {"deleted": sha}

    @app.put("/api/books/{sha}/progress")
    def progress(sha: Digest, position: Progress):
        with app.state.db.begin() as connection:
            find_book(connection, sha)
            connection.execute(text(
                """INSERT INTO reading_progress (sha,page,top,left) VALUES (:sha,:page,:top,:left)
                ON CONFLICT (sha) DO UPDATE SET page=excluded.page,top=excluded.top,
                left=excluded.left,updated=CURRENT_TIMESTAMP"""
            ), {"sha": sha, **position.model_dump()})
        return {"saved": True}

    @app.get("/api/books/{sha}/pages")
    def indexed_pages(sha: Digest):
        with app.state.db.connect() as connection:
            find_book(connection, sha)
            return list(connection.execute(text(
                "SELECT page FROM pages WHERE sha=:sha AND version=:version ORDER BY page"
            ), {"sha": sha, "version": NORMALIZATION}).scalars())

    @app.get("/api/books/{sha}/content")
    def content(sha: Digest):
        with app.state.db.connect() as connection:
            book = find_book(connection, sha)
        return FileResponse(original(settings.data, book), media_type="application/octet-stream")

    @app.put("/api/books/{sha}/pages/{page}")
    def index_page(sha: Digest, page: Annotated[int, Path(ge=1, le=10_000)], payload: Page):
        with app.state.db.begin() as connection:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            if save_page(connection, sha, page, payload):
                invalidate_page(connection, settings.data, sha, page)
        return {"indexed": page}

    @app.post("/api/chat/explain")
    async def explain(ask: Ask):
        def answer():
            with app.state.db.begin() as connection:
                connection.exec_driver_sql("BEGIN IMMEDIATE")
                sources = read_sources(connection, settings.data, ask)
            return companion.explain(ask.question, sources)

        async with app.state.discovery.foreground():
            return await run_in_threadpool(answer)

    @app.post("/api/chat/stream")
    async def stream(ask: BookAsk):
        async with app.state.discovery.foreground():
            candidates = await run_in_threadpool(chat.candidates, app.state.db, ask)

        async def frames():
            async with app.state.discovery.foreground():
                async for frame in chat.events(ask, candidates):
                    yield frame

        return StreamingResponse(frames(), media_type="text/event-stream",
                                 headers={"X-Accel-Buffering": "no"})

    app.mount("/assets", StaticFiles(directory=dist / "assets", check_dir=False))
    app.mount("/pdfjs", StaticFiles(directory=dist / "pdfjs", check_dir=False))
    return app


def run():
    settings = Settings()
    uvicorn.run(create_app(settings), host="127.0.0.1", port=settings.port, access_log=False, proxy_headers=False)


if __name__ == "__main__":
    run()
