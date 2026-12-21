import re

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from backend.app.companion import Companion
from backend.app.config import Settings
from backend.app.main import create_app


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
        return httpx.Response(200, json={"message": {
            "content": '{"claims":[{"explanation":"A claim","evidence_ids":["S9"]}]}',
        }})

    settings = Settings(data=tmp_path)
    model = Companion(settings)
    model.client = lambda *_: httpx.Client(
        base_url=settings.ollama, transport=httpx.MockTransport(mock),
    )
    answer = model.explain("How many days?", [(Source(), "Six days.")])
    assert answer == {"state": "insufficient", "claims": [], "citations": {}}
