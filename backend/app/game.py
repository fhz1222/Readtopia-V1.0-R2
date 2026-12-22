import json
import math
import time
import uuid
from datetime import datetime, timedelta
from typing import Literal

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import text

from .card_sources import card_source
from .documents import Digest, Input, find_book

CROPS = {"sunflower": {"price": 6, "seconds": 900, "name": "向日葵"},
         "carrot": {"price": 4, "seconds": 300, "name": "胡萝卜"}}
ANIMALS = {
    "mochi": ("麻薯", "小橘猫", "初始相遇", "爪印落在你刚刚回看的原句旁。", "它蜷在第一摞书上，听见了你的翻页声。"),
    "moss": ("鹿苔", "梅花鹿", "初始相遇", "青色缎带替你标记了新的阅读位置。", "初次相见时，它闻了闻被风吹开的书页。"),
    "blue": ("小蓝", "孔雀雏鸟", "初始相遇", "小蓝在原文旁留下一枚蓝色羽毛。", "清早，它跟着湖面反射的光跳上了栏杆。"),
    "sesame": ("芝麻", "小刺猬", "傍晚阅读一次，或累计阅读 60 分钟", "", "落叶动了动，先探出来的是一只小鼻尖。"),
    "yolk": ("蛋黄", "小鸭", "首次收获向日葵", "小脚印一直延伸到水盆边。", "向日葵刚摘下，它就踢着大脚蹼跑到了露台。"),
    "tea": ("赤茶", "小狐狸", "读完两本书，或累计阅读 180 分钟", "", "它伏在树下，等你合上当天最后一本书。"),
    "chestnut": ("栗子", "小松鼠", "累计阅读 30 分钟", "", "它把一颗坚果藏在你最常坐的椅子旁。"),
    "rice": ("糯米", "小白兔", "首次收获胡萝卜", "", "泥土刚松动，一对长耳朵就从花盆后升了起来。"),
}
COLORS = dict(zip(ANIMALS, ("#c67041", "#327867", "#416b9f", "#986b48", "#b28628", "#ae5737", "#866342", "#8b708b")))
LEASE_SECONDS = 20


class Action(Input):
    id: uuid.UUID
    action: Literal["buy", "free_seed", "plant", "harvest", "bookmark_style", "pet",
                    "companion", "water", "bookmark_open", "card_open", "source_open", "finish_book",
                    "bookmark_advance"]
    item: str | None = Field(default=None, max_length=70)
    plot: int | None = Field(default=None, ge=1, le=6)
    planting: uuid.UUID | None = None
    sha: Digest | None = None
    card: int | None = Field(default=None, gt=0)
    page: int | None = Field(default=None, ge=1, le=10_000)
    start: int | None = Field(default=None, ge=0)
    end: int | None = Field(default=None, gt=0)


class Reading(Input):
    tab: uuid.UUID
    sha: Digest
    active: bool
    active_until: int = Field(ge=0, le=180)


def event_exists(conn, key):
    return conn.execute(text("SELECT detail FROM home_events WHERE key=:key"), {"key": key}).first()


def record(conn, day, kind, key, delta=0, detail=None):
    return conn.execute(text(
        "INSERT OR IGNORE INTO home_events(key,day,kind,delta,detail) VALUES(:key,:day,:kind,:delta,:detail)"
    ), dict(key=key, day=day, kind=kind, delta=delta, detail=detail)).rowcount == 1


def count(conn, kind, day=None):
    query = "SELECT count(*) FROM home_events WHERE kind=:kind"
    if day is not None:
        query += " AND day=:day"
    return conn.execute(text(query), {"kind": kind, "day": day}).scalar_one()


def state_from(conn):
    return json.loads(conn.execute(text("SELECT payload FROM home_state WHERE id=1")).scalar_one())


def save(conn, state):
    conn.execute(text("UPDATE home_state SET payload=:payload WHERE id=1"), {"payload": json.dumps(state)})


def date_at(now):
    return datetime.fromtimestamp(now).date().isoformat()


def meet(state, animal):
    if animal in state["animals"]:
        return False
    state["animals"][animal] = 0
    return True


def bond(conn, state, day, animal, kind, points):
    if record(conn, day, "animal", f"animal:{day}:{animal}:{kind}"):
        state["animals"][animal] = min(100, state["animals"][animal] + points)


def source_key(sha, page, start, end):
    return f"explained:{sha}:{page}:{start}:{end}"


def ribbon(conn, state, day, sha, page, top, *, screen_advanced=False):
    waiting = state["bookmark_wait"]
    if waiting and waiting["sha"] == sha:
        advanced = (waiting["kind"] == "pdf" and page > waiting["page"]) or (
            screen_advanced and top > waiting["top"])
        if advanced:
            bond(conn, state, day, "moss", "special", 2)
            state["bookmark_wait"] = None
            state["ribbon"] = {"sha": sha, "page": page, "top": top}
            return True
    return False


def visible_state(conn, state, now):
    day = date_at(now)
    animals = []
    for key, (name, species, condition, feedback, story) in ANIMALS.items():
        points = state["animals"].get(key)
        animals.append({
            "id": key, "name": name, "species": species, "condition": condition, "points": points,
            "color": COLORS[key], "feedback": feedback, "story": story if points is not None and points >= 60 else "",
            "welcome": f"{name}认出了你，往你的书边靠了靠。" if points is not None and points >= 10 else "",
        })
    return {key: state[key] for key in (
        "balance", "inventory", "plots", "reading", "carry", "companion", "bookmark_owned", "bookmark_style",
    )} | {
        "now": now, "animals": animals, "sunflower_remaining": max(0, 3 - count(conn, "sunflower_reward", day)),
        "reading_sunshine": 5 * count(conn, "reading_reward", day),
        "free_seed": not (state["inventory"]["sunflower"] or state["inventory"]["carrot"] or any(state["plots"])
                          or event_exists(conn, "free:" + day)),
        "companion_seconds": state["companion_seconds"] if state["companion_day"] == day else 0,
        "ribbon": state.get("ribbon"),
    }


class Game:
    def __init__(self, engine, clock=None):
        self.engine = engine
        self.clock = clock or time.time

    def snapshot(self):
        with self.engine.connect() as conn:
            conn.exec_driver_sql("BEGIN")
            return visible_state(conn, state_from(conn), self.clock())

    def mutate(self, apply):
        with self.engine.begin() as conn:
            conn.exec_driver_sql("BEGIN IMMEDIATE")
            now = self.clock()
            state = state_from(conn)
            notice = apply(conn, state, now)
            save(conn, state)
            return visible_state(conn, state, now) | {"notice": notice}

    def command(self, req):
        def apply(conn, state, now):
            key = f"command:{req.id}"
            fingerprint = req.model_dump_json()
            if previous := event_exists(conn, key):
                prior = json.loads(previous.detail)
                if prior["fingerprint"] != fingerprint:
                    raise HTTPException(409, "该操作标识已用于其他请求")
                return prior["notice"]
            day = date_at(now)
            notice = self.perform(conn, state, now, day, req)
            record(conn, day, "command", key, detail=json.dumps({"fingerprint": fingerprint, "notice": notice}))
            return notice

        return self.mutate(apply)

    def perform(self, conn, state, now, day, req):
        action, item = req.action, req.item
        inventory = state["inventory"]
        if action == "buy":
            if item in CROPS:
                price = CROPS[item]["price"]
            elif item == "lake" and not state["bookmark_owned"]:
                price = 35
            else:
                raise HTTPException(409, "兑换项不可用或已拥有")
            if state["balance"] < price:
                raise HTTPException(409, "阳光不足")
            state["balance"] -= price
            record(conn, day, "purchase", f"purchase:{req.id}", -price)
            if item == "lake":
                state["bookmark_owned"] = True
                state["bookmark_style"] = "lake"
            else:
                inventory[item] += 1
            return "兑换成功"

        if action == "free_seed":
            if not visible_state(conn, state, now)["free_seed"]:
                raise HTTPException(409, "暂无免费补领名额")
            inventory["sunflower"] += 1
            record(conn, day, "free_seed", "free:" + day)
            return "已补领一颗向日葵种子"

        if action in {"plant", "harvest"}:
            if req.plot is None:
                raise HTTPException(422, "请选择地块")
            position = req.plot - 1
            current = state["plots"][position]
            if action == "plant":
                if current or item not in CROPS or not inventory[item]:
                    raise HTTPException(409, "地块已有作物或种子不足")
                inventory[item] -= 1
                state["plots"][position] = {"crop": item, "id": str(req.id), "matures": now + CROPS[item]["seconds"]}
                return f"已播种{CROPS[item]['name']}"
            if not current or current["id"] != str(req.planting):
                raise HTTPException(409, "这轮作物已收获或地块已变化")
            if now < current["matures"]:
                raise HTTPException(409, "作物尚未成熟")
            return self.harvest(conn, state, day, position, current)

        if action == "bookmark_style":
            available = {"plain"} | ({"lake"} if state["bookmark_owned"] else set())
            available |= {key for key, points in state["animals"].items() if points >= 30}
            if item not in available:
                raise HTTPException(409, "尚未拥有这枚书签")
            state["bookmark_style"] = item
            return "已切换书签外观"

        if action in {"pet", "companion", "water"}:
            if action == "companion" and item is None:
                state["companion"] = None
                state["companion_seconds"] = 0
                state.pop("companion_started", None)
                return "陪读已结束"
            if item not in state["animals"]:
                raise HTTPException(409, "还没有遇见这只幼崽")
            if action == "pet":
                bond(conn, state, day, item, "pet", 1)
                return f"{ANIMALS[item][0]}蹭了蹭你的手"
            if action == "companion":
                if state["companion"] != item:
                    state["companion"] = item
                    state["companion_seconds"] = 0
                    state["companion_started"] = int(now)
                return f"{ANIMALS[item][0]}来陪你读书了"
            if item != "yolk":
                raise HTTPException(422, "这项互动属于蛋黄")
            bond(conn, state, day, "yolk", "special", 2)
            return ANIMALS["yolk"][4]

        if action in {"bookmark_open", "bookmark_advance", "finish_book", "source_open"}:
            if not req.sha:
                raise HTTPException(422, "请选择文档")
            book = find_book(conn, req.sha)
            if action == "finish_book":
                record(conn, day, "finished", "finished:" + req.sha)
                unlocked = count(conn, "finished") >= 2 and meet(state, "tea")
                return "读完了，赤茶来拜访了" if unlocked else "已记录读完"
            if action == "source_open":
                if not event_exists(conn, source_key(req.sha, req.page, req.start, req.end)):
                    raise HTTPException(409, "这条出处尚未完成选文解释")
                bond(conn, state, day, "mochi", "special", 2)
                return ANIMALS["mochi"][4]
            progress = conn.execute(text(
                "SELECT page, top FROM reading_progress WHERE sha=:sha"
            ), {"sha": req.sha}).mappings().first()
            if progress is None:
                raise HTTPException(409, "鹿苔还没有这本书的书签")
            if action == "bookmark_advance":
                if not ribbon(conn, state, day, req.sha, progress["page"], progress["top"], screen_advanced=True):
                    raise HTTPException(409, "请从书签位置继续读一页")
                return ANIMALS["moss"][4]
            state["bookmark_wait"] = dict(sha=req.sha, kind=book["kind"], **progress)
            return "鹿苔替你翻到了上次读过的位置"

        if action == "card_open":
            row = conn.execute(text("SELECT sha,payload FROM anchors WHERE id=:id"), {"id": req.card}).first()
            if row is None or row.sha != req.sha:
                raise HTTPException(409, "这张卡片的原文已移除")
            record(conn, day, "discovery_seen", f"seen:{card_source(json.loads(row.payload))}")
            bond(conn, state, day, "blue", "special", 2)
            return ANIMALS["blue"][4]
        raise HTTPException(422, "无效的操作")

    def harvest(self, conn, state, day, position, current):
        crop = current["crop"]
        inventory = state["inventory"]
        if crop == "sunflower":
            animal, label = "yolk", "蛋黄"
            if count(conn, "sunflower_reward", day) < 3:
                state["balance"] += 10
                record(conn, day, "sunflower_reward", "harvest:" + current["id"], 10)
                reward = "收获向日葵，获得 10 阳光"
            else:
                inventory["flowers"] += 1
                record(conn, day, "harvest", "harvest:" + current["id"])
                reward = "收获向日葵，获得一份花材"
        else:
            animal, label = "rice", "糯米"
            inventory["carrots"] += 1
            record(conn, day, "harvest", "harvest:" + current["id"])
            reward = "收获胡萝卜，获得一份互动道具"
        state["plots"][position] = None
        return reward + (f"，遇见了{label}" if meet(state, animal) else "")

    def reading(self, ping):
        def apply(conn, state, now):
            now = int(now)
            find_book(conn, ping.sha)
            tab = str(ping.tab)
            lease = state["lease"]
            own = lease and lease["tab"] == tab
            if not own and lease and 0 <= now - lease["time"] < LEASE_SECONDS:
                return ""
            if own and lease["sha"] == ping.sha:
                # The previous heartbeat grants an activity window, bounded by the next heartbeat.
                end = min(now, lease["until"])
                elapsed = math.floor(end - lease["time"])
                if 0 <= now - lease["time"] <= LEASE_SECONDS and elapsed > 0:
                    self.credit_interval(conn, state, lease["time"], elapsed)
            state["lease"] = (
                {"tab": tab, "sha": ping.sha, "time": now, "until": now + ping.active_until}
                if ping.active and ping.active_until else None
            )
            return ""
        return self.mutate(apply)

    def credit_interval(self, conn, state, start, seconds):
        day = date_at(start)
        midnight = (datetime.fromtimestamp(start).replace(hour=0, minute=0, second=0, microsecond=0)
                    + timedelta(days=1)).timestamp()
        earlier = min(seconds, max(0, math.ceil(midnight - start)))
        self.credit_reading(conn, state, day, start, earlier)
        if earlier < seconds:
            self.credit_reading(conn, state, date_at(midnight), midnight, seconds - earlier)

    def credit_reading(self, conn, state, day, start, seconds):
        if not seconds:
            return
        state["reading"] += seconds
        awards, state["carry"] = divmod(state["carry"] + seconds, 300)
        used = count(conn, "reading_reward", day)
        for i in range(used + 1, min(6, used + awards) + 1):
            if record(conn, day, "reading_reward", f"reading:{day}:{i}", 5):
                state["balance"] += 5
        if state["reading"] >= 1800:
            meet(state, "chestnut")
        if datetime.fromtimestamp(start).hour >= 18 or state["reading"] >= 3600:
            meet(state, "sesame")
        if state["reading"] >= 10800:
            meet(state, "tea")
        if state["companion"]:
            if state["companion_day"] != day:
                state["companion_day"] = day
                state["companion_seconds"] = 0
            shared = max(0, start + seconds - max(start, state.get("companion_started", start)))
            state["companion_seconds"] += shared
            if state["companion_seconds"] >= 600:
                bond(conn, state, day, state["companion"], "read", 2)

