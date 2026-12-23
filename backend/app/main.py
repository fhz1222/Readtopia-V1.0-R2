import json
import secrets
import uuid
from contextlib import asynccontextmanager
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
from .documents import Ask, BookAsk, Digest, Page, Progress, find_book, import_book, original, read_sources, save_page
from .game import ANIMALS, Action, Game, Reading, date_at, record, ribbon, save, source_key, state_from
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
        app.state.game = Game(app.state.db)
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

    @app.get("/api/home")
    def home_state():
        return app.state.game.snapshot()

    @app.post("/api/home/actions")
    def home_action(action: Action):
        return app.state.game.command(action)

    @app.post("/api/home/reading")
    def reading(ping: Reading):
        return app.state.game.reading(ping)

    @app.get("/api/home/cards")
    @app.get("/api/discover")
    def home_cards():
        return knowledge.discoveries(app.state.db)

    @app.get("/api/cards")
    def knowledge_cards():
        return knowledge.cards(app.state.game)

    @app.post("/api/cards")
    def plant_card(req: knowledge.Plant):
        return knowledge.plant(app.state.game, settings.data, req)

    @app.patch("/api/cards/{card_id}")
    def edit_card_note(card_id: int, req: knowledge.Note):
        return knowledge.edit_note(app.state.game, card_id, req)

    @app.post("/api/cards/{card_id}/reviews")
    def review_card(card_id: int, req: knowledge.Review):
        return knowledge.review(app.state.game, card_id, req)

    @app.get("/api/practice")
    def saved_practice():
        return practice_questions(app.state.db)

    @app.post("/api/practice")
    async def create_practice(req: PracticeRequest):
        return await generate_quiz(chat, app.state.game, req)

    @app.get("/home-art/{name}")
    def home_art(name: str):
        if name not in {"terrace", "sunflower", *ANIMALS}:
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
                """SELECT books.*, progress.page, progress.top, progress.left
                FROM books LEFT JOIN reading_progress AS progress USING (sha)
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
            state = state_from(connection)
            if ribbon(connection, state, date_at(app.state.game.clock()), sha, position.page, position.top):
                save(connection, state)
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
            save_page(connection, sha, page, payload)
        return {"indexed": page}

    @app.post("/api/chat/explain")
    def explain(ask: Ask):
        with app.state.db.begin() as connection:
            sources = read_sources(connection, settings.data, ask)
        return companion.explain(ask.question, sources)

    @app.post("/api/chat/stream")
    async def stream(ask: BookAsk):
        candidates = await run_in_threadpool(chat.candidates, app.state.db, ask)

        def remember(sources):
            with app.state.db.begin() as connection:
                for anchor in sources.values():
                    key = source_key(*(anchor[field] for field in ("sha", "page", "start", "end")))
                    record(connection, date_at(app.state.game.clock()), "explained", key)

        async def frames():
            async for frame in chat.events(ask, candidates):
                if ask.selection and frame.startswith("event: claim\n"):
                    raw = frame.strip().split("\ndata: ", 1)[1]
                    await run_in_threadpool(remember, json.loads(raw)["citations"])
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
