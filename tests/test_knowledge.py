import asyncio
from datetime import date, timedelta
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import text

from backend.app.db import open_database
from backend.app.documents import Anchor, BookAsk
from backend.app.knowledge import Collection, Note, Review, cards, collect, edit_note, review
from backend.app.retrieval import book_chunks

SHA = "b" * 64
QUOTES = ["原始段落 " + str(i) + " 描述了湖畔观察到的变化。" for i in range(5)]
CONTENT = "\r\n\r\n".join(QUOTES)


@pytest.fixture
def library(tmp_path):
    engine = open_database(tmp_path)
    (tmp_path / "books").mkdir()
    (tmp_path / "books" / (SHA + ".txt")).write_bytes(CONTENT.encode())
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO books VALUES (:sha, 'Book.txt', 'txt')"), {"sha": SHA})
    yield engine, tmp_path
    engine.dispose()


def anchor(i):
    quote = QUOTES[i]
    start = CONTENT.index(quote)
    end = start + len(quote)
    return Anchor(sha=SHA, version="txt-raw-v1", page=None, start=start, end=end,
                  quote=quote, before=CONTENT[max(0, start-48):start], after=CONTENT[end:end+48],
                  first=None, last=None, rects=[])


def test_collection_is_verified_deduplicated_and_keeps_notes(library):
    engine, directory = library
    assert collect(engine, directory, Collection(selection=[anchor(0)], note="第一条笔记")) == {
        "ids": [1], "created": 1,
    }
    assert collect(engine, directory, Collection(selection=[anchor(0)], note="覆盖")) == {
        "ids": [1], "created": 0,
    }
    assert cards(engine)[0]["note"] == "第一条笔记"
    assert edit_note(engine, 1, Note(note="新笔记"))["note"] == "新笔记"
    forged = anchor(4).model_copy(update={"quote": "假" + QUOTES[4][1:]})
    with pytest.raises(HTTPException, match="选文与文档版本不匹配"):
        collect(engine, directory, Collection(selection=[forged]))
    assert len(cards(engine)) == 1
    with engine.begin() as conn:
        assert conn.scalar(text("SELECT count(*) FROM home_events")) == 0
        conn.execute(text("DELETE FROM books WHERE sha=:sha"), {"sha": SHA})
    assert cards(engine) == []


def test_review_intervals_skip_and_retry(library):
    engine, directory = library
    today = date(2026, 12, 22)
    collect(engine, directory, Collection(selection=[anchor(0), anchor(1)]), today=today)
    skip = Review(request=uuid4(), round=1, feedback="skip")
    skipped = review(engine, 2, skip, today=today)
    assert skipped["card"]["skipped_today"]
    assert review(engine, 2, skip, today=today) == skipped
    with pytest.raises(HTTPException, match="这轮回顾已处理"):
        review(engine, 2, Review(request=uuid4(), round=1, feedback="remembered"), today=today)
    for round_number, interval in enumerate((1, 3, 7, 14, 14), 1):
        signal = Review(request=uuid4(), round=round_number, feedback="remembered")
        result = review(engine, 1, signal, today=today)
        assert result["card"]["due"] == (today + timedelta(days=interval)).isoformat()
        assert review(engine, 1, signal, today=today) == result
        with pytest.raises(HTTPException, match="已用于其他请求"):
            review(engine, 2, signal, today=today)
        today += timedelta(days=interval)
    assert all(card["ready"] for card in cards(engine, today=today))
    fuzzy = Review(request=uuid4(), round=6, feedback="fuzzy")
    assert review(engine, 1, fuzzy, today=today)["card"]["due"] == (today + timedelta(days=14)).isoformat()
    today += timedelta(days=14)
    forgot = Review(request=uuid4(), round=7, feedback="forgot")
    result = review(engine, 1, forgot, today=today)["card"]
    assert result["level"] == 0 and result["due"] == (today + timedelta(days=1)).isoformat()


def test_quiz_scope_stops_inside_the_saved_passage_for_txt_and_pdf(library):
    engine, directory = library
    ask = BookAsk(sha=SHA, question="出一道理解题")
    limit = anchor(1).end - 6
    txt = book_chunks(engine, directory, ask, through_anchor=anchor(1).model_copy(update={"end": limit}))
    assert any(item.quote == QUOTES[0] for item in txt)
    assert max(item.end for item in txt) == limit
    assert all(QUOTES[2] not in item.quote for item in txt)

    import json
    from backend.app.config import NORMALIZATION

    with engine.begin() as conn:
        conn.execute(text("UPDATE books SET kind='pdf' WHERE sha=:sha"), {"sha": SHA})
        for page in [1, 3, 4]:
            raw = QUOTES[page - 1]
            conn.execute(text("INSERT INTO pages(sha,page,version,payload) VALUES(:sha,:page,:version,:payload)"), {
                "sha": SHA, "page": page, "version": NORMALIZATION,
                "payload": json.dumps({"text": raw, "reverseMap": [[[0, i], [0, i+1]] for i in range(len(raw))]}),
            })
    pdf = book_chunks(engine, directory, ask, through_anchor=anchor(1).model_copy(
        update={"page": 3, "end": 10},
    ))
    assert [(item.page, item.quote) for item in pdf] == [(1, QUOTES[0]), (3, QUOTES[2][:10])]
from backend.app import card_quiz
from backend.app.companion import Claim


def test_quiz_retries_from_saved_passage_after_unrelated_draft(library, monkeypatch):
    engine, directory = library
    collection = anchor(1)
    req = card_quiz.PracticeRequest(selection=[collection])
    questions = iter(["人物为什么作出了之前的决定？", "这段写了什么变化？", "原文在哪里观察到变化？"])
    checked = []

    async def model_request(request):
        return httpx.Response(200, json={
            "message": {"content": card_quiz.Draft(question=next(questions)).model_dump_json()},
        })

    async def verify(client, question, sources, *, rules, focus):
        assert focus == collection.quote
        checked.append(sources)
        if len(checked) == 1:
            return []
        return [(Claim(explanation=collection.quote, evidence_ids=["E1"]), {"E1": collection})]

    create_client = httpx.AsyncClient
    monkeypatch.setattr(card_quiz.httpx, "AsyncClient",
                        lambda **options: create_client(transport=httpx.MockTransport(model_request), **options))
    monkeypatch.setattr(card_quiz, "select_context", lambda *_: [anchor(0), collection])
    chat = SimpleNamespace(
        settings=SimpleNamespace(ollama="http://127.0.0.1:11434", model="test", data=directory),
        companion=SimpleNamespace(status=lambda: {"state": "ready"}),
        queue=asyncio.Lock(), grounded_book_answer=verify,
    )
    result = asyncio.run(card_quiz.generate_quiz(chat, engine, req))
    assert checked == [[anchor(0), collection], [collection]]
    assert result["state"] == "ready"
    assert result["item"]["question"] == "这段写了什么变化？"
    assert result["item"]["evidence"] == [{"quote": collection.quote, "anchor": collection.model_dump()}]
    next_quiz = asyncio.run(card_quiz.generate_quiz(chat, engine, req))
    assert next_quiz["item"]["id"] != result["item"]["id"]
    assert len(card_quiz.practice_questions(engine)) == 2
    assert cards(engine) == []
