"""游戏状态：后端 SQLite 是唯一真相源（contract C-02）。

Unity 只读响应里的快照，不允许本地改写好感度——防双写打架。
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    session_id      TEXT NOT NULL,
    npc_id          TEXT NOT NULL,
    affection_total INTEGER NOT NULL DEFAULT 0,
    quest_state     TEXT NOT NULL DEFAULT 'idle',
    inventory       TEXT NOT NULL DEFAULT '[]',
    updated_at      TEXT NOT NULL,
    PRIMARY KEY (session_id, npc_id)
);
"""


@dataclass
class WorldState:
    session_id: str
    npc_id: str
    affection_total: int = 0
    quest_state: str = "idle"
    inventory: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "session_id": self.session_id,
            "npc_id": self.npc_id,
            "affection_total": self.affection_total,
            "quest_state": self.quest_state,
            "inventory": list(self.inventory),
        }


class WorldStateStore:
    def __init__(
        self,
        conn: sqlite3.Connection,
        *,
        affection_min: int = -100,
        affection_max: int = 100,
        hostile_threshold: int = -30,
        give_item_threshold: int = 60,
    ) -> None:
        self.conn = conn
        self.affection_min = affection_min
        self.affection_max = affection_max
        self.hostile_threshold = hostile_threshold
        self.give_item_threshold = give_item_threshold
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # --- 读 ---
    def get_or_create(self, session_id: str, npc_id: str) -> WorldState:
        row = self.conn.execute(
            "SELECT affection_total, quest_state, inventory FROM sessions "
            "WHERE session_id=? AND npc_id=?",
            (session_id, npc_id),
        ).fetchone()
        if row is None:
            now = datetime.now(timezone.utc).isoformat(timespec="seconds")
            self.conn.execute(
                "INSERT INTO sessions (session_id, npc_id, updated_at) VALUES (?,?,?)",
                (session_id, npc_id, now),
            )
            self.conn.commit()
            return WorldState(session_id=session_id, npc_id=npc_id)
        affection, quest, inventory = row
        return WorldState(
            session_id=session_id,
            npc_id=npc_id,
            affection_total=int(affection),
            quest_state=str(quest),
            inventory=list(json.loads(inventory or "[]")),
        )

    # --- 写：只允许通过"模型产出的事件"来改，不接受客户端直接写 ---
    def apply(
        self,
        session_id: str,
        npc_id: str,
        *,
        delta: int,
        action: str,
    ) -> WorldState:
        state = self.get_or_create(session_id, npc_id)

        new_affection = state.affection_total + int(delta)
        new_affection = max(self.affection_min, min(self.affection_max, new_affection))

        quest_state = state.quest_state
        inventory = list(state.inventory)

        if action == "quest_offer" and quest_state == "idle":
            quest_state = "clue_offered"
        elif action == "give_item":
            # 好感不够时道具不给：玩法上"关系没到位"就是拿不到东西
            if new_affection >= self.give_item_threshold and "蟠桃核" not in inventory:
                inventory.append("蟠桃核")
                quest_state = "item_given"
        elif action == "leave" and quest_state == "clue_offered":
            quest_state = "clue_offered"

        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.conn.execute(
            "UPDATE sessions SET affection_total=?, quest_state=?, inventory=?, updated_at=? "
            "WHERE session_id=? AND npc_id=?",
            (
                new_affection,
                quest_state,
                json.dumps(inventory, ensure_ascii=False),
                now,
                session_id,
                npc_id,
            ),
        )
        self.conn.commit()

        return WorldState(
            session_id=session_id,
            npc_id=npc_id,
            affection_total=new_affection,
            quest_state=quest_state,
            inventory=inventory,
        )

    def effective_action(self, state: WorldState, action: str) -> str:
        """好感跌破敌视线时，无论模型给什么 action 都升级为 attack（玩法闭环）。"""
        if state.affection_total <= self.hostile_threshold and action != "leave":
            return "attack"
        return action

    def set_affection(self, session_id: str, npc_id: str, value: int) -> WorldState:
        """评测/演示专用：直接设定好感起点（模拟"玩了一段时间"的状态）。"""
        self.get_or_create(session_id, npc_id)
        value = max(self.affection_min, min(self.affection_max, int(value)))
        self.conn.execute(
            "UPDATE sessions SET affection_total=? WHERE session_id=? AND npc_id=?",
            (value, session_id, npc_id),
        )
        self.conn.commit()
        return self.get_or_create(session_id, npc_id)
