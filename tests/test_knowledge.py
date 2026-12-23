import asyncio
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import text

from backend.app.db import open_database
from backend.app.documents import Anchor, BookAsk
from backend.app.game import Action, Game, date_at
from backend.app.knowledge import Note, Plant, Review, cards, discoveries, edit_note, plant, review
from backend.app.retrieval import book_chunks

SHA = "b" * 64
QUOTES = ["原始段落 " + str(i) + " 描述了湖畔观察到的变化。" for i in range(5)]
CONTENT = "\r\n\r\n".join(QUOTES)


@pytest.fixture
def garden(tmp_path):
    engine = open_database(tmp_path)
    (tmp_path / "books").mkdir()
    (tmp_path / "books" / (SHA + ".txt")).write_bytes(CONTENT.encode())
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO books VALUES (:sha, 'Book.txt', 'txt')"), {"sha": SHA})
    clock = [datetime(2026, 12, 22, 12).timestamp()]
    yield Game(engine, lambda: clock[0]), tmp_path, clock
    engine.dispose()


def anchor(i):
    quote = QUOTES[i]
    start = CONTENT.index(quote)
    end = start + len(quote)
    return Anchor(sha=SHA, version="txt-raw-v1", page=None, start=start, end=end,
                  quote=quote, before=CONTENT[max(0, start-48):start], after=CONTENT[end:end+48],
                  first=None, last=None, rects=[])


def test_verified_discoveries_prefer_unread_and_plant_rewards_are_capped(garden):
    game, directory, _ = garden
    assert discoveries(game.engine) == []
    assert plant(game, directory, Plant(selection=[anchor(0)], note="第一条笔记"))["sunshine"] == 2
    first = discoveries(game.engine)[0]
    game.command(Action(id=uuid4(), action="card_open", sha=SHA, card=first["id"]))
    for i in range(1, 3):
        assert plant(game, directory, Plant(selection=[anchor(i)]))["sunshine"] == 2
    ranked = discoveries(game.engine)
    assert [card["seen"] for card in ranked] == [False, False, True]
    assert ranked[2]["id"] == first["id"]
    assert plant(game, directory, Plant(selection=[anchor(3)]))["sunshine"] == 0
    assert [card["anchor"]["quote"] for card in discoveries(game.engine)] == QUOTES[3:0:-1]
    assert plant(game, directory, Plant(selection=[anchor(0)], note="覆盖")) == {
        "ids": [1], "created": 0, "sunshine": 0,
    }
    assert cards(game)[0]["note"] == "第一条笔记"
    assert edit_note(game, 1, Note(note="新笔记"))["note"] == "新笔记"
    forged = anchor(4).model_copy(update={"quote": "假" + QUOTES[4][1:]})
    with pytest.raises(HTTPException, match="选文与文档版本不匹配"):
        plant(game, directory, Plant(selection=[forged]))
    assert len(cards(game)) == 4
    assert game.snapshot()["balance"] == 16
    with game.engine.begin() as conn:
        conn.execute(text("DELETE FROM books WHERE sha=:sha"), {"sha": SHA})
    assert cards(game) == [] and discoveries(game.engine) == []


def test_review_intervals_skip_retry_and_daily_rewards(garden):
    game, directory, clock = garden
    for i in range(5):
        plant(game, directory, Plant(selection=[anchor(i)]))
    skip = Review(request=uuid4(), round=1, feedback="skip")
    assert review(game, 5, skip)["card"]["skipped_today"]
    assert review(game, 5, skip)["sunshine"] == 0
    with pytest.raises(HTTPException, match="这轮回顾已处理"):
        review(game, 5, Review(request=uuid4(), round=1, feedback="remembered"))
    remember = Review(request=uuid4(), round=1, feedback="remembered")
    reviewed = review(game, 1, remember)
    assert reviewed["sunshine"] == 3 and reviewed["card"]["due"] == "2026-12-23"
    assert review(game, 1, remember)["sunshine"] == 0
    with pytest.raises(HTTPException, match="已用于其他请求"):
        review(game, 2, remember)
    for card, earned in [(2, 3), (3, 3), (4, 0)]:
        assert review(game, card, Review(request=uuid4(), round=1, feedback="forgot"))["sunshine"] == earned
    assert game.snapshot()["balance"] == 25
    clock[0] += 86400
    assert cards(game)[0]["ready"]  # skipped card is due again
    for round_number, interval in enumerate((3, 7, 14, 14), 2):
        signal = Review(request=uuid4(), round=round_number, feedback="remembered")
        result = review(game, 1, signal)
        expected = date.fromisoformat(date_at(clock[0])) + timedelta(days=interval)
        assert result["card"]["due"] == expected.isoformat()
        clock[0] += interval * 86400
    signal = Review(request=uuid4(), round=6, feedback="fuzzy")
    assert review(game, 1, signal)["card"]["due"] == (
        date.fromisoformat(date_at(clock[0])) + timedelta(days=14)
    ).isoformat()
    clock[0] += 14 * 86400
    result = review(game, 1, Review(request=uuid4(), round=7, feedback="forgot"))
    assert result["card"]["level"] == 0
    assert result["card"]["due"] == (date.fromisoformat(date_at(clock[0])) + timedelta(days=1)).isoformat()


def test_quiz_scope_stops_inside_the_saved_passage_for_txt_and_pdf(garden):
    game, directory, _ = garden
    ask = BookAsk(sha=SHA, question="出一道理解题")
    limit = anchor(1).end - 6
    txt = book_chunks(game.engine, directory, ask, through_anchor=anchor(1).model_copy(update={"end": limit}))
    assert any(item.quote == QUOTES[0] for item in txt)
    assert max(item.end for item in txt) == limit
    assert all(QUOTES[2] not in item.quote for item in txt)

    import json
    from backend.app.config import NORMALIZATION

    with game.engine.begin() as conn:
        conn.execute(text("UPDATE books SET kind='pdf' WHERE sha=:sha"), {"sha": SHA})
        for page in [1, 3, 4]:
            raw = QUOTES[page - 1]
            conn.execute(text("INSERT INTO pages(sha,page,version,payload) VALUES(:sha,:page,:version,:payload)"), {
                "sha": SHA, "page": page, "version": NORMALIZATION,
                "payload": json.dumps({"text": raw, "reverseMap": [[[0, i], [0, i+1]] for i in range(len(raw))]}),
            })
    pdf = book_chunks(game.engine, directory, ask, through_anchor=anchor(1).model_copy(
        update={"page": 3, "end": 10},
    ))
    assert [(item.page, item.quote) for item in pdf] == [(1, QUOTES[0]), (3, QUOTES[2][:10])]
from backend.app import card_quiz
from backend.app.companion import Claim


def test_quiz_retries_from_saved_passage_after_unrelated_draft(garden, monkeypatch):
    game, directory, _ = garden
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
    result = asyncio.run(card_quiz.generate_quiz(chat, game, req))
    assert checked == [[anchor(0), collection], [collection]]
    assert result["state"] == "ready"
    assert result["item"]["question"] == "这段写了什么变化？"
    assert result["item"]["evidence"] == [{"quote": collection.quote, "anchor": collection.model_dump()}]
    next_quiz = asyncio.run(card_quiz.generate_quiz(chat, game, req))
    assert next_quiz["item"]["id"] != result["item"]["id"]
    assert len(card_quiz.practice_questions(game.engine)) == 2
    assert cards(game) == [] and discoveries(game.engine) == []
    assert game.snapshot()["balance"] == 10
