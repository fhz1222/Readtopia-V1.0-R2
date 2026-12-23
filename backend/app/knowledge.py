import json
from datetime import date, timedelta
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import Field, model_validator
from sqlalchemy import text

from .card_sources import card_source
from .config import MAX_SOURCE_LENGTH
from .documents import Anchor, Input, verify_sources

INTERVALS = (1, 3, 7, 14)
CARD_QUERY = """SELECT k.*, b.name AS title FROM knowledge_cards k JOIN books b USING(sha)"""


class Collection(Input):
    selection: list[Anchor] = Field(min_length=1, max_length=4)
    note: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def validate_selection(self):
        if any(anchor.sha != self.selection[0].sha for anchor in self.selection):
            raise ValueError("收藏原文须来自同一份文档")
        if sum(len(anchor.quote) for anchor in self.selection) > MAX_SOURCE_LENGTH:
            raise ValueError("选文过长")
        return self


class Note(Input):
    note: str = Field(max_length=2000)


class Review(Input):
    request: UUID
    round: int = Field(ge=1)
    feedback: Literal["remembered", "fuzzy", "forgot", "skip"]


def public_card(row, day):
    anchor = json.loads(row["anchor"])
    return {key: row[key] for key in ("id", "title", "note", "due", "level", "round")} | {
        "anchor": anchor,
        "ready": row["due"] <= day and row["skipped"] != day,
        "skipped_today": row["skipped"] == day,
    }


def cards(engine, *, today=None):
    day = (today or date.today()).isoformat()
    with engine.connect() as conn:
        rows = conn.execute(text(CARD_QUERY + " ORDER BY k.due, k.id")).mappings()
        return [public_card(row, day) for row in rows]


def collect(engine, directory, req, *, today=None):
    day = (today or date.today()).isoformat()
    with engine.begin() as conn:
        conn.exec_driver_sql("BEGIN IMMEDIATE")
        sources = verify_sources(conn, directory, req.selection[0].sha, req.selection, remember=True)
        result = dict(ids=[], created=0)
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
        return result


def get_card(conn, card_id):
    row = conn.execute(text(CARD_QUERY + " WHERE k.id=:id"), {"id": card_id}).mappings().first()
    if row is None:
        raise HTTPException(404, "找不到这张卡片")
    return row


def edit_note(engine, card_id, req, *, today=None):
    with engine.begin() as conn:
        conn.exec_driver_sql("BEGIN IMMEDIATE")
        conn.execute(text("UPDATE knowledge_cards SET note=:note WHERE id=:id"),
                     {"id": card_id, "note": req.note.strip()})
        return public_card(get_card(conn, card_id), (today or date.today()).isoformat())


def review(engine, card_id, req, *, today=None):
    day = (today or date.today()).isoformat()
    with engine.begin() as conn:
        conn.exec_driver_sql("BEGIN IMMEDIATE")
        row = get_card(conn, card_id)
        params = dict(request=str(req.request), id=card_id, round=req.round, feedback=req.feedback, day=day)
        previous = conn.execute(text(
            "SELECT card, round, feedback FROM card_reviews WHERE request=:request"
        ), params).first()
        if previous:
            if tuple(previous) != (card_id, req.round, req.feedback):
                raise HTTPException(409, "该回顾标识已用于其他请求")
            return dict(card=public_card(row, day))
        if row["round"] != req.round or not public_card(row, day)["ready"]:
            raise HTTPException(409, "这轮回顾已处理，请刷新摘录列表")

        level, interval = row["level"], row["interval"]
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
        conn.execute(text(
            "INSERT INTO card_reviews(request,card,round,feedback,day) VALUES(:request,:id,:round,:feedback,:day)"
        ), params)
        return dict(card=public_card(get_card(conn, card_id), day))
