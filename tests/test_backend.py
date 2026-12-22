import asyncio
import re
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from backend.app.companion import Claim, Companion
from backend.app.config import Settings
from backend.app.documents import paragraph_spans
from backend.app.main import create_app
from backend.app.retrieval import chunks
from backend.app.streaming import StreamChat, evidence_lines, subquestions


@pytest.fixture
def local(tmp_path):
    settings = Settings(data=tmp_path, port=8991, ollama="http://127.0.0.1:11439")
    with TestClient(create_app(settings), base_url=settings.origin) as browser:
        session = re.search(r'name="readtopia-session" content="([^"]+)"', browser.get("/").text)[1]
        headers = {"X-Readtopia-Session": session, "Origin": settings.origin}
        yield browser, headers


def test_read_and_write_require_matching_origin_and_session(local):
    client, auth = local
    assert client.get("/api/health", headers={"Host": "127.0.0.1:9999", **auth}).status_code == 400
    assert client.get("/api/health", headers={"Host": "other.invalid", **auth}).status_code == 400
    assert client.get("/api/health").status_code == 403
    assert client.get("/api/health", headers={**auth, "X-Readtopia-Session": "old"}).status_code == 403
    assert client.get("/api/health", headers={**auth, "Origin": "http://other.invalid"}).status_code == 403
    for origin in ({}, {"Origin": "null"}, {"Origin": "http://other.invalid"}):
        result = client.post("/api/books", headers={
            "X-Readtopia-Session": auth["X-Readtopia-Session"], "X-Book-Name": "source.txt", **origin,
        }, content=b"safe content")
        assert result.status_code == 403
    with client.app.state.db.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM books")) == 0
    assert client.get("/api/health", headers=auth).json()["storage"] == "ready"


def test_txt_evidence_uses_original_bytes_and_checks_scope(local):
    client, auth = local
    raw = "📚\r\n六个无雨日。"
    data = raw.encode("utf-8")
    upload = {**auth, "X-Book-Name": "source.txt"}
    first = client.post("/api/books", headers=upload, content=data).json()
    sha = first["sha"]
    assert client.post("/api/books", headers=upload, content=data).json() == first
    assert client.get(f"/api/books/{sha}/content", headers=auth).content == data
    anchor = {
        "sha": sha, "page": None, "version": "txt-raw-v1", "start": 3, "end": len(raw),
        "quote": raw[3:], "before": raw[:3], "after": "", "first": None, "last": None, "rects": [],
    }
    payload = {"sha": sha, "question": "什么时候？", "selection": [anchor]}
    result = client.post("/api/chat/explain", headers=auth, json=payload)
    assert result.json()["citations"]["S1"] == anchor
    anchor["quote"] = "七个无雨日。"
    assert client.post("/api/chat/explain", headers=auth, json=payload).status_code == 409
    anchor["sha"] = "0" * 64
    assert client.post("/api/chat/explain", headers=auth, json=payload).status_code == 422


def test_model_with_unissued_evidence_id_is_rejected(tmp_path):
    class Source:
        quote = "Six days."

        def model_dump(self):
            return {"quote": self.quote}

    def mock(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": settings.model, "size": 100}]})
        payload = json.loads(request.content)
        assert payload["messages"][-1]["content"] == "问题：How many days?\n\n原文 S1：Six days."
        assert payload["format"]["$defs"]["Claim"]["properties"]["evidence_ids"]["items"]["enum"] == ["S1"]
        return httpx.Response(200, json={"message": {
            "content": '{"claims":[{"explanation":"A claim","evidence_ids":["S9"]}]}',
        }})

    settings = Settings(data=tmp_path)
    model = Companion(settings)
    model.client = lambda *_: httpx.Client(
        base_url=settings.ollama, transport=httpx.MockTransport(mock),
    )
    answer = model.explain("How many days?", [(Source(), "An unrelated event happens later.")])
    assert answer == {"state": "insufficient", "claims": [], "citations": {}}


def test_library_progress_and_scoped_txt_stream(local):
    client, auth = local
    raw = "Alpha was measured in UTC.\n\nRestricted appendix: specimen Zeta."
    book = client.post("/api/books", headers={**auth, "X-Book-Name": "scope.txt"}, content=raw.encode()).json()
    sha = book["sha"]
    assert client.put(f"/api/books/{sha}/progress", headers=auth, json={"page": 1, "top": 120, "left": 0}).is_success
    assert client.get("/api/books", headers=auth).json()[0]["top"] == 120
    response = client.post("/api/chat/stream", headers=auth, json={
        "sha": sha, "question": "UTC?", "through_offset": raw.index("\n"),
    })
    result = next(part for part in response.text.split("\n\n") if part.startswith("event: result\n"))
    answer = json.loads(result.split("\ndata: ")[1])
    assert answer["citations"]["S1"]["quote"] == "Alpha was measured in UTC."
    assert "Zeta" not in response.text
    assert client.delete(f"/api/books/{sha}", headers=auth).is_success
    assert client.get("/api/books", headers=auth).json() == []
    assert client.get(f"/api/books/{sha}/content", headers=auth).status_code == 404


def test_paragraphs_preserve_raw_offsets_for_windows_newlines():
    raw = "甲\r\n乙\r\n\r\n丙\n\n丁\r\r戊"
    assert [raw[start:end] for start, end in paragraph_spans(raw)] == ["甲\r\n乙", "丙", "丁", "戊"]


def test_book_subquestions_keep_independent_sources_and_report_missing(tmp_path):
    first, second = chunks("a" * 64, "出发日期是六月三日。\n\n航行持续两天。")
    questions = subquestions("哪天出发？航行几天？天气如何？")
    service = StreamChat(Settings(data=tmp_path), None, None)

    async def checked(client, question, ranked):
        return [(Claim(explanation=ranked[0].quote, evidence_ids=["S1"]), {"S1": ranked[0]})]

    async def no_rewrite(client, question):
        return question

    service.grounded_book_answer = checked
    service.rewrite = no_rewrite

    async def run():
        output = []
        async for frame in service.book_events(None, questions, [[first], [second], []], []):
            kind, body = frame.strip().split("\ndata: ")
            output.append((kind, json.loads(body)))
        return output

    frames = asyncio.run(run())
    claims = [data for event, data in frames if event == "event: claim"]
    assert claims[0]["citations"]["S1"]["start"] == first.start
    assert claims[1]["citations"]["S2"]["start"] == second.start
    assert frames[-1][1]["missing"] == 1


def test_book_answer_uses_only_server_supplied_excerpts(tmp_path):
    source, = chunks("a" * 64, "航行持续两天。第三天启程返航。")
    settings = Settings(data=tmp_path)
    service = StreamChat(settings, None, None)

    def mock(request):
        schema = json.loads(request.content)["format"]
        assert schema["properties"]["ids"]["items"]["enum"] == ["E1", "E2"]
        return httpx.Response(200, json={"message": {"content": '{"ids":["E1","E99"]}'}})

    async def run():
        async with httpx.AsyncClient(base_url=settings.ollama, transport=httpx.MockTransport(mock)) as client:
            return await service.grounded_book_answer(client, "航行几天？", [source])

    (claim, citations), = asyncio.run(run())
    assert claim.explanation == "航行持续两天。"
    assert citations == {"E1": source}


def test_book_evidence_keeps_a_reference_with_its_antecedent():
    raw = "她从小喜爱读书。\r\n这种爱好她保持了一生。后来她也开始写作。"
    source, = chunks("a" * 64, raw)
    lines = [quote for quote, _ in evidence_lines([source])]
    assert lines == ["她从小喜爱读书。\r\n这种爱好她保持了一生。", "后来她也开始写作。"]
    english, = chunks("b" * 64, "A branch blocked the gate for two minutes. Those minutes were excluded.")
    assert [quote for quote, _ in evidence_lines([english])] == [english.quote]
