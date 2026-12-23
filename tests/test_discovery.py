import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy import text

from backend.app.config import NORMALIZATION
from backend.app.db import open_database
from backend.app.discovery import Discovery, Letter, NextLetter, candidate_batch, checked_letter, invalidate_page, set_full_scope, source_cues, store_letter
from backend.app.documents import verify_sources
from backend.app.retrieval import Retriever, chunks


@pytest.fixture
def discovery(tmp_path):
    engine = open_database(tmp_path)
    sha = "c" * 64
    raw = ("礼堂安装了两支同型号的计数器，一支统计入口，另一支用来核对观众实际通过的次数。\r\n\r\n"
           "演出结束后，管理员在窗边找到了一个蓝色的纸袋，纸袋里放着第二天的活动安排与节目单。")
    books = tmp_path / "books"
    books.mkdir()
    (books / (sha + ".txt")).write_bytes(raw.encode())
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO books VALUES (:sha, '礼堂.txt', 'txt')"), {"sha": sha})
    chat = SimpleNamespace(settings=SimpleNamespace(data=tmp_path))
    service = Discovery(engine, chat)
    yield service, sha, list(chunks(sha, raw))
    engine.dispose()


def test_txt_boundary_and_full_book_opt_in(discovery):
    service, sha, anchors = discovery
    path = service.chat.settings.data
    assert service.material()[1] == []
    with service.engine.begin() as conn:
        verify_sources(conn, path, sha, anchors[:1], remember=True)
    retriever = Retriever()
    retriever.unavailable = True
    book = service.material()[1][0]
    batch, _ = candidate_batch(service.engine, path, retriever, book)
    assert batch == [(anchors[0], False)]
    set_full_scope(service.engine, sha, True)
    batch, _ = candidate_batch(service.engine, path, retriever, service.material()[1][0])
    assert set((anchor.quote, full) for anchor, full in batch) == {(anchors[0].quote, False), (anchors[1].quote, True)}


def test_pdf_uses_indexed_read_pages_and_invalidates_changed_sources(discovery):
    service, sha, anchors = discovery
    directory = service.chat.settings.data
    (directory / "books" / (sha + ".pdf")).touch()
    with service.engine.begin() as conn:
        conn.execute(text("UPDATE books SET kind='pdf' WHERE sha=:sha"), {"sha": sha})
        conn.execute(text("INSERT INTO reading_progress(sha,page,top,left) VALUES(:sha,3,0,0)"), {"sha": sha})
        for page, anchor in zip([1, 3], anchors):
            raw = anchor.quote
            conn.execute(text("INSERT INTO pages VALUES (:sha,:page,:version,:payload)"), {
                "sha": sha, "page": page, "version": NORMALIZATION,
                "payload": json.dumps({"text": raw, "reverseMap": [[[0, i], [0, i + 1]] for i in range(len(raw))]}),
            })
    batch, _ = candidate_batch(service.engine, directory, Retriever(), service.material()[1][0])
    assert [(anchor.page, full) for anchor, full in batch] == [(1, False)]
    draft = Letter(title="计数器是怎么分工的？", hint="看入口和核对方式。", sources=["E1"], body=anchors[0].quote)
    assert store_letter(service.engine, directory, draft, batch)
    with service.engine.begin() as conn:
        conn.execute(text("UPDATE pages SET payload=json_set(payload,'$.text','') WHERE page=1"))
        invalidate_page(conn, directory, sha, 1)
    assert service.snapshot()["current"] is None


def test_cache_history_dedup_and_source_deletion(discovery):
    service, sha, anchors = discovery
    directory = service.chat.settings.data
    title = "两支计数器各自负责什么？"
    letter = Letter(title=title, hint="看看计数器的分工。", sources=["E1"], body="一支用于核对通过次数。")
    assert store_letter(service.engine, directory, letter, [(anchors[0], False)])
    first = service.snapshot()["current"]
    assert first["title"] == title
    assert len(service.snapshot()["examples"]) == 8
    assert not store_letter(service.engine, directory, letter.model_copy(update={"title": "礼堂有哪些计数规则？"}), [(anchors[0], False)])
    assert not store_letter(service.engine, directory, letter, [(anchors[1], False)])
    second = letter.model_copy(update={"title": "蓝色的纸袋里有什么？"})
    assert not store_letter(service.engine, directory, second, [(anchors[1], True)])
    set_full_scope(service.engine, sha, True)
    assert store_letter(service.engine, directory, second, [(anchors[1], True)])
    assert service.snapshot()["has_next"]
    next_request = NextLetter(current=first["id"])
    switched = service.snapshot(next_request)
    assert [item["title"] for item in switched["history"]] == [second.title, first["title"]]
    assert service.snapshot(next_request) == switched
    set_full_scope(service.engine, sha, False)
    assert service.snapshot()["history"] == [first]
    with service.engine.begin() as conn:
        conn.execute(text("DELETE FROM books WHERE sha=:sha"), {"sha": sha})
    assert service.snapshot()["history"] == []


def model_replies(anchors, replies):
    encoded = iter(replies)

    async def run():
        transport = httpx.MockTransport(lambda request: httpx.Response(200, json={
            "message": {"content": json.dumps(next(encoded))},
        }))
        async with httpx.AsyncClient(base_url="http://127.0.0.1", transport=transport) as client:
            return await checked_letter(client, "test", [(anchor, False) for anchor in anchors], [])

    return asyncio.run(run())


def test_model_cannot_write_an_unsupported_headline(discovery):
    _, _, anchors = discovery
    choice = {"cue": "C1", "focus": "method"}
    with pytest.raises(ValidationError):
        model_replies(anchors, [choice | {"title": "为什么计数器连续十天排除了这段记录？"}])
    assert model_replies(anchors, [choice | {"cue": "C99"}]) is None
    letter, sources = model_replies(anchors, [choice])
    cue = letter.title.split("「", 1)[1].split("」", 1)[0]
    assert cue in anchors[0].quote
    assert letter.body == anchors[0].quote
    assert sources == [(anchors[0], False)]


def test_literal_cues_do_not_split_numbers_or_words():
    quote = "The station reported a reference reading of 12345.67 with the probe immersed before collecting the data."
    for cue in source_cues(quote):
        assert cue in quote
        assert not cue.endswith(("1234", "12345", "12345.6"))
    quote = "共有六个无雨日参加记录。阴天和有风日的情况尚未采集，也无法从这批观测中判断。"
    assert all("连续" not in cue and cue in quote for cue in source_cues(quote))
    quote = "兄弟俩小时候常到花园玩（叙述者把这一段当作预兆，但当时没人这么想）。他们会沿河找岩洞。"
    assert source_cues(quote) == ["他们会沿河找岩洞"]


@pytest.mark.parametrize("related", (True, False))
def test_two_sources_require_a_relevance_check(discovery, related):
    _, sha, _ = discovery
    anchors = list(chunks(sha, "两支计数器分别记录通过人数与回访人数。入场测试在礼堂入口举行。\n\n"
                              "礼堂的计数器每天会用同一组人工计数核对误差，以便比较设备读数。"))
    choice = {"cue": "C1", "focus": "comparison"}
    letter, sources = model_replies(anchors, [choice, {"source": "E2" if related else "none"}])
    expected = anchors if related else anchors[:1]
    assert sources == [(anchor, False) for anchor in expected]
    assert letter.body == "\n\n".join(anchor.quote for anchor in expected)
    assert ("另一处原文" in letter.title) is related


def test_old_generated_titles_leave_current_history_and_queue(discovery):
    service, sha, anchors = discovery
    for i, anchor in enumerate(anchors):
        letter = Letter(title=f"礼堂记录了什么细节{i}？", hint="看看原文。", sources=["E1"], body=anchor.quote)
        assert store_letter(service.engine, service.chat.settings.data, letter, [(anchor, False)])
    with service.engine.begin() as conn:
        conn.execute(text("UPDATE discovery_letters SET rule_version=1"))
    snapshot = service.snapshot()
    assert snapshot["current"] is None and not snapshot["history"] and not snapshot["has_next"]
    assert service.material()[0] == 0
    with service.engine.begin() as conn:
        conn.execute(text("UPDATE discovery_letters SET rule_version=0 WHERE id=1"))
    assert service.snapshot()["current"]["id"] == 1
