import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import text

from backend.app.config import NORMALIZATION
from backend.app.db import open_database
from backend.app.discovery import Discovery, Letter, NextLetter, candidate_batch, checked_letter, invalidate_page, set_full_scope, store_letter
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


@pytest.mark.parametrize("source, verified, accepted", [(["E9"], True, False), (["E1"], False, False), (["E1", "E2"], True, True)])
def test_draft_requires_valid_source_ids_and_semantic_check(discovery, source, verified, accepted):
    _, _, anchors = discovery
    replies = []

    def respond(request):
        replies.append(json.loads(request.content))
        if len(replies) % 2 == 1:
            result = {"title": "礼堂记录了哪些细节？", "hint": "看礼堂使用的记录。", "sources": source}
        else:
            result = {"audit": "核对原文", "issues": [] if verified else ["无依据"], "sources": source if verified else []}
        return httpx.Response(200, json={"message": {"content": json.dumps(result)}})

    async def run():
        async with httpx.AsyncClient(base_url="http://127.0.0.1", transport=httpx.MockTransport(respond)) as client:
            return await checked_letter(client, "test", [(anchor, False) for anchor in anchors], [])

    result = asyncio.run(run())
    assert bool(result) is accepted
    assert len(replies) == (1 if source == ["E9"] else (2 if accepted else 4))
    if result:
        assert result[0].body == "\n\n".join(anchor.quote for anchor in anchors)
        assert result[1] == [(anchor, False) for anchor in anchors]


def test_causal_title_is_retried_before_audit(discovery):
    _, _, anchors = discovery
    draft = {"sources": ["E1"], "title": "为什么用了两支计数器？", "hint": "留意两支计数器各自记录的内容。"}
    revised = draft | {"title": "两支计数器分别记录什么？"}
    replies = iter([draft, revised, {"audit": "原文分别说明了两支设备的用途。", "issues": [], "sources": ["E1"]}])

    async def run():
        transport = httpx.MockTransport(lambda request: httpx.Response(200, json={
            "message": {"content": json.dumps(next(replies))},
        }))
        async with httpx.AsyncClient(base_url="http://127.0.0.1", transport=transport) as client:
            return await checked_letter(client, "test", [(anchors[0], False)], [])

    letter, _ = asyncio.run(run())
    assert letter.title == revised["title"]
    assert letter.body == anchors[0].quote


def test_optional_reference_is_checked_before_dropping_it(discovery):
    _, _, anchors = discovery
    draft = {"sources": ["E1", "E2"], "title": "礼堂的设备和节目单分别记录了什么？", "hint": "看看活动用到的两种记录。"}
    first = {"audit": "建议保留 E1。", "issues": [], "sources": ["E1"]}
    reduced = {"audit": "只剩 E1 后，原文没有节目单。", "issues": ["缺少节目单依据"], "sources": []}
    replies = iter([draft, first, reduced])

    async def run():
        transport = httpx.MockTransport(lambda request: httpx.Response(200, json={
            "message": {"content": json.dumps(next(replies))},
        }))
        async with httpx.AsyncClient(base_url="http://127.0.0.1", transport=transport) as client:
            return await checked_letter(client, "test", [(anchor, False) for anchor in anchors], [])

    _, sources = asyncio.run(run())
    assert sources == [(anchor, False) for anchor in anchors]
