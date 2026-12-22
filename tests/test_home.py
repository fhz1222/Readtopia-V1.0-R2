import json
from datetime import datetime
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import text

from backend.app.db import open_database
from backend.app.game import Action, Game, Reading, date_at, record, ribbon, save, source_key, state_from

BOOK = "a" * 64
SECOND = "b" * 64


class Clock:
    now = datetime(2026, 12, 22, 12).timestamp()

    def __call__(self):
        return self.now


@pytest.fixture
def home(tmp_path):
    engine = open_database(tmp_path)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO books VALUES (:sha, 'Book.txt', 'txt')"), [{"sha": BOOK}, {"sha": SECOND}])
    yield Game(engine, Clock())
    engine.dispose()


def act(game, name, **kwargs):
    return game.command(Action(id=uuid4(), action=name, **kwargs))


def ping(game, tab, *, active=True, remaining=180, sha=BOOK):
    return game.reading(Reading(tab=tab, sha=sha, active=active, active_until=remaining))


def spend_time_reading(game, seconds, tab=None):
    tab = tab or uuid4()
    ping(game, tab)
    for _ in range(seconds // 10):
        game.clock.now += 10
        ping(game, tab)
    return game.snapshot()


def test_reading_tracks_one_foreground_window_and_enforces_daily_limit(home):
    a, b = uuid4(), uuid4()
    ping(home, a, remaining=15)
    home.clock.now += 10
    assert ping(home, b)["reading"] == 0
    home.clock.now += 9
    assert ping(home, a, active=False, remaining=0)["reading"] == 15
    assert ping(home, b)["reading"] == 15
    home.clock.now += 900
    assert ping(home, b)["reading"] == 15  # no catch-up for an inactive process
    state = spend_time_reading(home, 2100, b)
    assert state["reading"] == 2115
    assert state["reading_sunshine"] == 30 and state["balance"] == 40
    assert state["carry"] == 15
    assert next(animal for animal in state["animals"] if animal["id"] == "chestnut")["points"] == 0
    home.clock.now += 86400
    assert home.snapshot()["reading_sunshine"] == 0


def test_crops_mature_offline_and_stale_harvest_cannot_pay_twice(home):
    buy = Action(id=uuid4(), action="buy", item="sunflower")
    assert home.command(buy)["balance"] == 4
    assert home.command(buy)["inventory"]["sunflower"] == 2
    first = act(home, "plant", item="sunflower", plot=1)["plots"][0]
    with pytest.raises(HTTPException, match="尚未成熟"):
        act(home, "harvest", plot=1, planting=first["id"])
    home.clock.now += 900
    harvest = Action(id=uuid4(), action="harvest", plot=1, planting=first["id"])
    received = home.command(harvest)
    assert received["balance"] == 14
    assert "蛋黄" in received["notice"] and home.command(harvest)["balance"] == 14
    assert act(home, "water", item="yolk")["animals"][4]["points"] == 2
    assert act(home, "water", item="yolk")["animals"][4]["points"] == 2
    for i in range(3):
        if not home.snapshot()["inventory"]["sunflower"]:
            act(home, "buy", item="sunflower")
        crop = act(home, "plant", item="sunflower", plot=1)["plots"][0]
        with pytest.raises(HTTPException, match="地块已变化"):
            act(home, "harvest", plot=1, planting=first["id"])
        home.clock.now += 900
        next_state = act(home, "harvest", plot=1, planting=crop["id"])
        assert next_state["sunflower_remaining"] == max(0, 1 - i)
    assert next_state["inventory"]["flowers"] == 1
    assert next_state["reading"] == 0
    carrot = act(home, "plant", item="carrot", plot=2)["plots"][1]
    home.clock.now += 300
    state = act(home, "harvest", plot=2, planting=carrot["id"])
    assert state["inventory"]["carrots"] == 1 and "糯米" in state["notice"]
    assert state["free_seed"]
    act(home, "free_seed")
    with pytest.raises(HTTPException):
        act(home, "free_seed")


def test_companion_rewards_and_document_interactions(home):
    assert act(home, "pet", item="mochi")["animals"][0]["points"] == 1
    assert act(home, "pet", item="mochi")["animals"][0]["points"] == 1
    act(home, "companion", item="mochi")
    assert spend_time_reading(home, 600)["animals"][0]["points"] == 3
    fields = dict(sha=BOOK, start=0, end=4)
    with pytest.raises(HTTPException, match="尚未完成"):
        act(home, "source_open", **fields)
    with home.engine.begin() as conn:
        record(conn, date_at(home.clock()), "explained", source_key(BOOK, None, 0, 4))
        anchor = fields | {"version": "txt-raw-v1", "page": None}
        conn.execute(text("INSERT INTO anchors(sha,payload) VALUES(:sha,:payload)"), {"sha": BOOK, "payload": json.dumps(anchor)})
        conn.execute(text("INSERT INTO reading_progress (sha,page,top,left) VALUES (:sha,1,50,0)"), {"sha": BOOK})
    assert act(home, "source_open", **fields)["animals"][0]["points"] == 5
    assert act(home, "source_open", **fields)["animals"][0]["points"] == 5
    assert act(home, "card_open", card=1, sha=BOOK)["animals"][2]["points"] == 2
    act(home, "bookmark_open", sha=BOOK)
    with home.engine.begin() as conn:
        state = state_from(conn)
        assert not ribbon(conn, state, date_at(home.clock()), BOOK, 1, 600)
        conn.execute(text("UPDATE reading_progress SET top=600 WHERE sha=:sha"), {"sha": BOOK})
        save(conn, state)
    assert act(home, "bookmark_advance", sha=BOOK)["animals"][1]["points"] == 2
    act(home, "finish_book", sha=BOOK)
    assert act(home, "finish_book", sha=BOOK)["animals"][5]["points"] is None
    assert act(home, "finish_book", sha=SECOND)["animals"][5]["points"] == 0


def test_bookmark_purchase_and_free_seed_do_not_spend_twice(home):
    with pytest.raises(HTTPException, match="阳光不足"):
        act(home, "buy", item="lake")
    spend_time_reading(home, 1500)
    state = act(home, "buy", item="lake")
    assert state["balance"] == 0 and state["bookmark_style"] == "lake"
    with pytest.raises(HTTPException):
        act(home, "buy", item="lake")
    assert act(home, "bookmark_style", item="plain")["balance"] == 0
    assert act(home, "bookmark_style", item="lake")["balance"] == 0


def test_companion_time_starts_when_the_invitation_is_accepted(home):
    tab = uuid4()
    ping(home, tab)
    home.clock.now += 8
    act(home, "companion", item="moss")
    home.clock.now += 2
    state = ping(home, tab)
    assert state["reading"] == 10 and state["companion_seconds"] == 2

