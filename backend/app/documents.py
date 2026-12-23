import hashlib
import json
import re
from builtins import str as String
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Annotated

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, model_validator
from sqlalchemy import text

from .config import MAX_SOURCE_LENGTH, MAX_UPLOAD, NORMALIZATION

Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Point = tuple[Annotated[int, Field(ge=0)], Annotated[int, Field(ge=0)]]
Rect = tuple[FiniteFloat, FiniteFloat, FiniteFloat, FiniteFloat]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TextItem(Input):
    str: String = Field(max_length=300_000)
    transform: tuple[FiniteFloat, FiniteFloat, FiniteFloat, FiniteFloat, FiniteFloat, FiniteFloat]
    width: FiniteFloat
    height: FiniteFloat
    hasEOL: bool


class Page(Input):
    version: str
    text: str = Field(max_length=300_000)
    items: list[TextItem] = Field(max_length=40_000)
    reverseMap: list[tuple[Point, Point] | None] = Field(max_length=300_000)

    @model_validator(mode="after")
    def validate_map(self):
        if len(self.reverseMap) != len(self.text):
            raise ValueError("Incomplete PDF offset map")
        raw = [item.str.encode("utf-16-le") for item in self.items]
        previous = (0, 0)
        for character, mapped in zip(self.text, self.reverseMap):
            if mapped is None:
                if character not in " \n":
                    raise ValueError("Non-whitespace character without a source")
                continue
            first, last = mapped
            if (
                first < previous or first[0] != last[0] or first[0] >= len(raw)
                or last[1] - first[1] != (2 if ord(character) > 0xFFFF else 1)
                or raw[first[0]][first[1] * 2:last[1] * 2] != character.encode("utf-16-le")
            ):
                raise ValueError("PDF offset disagrees with the text layer")
            previous = last
        return self


class Anchor(Input):
    sha: Digest
    version: str
    page: int | None = Field(ge=1, le=10_000)
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    quote: str = Field(min_length=1, max_length=MAX_SOURCE_LENGTH)
    before: str = Field(max_length=48)
    after: str = Field(max_length=48)
    first: Point | None
    last: Point | None
    rects: list[Rect] = Field(max_length=400)

    @model_validator(mode="after")
    def validate_interval(self):
        if self.end - self.start != len(self.quote) or not self.quote.strip():
            raise ValueError("Invalid source interval")
        if self.page is None:
            if self.first or self.last or self.rects or self.version != "txt-raw-v1":
                raise ValueError("Invalid TXT anchor")
        elif not self.first or not self.last or self.first >= self.last or self.version != NORMALIZATION:
            raise ValueError("Invalid PDF anchor")
        if any(x1 >= x2 or y1 >= y2 for x1, y1, x2, y2 in self.rects):
            raise ValueError("Empty PDF rectangle")
        return self


class Ask(Input):
    sha: Digest
    question: str = Field(min_length=1, max_length=1000)
    selection: list[Anchor] = Field(min_length=1, max_length=4)

    @model_validator(mode="after")
    def validate_sources(self):
        if not self.question.strip() or sum(len(a.quote) for a in self.selection) > MAX_SOURCE_LENGTH:
            raise ValueError("Invalid question or oversized selection")
        if any(a.sha != self.sha or (a.page is not None and not a.rects) for a in self.selection):
            raise ValueError("Selection is outside the requested book")
        return self


class BookAsk(Input):
    sha: Digest
    question: str = Field(min_length=1, max_length=1000, pattern=r"\S")
    selection: list[Anchor] = Field(default_factory=list, max_length=4)
    through_page: int | None = Field(default=None, ge=1, le=10_000)
    through_offset: int | None = Field(default=None, ge=0, le=MAX_UPLOAD)

    @model_validator(mode="after")
    def validate_scope(self):
        if self.selection:
            Ask(sha=self.sha, question=self.question, selection=self.selection)
            if self.through_page is not None or self.through_offset is not None:
                raise ValueError("Choose selection or book scope")
        return self


class Progress(Input):
    page: int = Field(ge=1, le=10_000)
    top: FiniteFloat = Field(ge=0)
    left: FiniteFloat = Field(ge=0)


def find_book(connection, sha):
    row = connection.execute(text("SELECT * FROM books WHERE sha=:sha"), {"sha": sha}).mappings().first()
    if row is None:
        raise HTTPException(404, "找不到文档")
    return dict(row)


def original(directory: Path, book):
    return directory / "books" / (book["sha"] + "." + book["kind"])


async def import_book(request: Request, name: str, directory, engine):
    if any(ord(ch) < 32 or ch in "/\\:" for ch in name):
        raise HTTPException(400, "无效文件名")
    kind = Path(name).suffix.lower().lstrip(".")
    if kind not in {"pdf", "txt"}:
        raise HTTPException(415, "请使用 PDF 或 UTF-8 TXT")
    books = directory / "books"
    books.mkdir(exist_ok=True)
    with NamedTemporaryFile(dir=books, delete=False) as upload:
        temp = Path(upload.name)
        try:
            digest = hashlib.sha256()
            size = 0
            async for part in request.stream():
                size += len(part)
                if size > MAX_UPLOAD:
                    raise HTTPException(413, "文件不能超过 32 MiB")
                digest.update(part)
                upload.write(part)
            upload.close()
            if not size:
                raise HTTPException(422, "文件为空")
            with temp.open("rb") as content:
                if kind == "pdf" and b"%PDF-" not in content.read(1024):
                    raise HTTPException(422, "PDF 文件格式有误")
                if kind == "txt":
                    try:
                        content.read().decode("utf-8")
                    except UnicodeDecodeError as error:
                        raise HTTPException(422, "TXT 必须使用 UTF-8") from error
            sha = digest.hexdigest()
            with engine.begin() as connection:
                connection.execute(
                    text("INSERT OR IGNORE INTO books VALUES (:sha, :name, :kind)"),
                    {"sha": sha, "name": name, "kind": kind},
                )
                book = find_book(connection, sha)
                destination = original(directory, book)
                if not destination.exists():
                    temp.replace(destination)
            return book
        finally:
            upload.close()
            temp.unlink(missing_ok=True)


def save_page(connection, sha, page, payload):
    if find_book(connection, sha)["kind"] != "pdf" or payload.version != NORMALIZATION:
        raise HTTPException(422, "PDF 解析版本不匹配")
    parsed = payload.model_dump()
    parsed["paragraphs"] = list(paragraph_spans(payload.text))
    return connection.execute(
        text("""INSERT INTO pages VALUES (:sha, :page, :version, :payload)
             ON CONFLICT (sha,page) DO UPDATE SET version=excluded.version, payload=excluded.payload
             WHERE pages.version <> excluded.version OR pages.payload <> excluded.payload"""),
        {"sha": sha, "page": page, "version": payload.version, "payload": json.dumps(parsed, ensure_ascii=False)},
    ).rowcount > 0


def read_sources(connection, directory, ask, *, remember=True):
    return verify_sources(connection, directory, ask.sha, ask.selection, remember=remember)


def anchor_matches(content, anchor):
    return (content[anchor.start:anchor.end] == anchor.quote and
            content[max(0, anchor.start - 48):anchor.start] == anchor.before and
            content[anchor.end:anchor.end + 48] == anchor.after)


def verify_sources(connection, directory, sha, selection, *, remember=False):
    book = find_book(connection, sha)
    raw = original(directory, book).read_bytes().decode("utf-8") if book["kind"] == "txt" else None
    sources = []
    for anchor in selection:
        if anchor.sha != sha:
            raise HTTPException(422, "引用不在当前文档内")
        blocks = None
        if book["kind"] == "pdf" and anchor.page is not None:
            row = connection.execute(
                text("SELECT version,payload FROM pages WHERE sha=:sha AND page=:page"),
                {"sha": sha, "page": anchor.page},
            ).mappings().first()
            if row is None or row["version"] != anchor.version:
                raise HTTPException(409, "请重新打开这一页并重新选文")
            page = json.loads(row["payload"])
            content = page["text"]
            blocks = page.get("paragraphs")
            reverse = page.get("reverseMap", [])
            if anchor.end > len(reverse) or (
                not reverse[anchor.start] or not reverse[anchor.end - 1]
                or reverse[anchor.start][0] != list(anchor.first)
                or reverse[anchor.end - 1][1] != list(anchor.last)
            ):
                raise HTTPException(422, "PDF 文本项与选区偏移不匹配")
        elif book["kind"] == "txt" and anchor.page is None:
            content = raw
        else:
            raise HTTPException(422, "引用类型与文件不匹配")
        if not anchor_matches(content, anchor):
            raise HTTPException(409, "选文与文档版本不匹配，请重新选文")
        # Index boundaries never change an original anchor. Long paragraphs are
        # split into bounded spans with offsets relative to the normalized page.
        neighbors = []
        window_start = max(0, anchor.start - 320)
        window_end = min(len(content), anchor.end + 320)
        for begin, end in blocks if blocks is not None else paragraph_spans(content):
            if end > window_start and begin < window_end:
                if begin < anchor.start:
                    neighbors.append(content[max(begin, window_start):min(end, anchor.start)])
                if end > anchor.end:
                    neighbors.append(content[max(begin, anchor.end):min(end, window_end)])
            if begin >= window_end:
                break
        sources.append((anchor, "\n\n".join(neighbors)))
        if remember:
            connection.execute(
                text("INSERT OR IGNORE INTO anchors (sha,payload) VALUES (:sha,:payload)"),
                {"sha": sha, "payload": anchor.model_dump_json()},
            )
    return sources


def paragraph_spans(content, limit=650):
    # Treat CRLF as a line break without changing the original character offsets.
    for paragraph in re.finditer(r"[^\r\n]+(?:(?:\r\n|\r|\n)[^\r\n]+)*", content):
        for start in range(paragraph.start(), paragraph.end(), limit):
            yield start, min(start + limit, paragraph.end())
