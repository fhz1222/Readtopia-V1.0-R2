import json
from datetime import date, timedelta
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import Field, model_validator
from sqlalchemy import text

from .card_sources import card_source, recall_prompt
from .documents import Anchor, Ask, Input, read_sources
from .game import count, date_at, record

INTERVALS = (1, 3, 7, 14)
CARD_QUERY = """SELECT k.*, b.name AS title FROM knowledge_cards k JOIN books b USING(sha)"""


class Plant(Input):
    selection: list[Anchor] = Field(min_length=1, max_length=4)
    note: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def validate_selection(self):
        self.source_request()
        return self

    def source_request(self):
        return Ask(sha=self.selection[0].sha, question="收藏原文", selection=self.selection)


class Note(Input):
    note: str = Field(max_length=2000)


class Review(Input):
    request: UUID
    round: int = Field(ge=1)
    feedback: Literal["remembered", "fuzzy", "forgot", "skip"]


def discoveries(engine):
    with engine.connect() as conn:
        seen = set(conn.execute(text(
            "SELECT key FROM home_events WHERE kind='discovery_seen'"
        )).scalars())
        rows = conn.execute(text(
            """SELECT a.id, a.payload, b.name FROM anchors a JOIN books b USING(sha)
               ORDER BY a.id DESC"""
        )).mappings()
        unread, history, used = [], [], set()
        for row in rows:
            anchor = json.loads(row["payload"])
            key = card_source(anchor)
            if key in used:
                continue
            used.add(key)
            viewed = f"seen:{key}" in seen
            bucket = history if viewed else unread
            if len(bucket) < 3:
                bucket.append(dict(id=row["id"], title=row["name"], anchor=anchor,
                                   prompt=recall_prompt(anchor["quote"]), seen=viewed))
            if len(unread) == 3:
                break
        return (unread + history)[:3]


def public_card(row, day):
    anchor = json.loads(row["anchor"])
    return {key: row[key] for key in ("id", "title", "note", "due", "level", "round")} | {
        "anchor": anchor, "prompt": recall_prompt(anchor["quote"]),
        "quiz": json.loads(row["quiz"]) if row["quiz"] else None,
        "ready": row["due"] <= day and row["skipped"] != day,
        "skipped_today": row["skipped"] == day,
    }


def cards(game):
    day = date_at(game.clock())
    with game.engine.connect() as conn:
        rows = conn.execute(text(CARD_QUERY + " ORDER BY k.due, k.id")).mappings()
        return [public_card(row, day) for row in rows]


def reward(conn, state, day, kind, key, amount):
    if count(conn, kind, day) < 3 and record(conn, day, kind, key, amount):
        state["balance"] += amount
        return amount
    return 0


def plant(game, directory, req):
    def apply(conn, state, now):
        day = date_at(now)
        sources = read_sources(conn, directory, req.source_request())
        result = dict(ids=[], created=0, sunshine=0)
        for anchor, _ in sources:
            key = card_source(anchor.model_dump())
            params = dict(sha=anchor.sha, source=key, anchor=anchor.model_dump_json(),
                          note=req.note.strip(), day=day)
            new = conn.execute(text(
                """INSERT INTO knowledge_cards(sha,source,anchor,note,due)
                   VALUES(:sha,:source,:anchor,:note,:day) ON CONFLICT(source) DO NOTHING"""
            ), params).rowcount
            card_id = conn.execute(text("SELECT id FROM knowledge_cards WHERE source=:source"), params).scalar_one()
            if card_id not in result["ids"]:
                result["ids"].append(card_id)
            if new:
                result["created"] += 1
                result["sunshine"] += reward(conn, state, day, "collection_reward", f"collection:{key}", 2)
        return result

    return game.mutate(apply)["notice"]


def get_card(conn, card_id):
    row = conn.execute(text(CARD_QUERY + " WHERE k.id=:id"), {"id": card_id}).mappings().first()
    if row is None:
        raise HTTPException(404, "找不到这张卡片")
    return row


def edit_note(game, card_id, req):
    with game.engine.begin() as conn:
        conn.exec_driver_sql("BEGIN IMMEDIATE")
        conn.execute(text("UPDATE knowledge_cards SET note=:note WHERE id=:id"),
                     {"id": card_id, "note": req.note.strip()})
        return public_card(get_card(conn, card_id), date_at(game.clock()))


def review(game, card_id, req):
    def apply(conn, state, now):
        day = date_at(now)
        row = get_card(conn, card_id)
        params = dict(request=str(req.request), id=card_id, round=req.round, feedback=req.feedback, day=day)
        previous = conn.execute(text(
            "SELECT card, round, feedback FROM card_reviews WHERE request=:request"
        ), params).first()
        if previous:
            if tuple(previous) != (card_id, req.round, req.feedback):
                raise HTTPException(409, "该回顾标识已用于其他请求")
            return dict(card=public_card(row, day), sunshine=0)
        if row["round"] != req.round or not public_card(row, day)["ready"]:
            raise HTTPException(409, "这轮回顾已处理，请刷新知识花园")

        level, interval, sunshine = row["level"], row["interval"], 0
        if req.feedback == "skip":
            conn.execute(text("UPDATE knowledge_cards SET skipped=:day WHERE id=:id"), params)
        else:
            if req.feedback == "remembered":
                interval = INTERVALS[min(level, len(INTERVALS) - 1)]
                level = min(level + 1, len(INTERVALS))
            elif req.feedback == "forgot":
                interval, level = 1, 0
            due = (date.fromisoformat(day) + timedelta(days=interval)).isoformat()
            conn.execute(text(
                """UPDATE knowledge_cards SET level=:level, interval=:interval, due=:due, round=round+1,
                   skipped=NULL WHERE id=:id"""
            ), params | dict(level=level, interval=interval, due=due))
            sunshine = reward(conn, state, day, "review_reward", f"review:{card_id}:{req.round}", 3)
        conn.execute(text(
            "INSERT INTO card_reviews(request,card,round,feedback,day) VALUES(:request,:id,:round,:feedback,:day)"
        ), params)
        return dict(card=public_card(get_card(conn, card_id), day), sunshine=sunshine)

    return game.mutate(apply)["notice"]
